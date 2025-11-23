from typing import List, Dict, Any, Tuple, Optional
from datetime import datetime


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return None


def ttft_ttlt_from_spoon_events(events: List[Dict[str, Any]]) -> Tuple[float, float]:
    """
    Compute TTFT (ms) and TTLT (ms) from spoon_ai ChatBot.astream_events() outputs.

    Heuristics:
    - Chain start: ON_CHAIN_START → baseline timestamp
    - First token: ON_LLM_STREAM with 'token' field
    - Completion: ON_CHAIN_END or ON_LLM_END (pick the last seen)
    """
    if not events:
        return 0.0, 0.0

    start_ts: Optional[datetime] = None
    first_token_ts: Optional[datetime] = None
    end_ts: Optional[datetime] = None

    for ev in events:
        et = ev.get("event") or ev.get("type")  # support both keys
        ts = _parse_iso(ev.get("timestamp"))
        if not ts:
            continue

        if et in ("on_chain_start", "on_chat_model_start", "on_llm_start"):
            if start_ts is None or ts < start_ts:
                start_ts = ts

        if et in ("on_llm_stream", "on_chat_model_stream"):
            # consider first streamed token
            if first_token_ts is None:
                # ensure it looks like a token event
                data = ev.get("data") or {}
                if "token" in data or "chunk" in data:
                    first_token_ts = ts

        if et in ("on_chain_end", "on_llm_end", "on_chat_model_end"):
            if end_ts is None or ts > end_ts:
                end_ts = ts

    if start_ts is None:
        return 0.0, 0.0
    if first_token_ts is None:
        ttft_ms = 0.0
    else:
        ttft_ms = max(0.0, (first_token_ts - start_ts).total_seconds() * 1000.0)

    if end_ts is None:
        ttlt_ms = 0.0
    else:
        ttlt_ms = max(0.0, (end_ts - start_ts).total_seconds() * 1000.0)

    return ttft_ms, ttlt_ms


