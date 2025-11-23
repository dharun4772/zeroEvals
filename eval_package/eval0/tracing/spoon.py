from typing import List, Dict, Any, AsyncIterator, Tuple, Optional
from datetime import datetime, timezone

try:
    # Optional import; only needed when using CallbackHandler path
    from spoon_ai.callbacks.base import AsyncCallbackHandler  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    AsyncCallbackHandler = object  # type: ignore


async def collect_events_from_chatbot(
    chatbot,
    messages: List[Dict[str, Any]],
    system_msg: Optional[str] = None,
    **kwargs,
) -> List[Dict[str, Any]]:
    """
    Run ChatBot.astream_events and collect all events into a list.

    Requires: chatbot to implement spoon_ai.chat.ChatBot.astream_events.
    """
    events: List[Dict[str, Any]] = []
    async for ev in chatbot.astream_events(messages=messages, system_msg=system_msg, **kwargs):
        events.append(ev)
    return events


async def ttft_ttlt_for_chat(
    chatbot,
    messages: List[Dict[str, Any]],
    system_msg: Optional[str] = None,
    **kwargs,
) -> Tuple[float, float]:
    """
    Convenience wrapper: get TTFT/TTLT by streaming events from a spoon_ai ChatBot.
    """
    from eval0.metrics.ux import ttft_ttlt_from_spoon_events

    evs = await collect_events_from_chatbot(chatbot, messages, system_msg, **kwargs)
    return ttft_ttlt_from_spoon_events(evs)


class UXTimingCallback(AsyncCallbackHandler):
    """
    Callback that measures TTFT (time to first token) and TTLT (time to last token)
    using spoon_ai callback hooks. Works with ChatBot.astream(..., callbacks=[...]).

    Note:
    - Non-streaming ChatBot.ask() does not invoke callbacks; use streaming paths.
    """

    def __init__(self) -> None:
        super().__init__()
        self._starts: Dict[str, datetime] = {}
        self._first_tokens: Dict[str, datetime] = {}
        self._ends: Dict[str, datetime] = {}

    async def on_llm_start(self, run_id, messages, **kwargs) -> None:
        rid = str(run_id)
        self._starts.setdefault(rid, datetime.now(timezone.utc))

    async def on_llm_new_token(self, token: str, *, chunk=None, run_id=None, **kwargs) -> None:
        if run_id is None:
            return
        rid = str(run_id)
        if rid not in self._first_tokens:
            self._first_tokens[rid] = datetime.now(timezone.utc)

    async def on_llm_end(self, response, *, run_id, **kwargs) -> None:
        rid = str(run_id)
        self._ends[rid] = datetime.now(timezone.utc)

    async def on_llm_error(self, error: Exception, *, run_id, **kwargs) -> None:
        rid = str(run_id)
        # Treat error time as end time for TTLT purposes
        self._ends.setdefault(rid, datetime.now(timezone.utc))

    def latest_run_id(self) -> Optional[str]:
        # Prefer a run_id that has an end; otherwise any with a start
        candidates = sorted(self._ends.keys(), key=lambda r: self._ends[r], reverse=True)
        if candidates:
            return candidates[0]
        candidates = sorted(self._starts.keys(), key=lambda r: self._starts[r], reverse=True)
        return candidates[0] if candidates else None

    def ttft_ttlt_ms(self, run_id: Optional[str] = None) -> Tuple[float, float]:
        rid = run_id or self.latest_run_id()
        if not rid:
            return 0.0, 0.0
        start = self._starts.get(rid)
        if not start:
            return 0.0, 0.0
        first = self._first_tokens.get(rid)
        end = self._ends.get(rid)
        ttft = 0.0 if first is None else max(0.0, (first - start).total_seconds() * 1000.0)
        ttlt = 0.0 if end is None else max(0.0, (end - start).total_seconds() * 1000.0)
        return ttft, ttlt


def ttft_ttlt_from_callback(callback: UXTimingCallback, run_id: Optional[str] = None) -> Tuple[float, float]:
    """
    Compute TTFT/TTLT from a UXTimingCallback instance.
    """
    return callback.ttft_ttlt_ms(run_id)

