"""Session manager for DSA Coach agent.

Handles session persistence, message history, and resumption.
"""

from __future__ import annotations

from ..ai.client import THINKING_BUDGET
from ..curriculum import resolve_canonical_quest_id
from ..services.practice import current
from ..storage.db import Database
from ..storage.models import Message, Session

# Practice messages that stay bound to their problem. The coach can look back 5.
MAX_PRACTICE_TURNS = 20


class SessionManager:
    """Manages coaching sessions and message history."""

    def __init__(self, db: Database, user_id: str = "default"):
        self.db = db
        self.user_id = user_id
        self._current_session: Session | None = None
        self._messages: list[dict] = []

    @property
    def session(self) -> Session | None:
        """Get current session."""
        return self._current_session

    @property
    def messages(self) -> list[dict]:
        """Get message history for LLM context."""
        return self._messages

    async def start_or_resume(
        self,
        session_type: str = "general",
        pattern_id: str | None = None,
    ) -> Session:
        """
        Start a new session.

        Args:
            session_type: Type of session (general, learn, practice)
            pattern_id: Optional pattern to focus on

        Returns:
            The new session

        Note:
            Use /resume command to manually resume a previous session.
        """
        # Always create a fresh session - use /resume to continue old ones
        self._current_session = await self.db.create_session(
            user_id=self.user_id,
            session_type=session_type,
            current_pattern=pattern_id,
        )
        self._messages = []
        return self._current_session

    async def _load_messages(self, limit: int = 200) -> None:
        """Load message history from database."""
        if not self._current_session:
            return

        db_messages = await self.db.get_messages(self._current_session.id, limit=limit)

        self._messages = []
        for msg in db_messages:
            if msg.role == "user":
                self._messages.append(
                    {"role": "user", "content": msg.content, "turn_id": msg.turn_id}
                )
            elif msg.role == "assistant":
                self._messages.append(
                    {
                        "role": "assistant",
                        "content": msg.content,
                        "thinking": msg.thinking,
                        "thinking_signature": msg.thinking_signature,
                        "turn_id": msg.turn_id,
                    }
                )
            elif msg.role == "tool_call":
                self._messages.append(
                    {
                        "role": "tool_call",
                        "tool_name": msg.tool_name,
                        "tool_args": msg.tool_args or {},
                        "tool_use_id": msg.tool_use_id,
                        "turn_id": msg.turn_id,
                    }
                )
            elif msg.role == "tool_result":
                self._messages.append(
                    {
                        "role": "tool_result",
                        "tool_name": msg.tool_name,
                        "content": msg.content,
                        "tool_use_id": msg.tool_use_id,
                        "turn_id": msg.turn_id,
                    }
                )

    async def add_user_message(
        self, content: str, turn_id: str | None = None
    ) -> Message:
        """Add a user message to the session."""
        if not self._current_session:
            raise RuntimeError("No active session. Call start_or_resume first.")

        # HTTP turns are already bound by snapshot(). Direct SDK calls also
        # need durable attempt identity to survive reload and question changes.
        session = self._current_session
        if (
            turn_id
            and not session.metadata.get("mock_started_at")
            and (item := current(session))
        ):
            turns = session.metadata.get("practice_turns", {})
            if turn_id not in turns:
                updated = await self.db.update_session_metadata(
                    session.id,
                    {
                        "practice_turns": {
                            **turns,
                            turn_id: {"key": item["key"], "allowed": False},
                        }
                    },
                )
                if updated is not None:
                    session.metadata = updated.metadata
            elif turns[turn_id].get("key") != item["key"]:
                raise ValueError("This turn belongs to a different attempt.")
        elif (
            turn_id
            and session.current_quest
            and not session.metadata.get("mock_started_at")
        ):
            turns = {
                **session.metadata.get("practice_turns", {}),
                turn_id: {"key": resolve_canonical_quest_id(session.current_quest)},
            }
            newest = dict(list(turns.items())[-MAX_PRACTICE_TURNS:])
            updated = await self.db.update_session_metadata(
                session.id, {"practice_turns": newest}
            )
            if updated is not None:
                session.metadata = updated.metadata

        message = await self.db.add_message(
            session_id=session.id,
            role="user",
            content=content,
            turn_id=turn_id,
        )

        self._messages.append({"role": "user", "content": content, "turn_id": turn_id})
        return message

    async def add_assistant_message(
        self,
        content: str,
        thinking: str | None = None,
        thinking_signature: str | None = None,
        turn_id: str | None = None,
    ) -> Message:
        """Add an assistant message to the session."""
        if not self._current_session:
            raise RuntimeError("No active session. Call start_or_resume first.")

        message = await self.db.add_message(
            session_id=self._current_session.id,
            role="assistant",
            content=content,
            thinking=thinking,
            thinking_signature=thinking_signature,
            turn_id=turn_id,
        )

        self._messages.append(
            {
                "role": "assistant",
                "content": content,
                "thinking": thinking,
                "thinking_signature": thinking_signature,
                "turn_id": turn_id,
            }
        )
        return message

    async def add_tool_call(
        self,
        tool_name: str,
        tool_args: dict,
        tool_use_id: str | None = None,
        turn_id: str | None = None,
    ) -> Message:
        """Record a tool call."""
        if not self._current_session:
            raise RuntimeError("No active session.")

        message = await self.db.add_message(
            session_id=self._current_session.id,
            role="tool_call",
            content=f"Calling {tool_name}",
            tool_name=tool_name,
            tool_args=tool_args,
            tool_use_id=tool_use_id,
            turn_id=turn_id,
        )
        self._messages.append(
            {
                "role": "tool_call",
                "tool_name": tool_name,
                "tool_args": tool_args,
                "tool_use_id": tool_use_id,
                "turn_id": turn_id,
            }
        )
        return message

    async def add_tool_result(
        self,
        tool_name: str,
        result: str,
        is_error: bool = False,
        tool_use_id: str | None = None,
        turn_id: str | None = None,
    ) -> Message:
        """Record a tool result."""
        if not self._current_session:
            raise RuntimeError("No active session.")

        message = await self.db.add_message(
            session_id=self._current_session.id,
            role="tool_result",
            content=result,
            tool_name=tool_name,
            tool_use_id=tool_use_id,
            turn_id=turn_id,
        )
        self._messages.append(
            {
                "role": "tool_result",
                "tool_name": tool_name,
                "content": result,
                "tool_use_id": tool_use_id,
                "turn_id": turn_id,
            }
        )
        return message

    async def update_context(
        self,
        pattern_id: str | None = None,
        quest_id: str | None = None,
    ) -> None:
        """Update session focus columns without clobbering metadata."""
        if not self._current_session:
            return

        if pattern_id is not None:
            self._current_session.current_pattern = pattern_id
        if quest_id is not None:
            self._current_session.current_quest = quest_id

        if hasattr(self.db, "update_session_focus"):
            refreshed = await self.db.update_session_focus(
                self._current_session.id,
                current_pattern=self._current_session.current_pattern,
                current_quest=self._current_session.current_quest,
            )
            if refreshed is not None:
                self._current_session = refreshed
        else:
            await self.db.update_session(self._current_session)

    async def get_context_summary(self) -> dict:
        """Get a summary of the current session context."""
        if not self._current_session:
            return {"active": False}

        return {
            "active": True,
            "session_id": self._current_session.id,
            "session_type": self._current_session.session_type,
            "current_pattern": self._current_session.current_pattern,
            "current_quest": self._current_session.current_quest,
            "message_count": len(self._messages),
            "started_at": self._current_session.created_at.isoformat(),
        }

    def get_messages_for_llm(self) -> list[dict]:
        """Get provider-compatible messages for LLM context.

        - Pairs v8+ ``tool_call`` + ``tool_result`` rows that share a ``tool_use_id``
          into canonical Anthropic ``tool_use`` / ``tool_result`` blocks (which
          ``_convert_messages_to_openai`` also translates cleanly for OpenAI).
        - Handles legacy ``tool_result`` rows without a ``tool_use_id`` safely by
          formatting them as text and coalescing adjacent ``user`` messages so
          strict alternating-role providers never reject resumed sessions.
        """
        # Filter before pairing tools. The display transcript stays session-wide.
        session = self._current_session
        protected = bool(
            session
            and session.metadata.get("review_queue")
            and not session.metadata.get("mock_started_at")
        )
        history = self._messages
        if protected and session:
            item = current(session)
            if not item:
                return []
            turns = session.metadata.get("practice_turns", {})
            history = [
                m
                for m in history
                if m.get("turn_id")
                and turns.get(m["turn_id"], {}).get("key") == item["key"]
            ]

        # Collect tool_use_ids that have BOTH a tool_call and a tool_result.
        call_ids = {
            m.get("tool_use_id")
            for m in history
            if m.get("role") == "tool_call" and m.get("tool_use_id")
        }
        result_ids = {
            m.get("tool_use_id")
            for m in history
            if m.get("role") == "tool_result" and m.get("tool_use_id")
        }
        paired_ids = call_ids & result_ids

        raw: list[dict] = []
        i = 0
        n = len(history)
        while i < n:
            m = history[i]
            role = m.get("role")

            if role == "user":
                raw.append({"role": "user", "content": m.get("content", "")})
                i += 1
            elif role == "assistant":
                content = m.get("content", "")
                thinking = m.get("thinking")
                thinking_signature = m.get("thinking_signature")
                if THINKING_BUDGET > 0 and thinking and thinking_signature:
                    raw.append(
                        {
                            "role": "assistant",
                            "content": [
                                {
                                    "type": "thinking",
                                    "thinking": thinking,
                                    "signature": thinking_signature,
                                },
                                {"type": "text", "text": content},
                            ],
                        }
                    )
                else:
                    raw.append({"role": "assistant", "content": content})
                i += 1
            elif role == "tool_call" and m.get("tool_use_id") in paired_ids:
                # Group consecutive paired tool calls into one assistant message.
                blocks = []
                while (
                    i < n
                    and history[i].get("role") == "tool_call"
                    and history[i].get("tool_use_id") in paired_ids
                ):
                    tc = history[i]
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc["tool_use_id"],
                            "name": tc.get("tool_name") or "tool",
                            "input": tc.get("tool_args") or {},
                        }
                    )
                    i += 1
                raw.append({"role": "assistant", "content": blocks})
            elif role == "tool_result" and m.get("tool_use_id") in paired_ids:
                # Group consecutive paired tool results into one user message.
                blocks = []
                while (
                    i < n
                    and history[i].get("role") == "tool_result"
                    and history[i].get("tool_use_id") in paired_ids
                ):
                    tr = history[i]
                    blocks.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tr["tool_use_id"],
                            "content": tr.get("content", ""),
                        }
                    )
                    i += 1
                raw.append({"role": "user", "content": blocks})
            elif role == "tool_result" and not protected:
                # Legacy tool result without paired tool_use_id.
                tool_name = m.get("tool_name") or "tool"
                tool_content = m.get("content", "")
                raw.append(
                    {
                        "role": "user",
                        "content": f"[Tool Result: {tool_name}]\n{tool_content}",
                    }
                )
                i += 1
            else:
                # Unpaired tool_call (e.g., cancelled mid-tool) — skip for LLM replay.
                i += 1

        # Coalesce consecutive same-role messages so providers never see user->user.
        coalesced: list[dict] = []
        for msg in raw:
            if not coalesced or coalesced[-1]["role"] != msg["role"]:
                coalesced.append(msg)
                continue
            prev = coalesced[-1]
            if isinstance(prev["content"], str) and isinstance(msg["content"], str):
                prev["content"] = f"{prev['content']}\n\n{msg['content']}"
            else:
                prev_blocks = (
                    [{"type": "text", "text": prev["content"]}]
                    if isinstance(prev["content"], str)
                    else list(prev["content"])
                )
                cur_blocks = (
                    [{"type": "text", "text": msg["content"]}]
                    if isinstance(msg["content"], str)
                    else list(msg["content"])
                )
                prev["content"] = prev_blocks + cur_blocks

        return coalesced

    def has_messages_without_thinking(self) -> bool:
        """Check if any assistant messages lack stored thinking content and signature.

        Used to determine if extended thinking should be disabled for this call.
        Returns True if there are assistant messages without complete thinking data.
        """
        for m in self._messages:
            if m.get("role") == "assistant":
                # Need BOTH thinking AND signature for proper replay
                if not m.get("thinking") or not m.get("thinking_signature"):
                    return True
        return False

    async def resume_by_id(self, session_id: str) -> Session | None:
        """Resume a specific session by ID (for /resume command).

        - Fetches session from DB
        - Loads full message history
        - Sets as current session
        - Returns Session if found, None otherwise
        """
        session = await self.db.get_session(session_id)
        if not session:
            return None

        self._current_session = session
        await self._load_messages()  # Reuse existing method
        return session

    def get_display_messages(self) -> list[dict]:
        """Get all user/assistant messages for display after resume.

        Returns list of {"role": str, "content": str} dicts.
        Filters to only user and assistant messages (no tool calls).
        """
        return [
            {"role": m["role"], "content": m["content"]}
            for m in self._messages
            if m.get("role") in ("user", "assistant")
        ]
