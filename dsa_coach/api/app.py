"""FastAPI application factory for the unified DSA Coach browser studio."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from dsa_coach import paths
from dsa_coach.api.routes_attempts import router as attempts_router
from dsa_coach.api.routes_chat import router as chat_router
from dsa_coach.api.routes_dashboard import router as dashboard_router
from dsa_coach.api.routes_progress import router as progress_router
from dsa_coach.api.routes_solutions import editor_router
from dsa_coach.api.routes_solutions import router as solutions_router
from dsa_coach.api.security import LocalSecurityMiddleware, generate_csrf_token
from dsa_coach.api.state import AppState
from dsa_coach.remote import RemoteAccess, RemoteNotAllowedError
from dsa_coach.storage.db import DEFAULT_DB_PATH, Database

DEFAULT_FRONTEND_DIST = Path(__file__).parent.parent.parent / "frontend" / "dist"


def create_app(
    *,
    db_path: Path | str = DEFAULT_DB_PATH,
    solutions_dir: Path | str | None = None,
    csrf_token: str | None = None,
    static_dir: Path | None = DEFAULT_FRONTEND_DIST,
    allow_test_host: bool = False,
    remote: RemoteAccess | None = None,
) -> FastAPI:
    """Create a hardened local-only FastAPI application instance."""
    resolved_token = csrf_token or generate_csrf_token()
    resolved_solutions = (
        Path(solutions_dir) if solutions_dir is not None else paths.SOLUTIONS_DIR
    )
    resolved_static = static_dir

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(db_path)
        await db.connect()
        app.state.coach = AppState(
            db=db,
            csrf_token=resolved_token,
            solutions_dir=resolved_solutions,
        )
        try:
            yield
        finally:
            await db.close()

    app = FastAPI(
        title="DSA Coach Studio API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )

    from fastapi.responses import JSONResponse

    from ..services.practice import AttemptConflictError

    @app.exception_handler(AttemptConflictError)
    async def conflict(request, exc):
        return JSONResponse(
            status_code=409, content={"code": "attempt_conflict", "detail": str(exc)}
        )

    @app.exception_handler(RemoteNotAllowedError)
    async def only_local(request, exc):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    app.add_middleware(
        LocalSecurityMiddleware,
        csrf_token=resolved_token,
        allow_test_host=allow_test_host,
        remote=remote,
    )

    app.include_router(dashboard_router)
    app.include_router(progress_router)
    app.include_router(attempts_router)
    app.include_router(solutions_router)
    app.include_router(editor_router)
    app.include_router(chat_router)

    # Serve built React frontend when present; otherwise show clear local status page.
    if resolved_static and (resolved_static / "index.html").exists():
        assets_dir = resolved_static / "assets"
        if assets_dir.exists():
            app.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="frontend-assets",
            )

        index_file = resolved_static / "index.html"

        @app.get("/", include_in_schema=False)
        async def serve_root() -> FileResponse:
            return FileResponse(index_file)

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa_fallback(full_path: str) -> FileResponse:
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (resolved_static / full_path).resolve()
            if resolved_static.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(index_file)
    else:

        @app.get("/", include_in_schema=False)
        async def serve_unbuilt_notice() -> HTMLResponse:
            return HTMLResponse(
                """
                <!doctype html>
                <html lang="en"><head><meta charset="utf-8"><title>DSA Coach API</title></head>
                <body style="font-family:system-ui,sans-serif;max-width:560px;margin:4rem auto;padding:0 1rem;line-height:1.6;">
                  <h1>DSA Coach Studio API is running</h1>
                  <p>Frontend assets are not built yet. Run:</p>
                  <pre>cd frontend &amp;&amp; npm install &amp;&amp; npm run build</pre>
                  <p>Or run the Vite dev server with <code>npm run dev</code>.</p>
                </body></html>
                """,
                status_code=200,
            )

    return app
