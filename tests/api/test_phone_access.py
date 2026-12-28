"""A phone reaches the app through Tailscale Serve. Only its owner gets in."""

import json
import subprocess

import httpx
import pytest

import coach
from dsa_coach import phone
from dsa_coach.ai.client import LLMResponse, StreamChunk
from dsa_coach.api.app import create_app
from dsa_coach.domain import credit
from dsa_coach.remote import RemoteAccess, is_remote

HOST = "mac.example.ts.net"
OWNER = "owner@example.com"
TOKEN = "t"
# What Tailscale Serve sends (ipn/ipnlocal/serve.go).
PHONE = {
    "Host": HOST,
    "X-Forwarded-Host": HOST,
    "X-Forwarded-Proto": "https",
    "X-Forwarded-For": "100.64.0.2",
    "Tailscale-User-Login": OWNER,
}
TWO_SUM = "arrays_hashing_two_sum"


@pytest.fixture
async def client(tmp_path):
    app = create_app(
        db_path=tmp_path / "t.db",
        solutions_dir=tmp_path / "solutions",
        csrf_token=TOKEN,
        static_dir=None,
        remote=RemoteAccess(HOST, OWNER),
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8000",
            headers={"X-Coach-Token": TOKEN},
        ) as c,
    ):
        yield c


def without(name):
    return {k: v for k, v in PHONE.items() if k != name}


async def test_the_owner_gets_in_from_the_phone(client):
    res = await client.get("/api/bootstrap", headers=PHONE)
    assert res.status_code == 200 and res.json()["remote"] is True
    origin = {"Origin": f"https://{HOST}"}
    body = {"mode": "greeting"}
    res = await client.post("/api/sessions", json=body, headers=PHONE | origin)
    assert res.status_code == 201, res.text
    local = await client.get("/api/bootstrap")
    assert local.json()["remote"] is False


@pytest.mark.parametrize(
    "headers",
    [
        PHONE | {"Tailscale-User-Login": "guest@example.com"},
        without("Tailscale-User-Login"),  # a shared or tagged device
        without("Tailscale-User-Login") | {"Tailscale-Funnel-Request": "?1"},
        PHONE | {"Tailscale-Funnel-Request": "?1"},  # the public internet
        PHONE | {"Host": "evil.example.com"},
        PHONE | {"Host": "127.0.0.1:8000"},  # a proxy that hides the real host
        PHONE | {"Origin": "https://evil.example.com"},
        {"Host": HOST},
    ],
)
async def test_everyone_else_stays_out(client, headers):
    assert (await client.get("/api/bootstrap", headers=headers)).status_code == 403
    assert (await client.get("/", headers=headers)).status_code == 403


async def test_a_local_page_cannot_use_the_phone_origin(client):
    headers = {"Origin": f"https://{HOST}"}
    assert (await client.get("/api/bootstrap", headers=headers)).status_code == 403


async def test_without_the_setting_no_other_host_gets_in(tmp_path):
    app = create_app(db_path=tmp_path / "t.db", static_dir=None)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://x") as c:
        assert (await c.get("/", headers=PHONE)).status_code == 403


async def test_the_phone_cannot_run_code_or_change_files(client):
    path = f"/api/solutions/{TWO_SUM}"
    solution = await client.get(path, headers=PHONE)
    assert solution.status_code == 200
    code = {"code": "print('hi')"}
    runs = await client.post(path + "/run", json=code, headers=PHONE)
    assert runs.status_code == 403 and "computer" in runs.json()["detail"]
    save = {"If-Match": solution.json()["etag"]}
    res = await client.put(path, json={"content": "x = 1"}, headers=PHONE | save)
    assert res.status_code == 403
    assert (await client.get(path)).json()["content"] == solution.json()["content"]
    ask = {"code": "pri", "line": 1, "column": 3}
    res = await client.post("/api/editor/complete", json=ask, headers=PHONE)
    assert res.status_code == 403
    assert (await client.post(path + "/run", json=code)).status_code == 200


async def test_the_limit_reaches_the_coach_while_it_streams(client, monkeypatch):
    seen = []

    async def stream(**_):
        seen.append(is_remote())
        yield StreamChunk(type="text_delta", text="Hi")
        seen.append(is_remote())
        done = LLMResponse(content="Hi")
        yield StreamChunk(type="response_complete", response=done)

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    for headers in (PHONE, {}):
        res = await client.post("/api/sessions", json={}, headers=headers)
        chat = f"/api/sessions/{res.json()['id']}/chat"
        body = {"message": "hello", "turn_id": f"t{len(seen)}"}
        res = await client.post(chat, json=body, headers=headers)
        assert res.status_code == 200 and "Hi" in res.text
    assert seen == [True, True, False, False]


async def test_the_coach_knows_that_a_phone_cannot_run_code(client, monkeypatch):
    prompts = []

    async def stream(**kwargs):
        prompts.append(str(kwargs["system_prompt"]))
        yield StreamChunk(type="response_complete", response=LLMResponse(content="Hi"))

    monkeypatch.setattr("dsa_coach.ai.client.stream_ai_response_with_tools", stream)
    # The same session continues on the computer, so the note must not stay.
    session = (await client.post("/api/sessions", json={}, headers=PHONE)).json()
    for turn, headers in enumerate((PHONE, {})):
        res = await client.post(
            f"/api/sessions/{session['id']}/chat",
            json={"message": "hello", "turn_id": f"t{turn}"},
            headers=headers,
        )
        assert res.status_code == 200
    on_phone, on_computer = prompts
    assert "cannot run or change code" in on_phone
    assert "cannot run or change code" not in on_computer


# ==================== python coach.py --phone ====================

STATUS = {
    "BackendState": "Running",
    "Self": {"DNSName": "Mac.example.ts.net.", "UserID": 7},
    "User": {"7": {"LoginName": OWNER}, "8": {"LoginName": "guest@example.com"}},
}


@pytest.fixture
def tailscale(monkeypatch):
    def answer(status, code=0):
        monkeypatch.setattr(phone, "_find_tailscale", lambda: "tailscale")

        def run(cmd, **_):
            assert cmd == ["tailscale", "status", "--json"]
            return subprocess.CompletedProcess(cmd, code, json.dumps(status), "")

        monkeypatch.setattr(phone.subprocess, "run", run)

    return answer


def test_the_address_and_owner_come_from_tailscale(tailscale):
    tailscale(STATUS)
    assert phone.read_access() == RemoteAccess(HOST, OWNER)


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"BackendState": "Stopped"}, "not connected"),
        ({"BackendState": "NeedsLogin", "Self": None, "User": None}, "not connected"),
        ({"User": {}}, "account"),
        ({"Self": {"DNSName": "", "UserID": 7}}, "MagicDNS"),
    ],
)
def test_a_missing_setup_says_what_to_do(tailscale, change, says):
    tailscale(STATUS | change)
    with pytest.raises(phone.PhoneSetupError, match=says):
        phone.read_access()


def test_without_tailscale_the_app_does_not_start(monkeypatch, capsys):
    monkeypatch.setattr(phone, "_find_tailscale", lambda: None)
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: pytest.fail("started"))
    with pytest.raises(SystemExit):
        coach.cmd_web(open_browser=False, phone=True)
    assert "Tailscale" in capsys.readouterr().out


@pytest.mark.parametrize("wanted", [True, False])
def test_sharing_starts_and_stops_with_the_app(tailscale, monkeypatch, wanted):
    tailscale(STATUS)
    monkeypatch.setattr(phone.sys, "platform", "darwin")
    # The start turns the label on for a checked coach in .env. Restore it after.
    monkeypatch.setattr(credit, "EXPLAINED_RELEASED", False)
    events = []

    class Serve:
        def __init__(self, cmd, **_):
            events.append(cmd[:3])

        def terminate(self):
            events.append("stopped")

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(phone.subprocess, "Popen", Serve)
    monkeypatch.setattr(
        "dsa_coach.api.app.create_app", lambda remote=None: events.append(remote)
    )
    monkeypatch.setattr(
        "uvicorn.run", lambda *a, host, **k: events.append(f"app on {host}")
    )
    coach.cmd_web(port=8010, open_browser=False, phone=wanted)
    if wanted:
        assert events == [
            RemoteAccess(HOST, OWNER),
            ["tailscale", "serve", "8010"],
            ["caffeinate", "-i", "-w"],
            "app on 127.0.0.1",
            "stopped",
            "stopped",
        ]
    else:
        assert events == [None, "app on 127.0.0.1"]
