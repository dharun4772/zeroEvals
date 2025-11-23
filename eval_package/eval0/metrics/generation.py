from typing import Optional, Callable, List, Any
import re
import json
import asyncio
from .nlp import semantic_similarity


def _normalize_text(s: str) -> str:
    s = s.strip().lower()
    s = re.sub(r"\s+", " ", s)
    return s


async def answer_accuracy(
    pred: str,
    gold: str,
    *,
    normalize: bool = True,
    query: Optional[str] = None,
    llm_provider: Optional[Any] = None,
    llm_providers: Optional[List[Any]] = None,
    judge_aggregation: str = "union",  # union | intersection | majority
    prompt: Optional[str] = None,
    semantic_threshold: float = 0.75,
    encoder: Optional[Callable[[str], List[float]]] = None,
) -> float:

    if pred is None or gold is None:
        return 0.0

    # ---------------------- LLM-BASED JUDGING ----------------------
    if llm_provider is not None or (llm_providers and len(llm_providers) > 0):
        sys_prompt = "You are a careful, JSON-only evaluator."
        instruction = prompt or (
            "Decide if the candidate answer semantically matches the reference answer. "
            "Return strictly a JSON object like {\"match\": true} or {\"match\": false}."
        )

        payload = {
            "instruction": instruction,
            "candidate": pred,
            "reference": gold,
        }
        if query is not None:
            payload["query"] = query

        async def _judge_with_provider(provider_obj: Any) -> bool:
            from spoon_ai.schema import Message  # type: ignore

            messages = [
                Message(role="system", content=sys_prompt),
                Message(role="user", content=json.dumps(payload, ensure_ascii=False)),
            ]

            try:
                resp = await provider_obj.chat(messages)
                text = getattr(resp, "content", "") or ""

                try:
                    obj = json.loads(text)
                    if isinstance(obj, dict) and "match" in obj:
                        return bool(obj["match"])
                except:
                    start = text.find("{")
                    end = text.rfind("}")
                    if start != -1 and end != -1:
                        try:
                            obj = json.loads(text[start:end+1])
                            if "match" in obj:
                                return bool(obj["match"])
                        except:
                            return False

                # fallback for "true"/"false"
                t = text.strip().lower()
                if t in ("true", "false"):
                    return t == "true"

                return False

            except Exception:
                return False

        # ---- Multi-provider ----
        if llm_providers:
            decisions = await asyncio.gather(
                *[_judge_with_provider(p) for p in llm_providers]
            )

            if judge_aggregation == "intersection":
                return 1.0 if all(decisions) else 0.0
            if judge_aggregation == "majority":
                return 1.0 if sum(decisions) > len(decisions)/2 else 0.0
            return 1.0 if any(decisions) else 0.0

        # ---- Single provider ----
        return 1.0 if await _judge_with_provider(llm_provider) else 0.0

    # ---------------------- NON-LLM PATH ----------------------
    if normalize and _normalize_text(pred) == _normalize_text(gold):
        return 1.0

    sim = semantic_similarity(str(pred), str(gold), encoder=encoder)
    return 1.0 if sim >= semantic_threshold else 0.0


async def faithfulness_llm_graded(
    claim_text: str,
    source_text: str,
    query: str,
    *, 
    grader: Optional[Callable[[str, str], float]] = None,
    llm_provider: Optional[Any] = None,
    llm_providers: Optional[List[Any]] = None,
    judge_aggregation: str = "union",
    prompt: Optional[str] = None,
) -> float:

    # --------------------- Custom grader path ----------------------
    if grader is not None:
        try:
            score = await grader(claim_text, source_text)
            return float(max(0.0, min(1.0, score)))
        except:
            return 0.0

    # --------------------- LLM JUDGING ----------------------
    if not (llm_provider or llm_providers):
        raise ValueError("faithfulness_llm_graded requires a grader or LLM provider.")

    sys_prompt = "You are a careful, JSON-only evaluator."
    instruction = prompt or (
        "Determine whether the CLAIM is faithful to the SOURCE. "
        "Return {\"faithful\": true} or {\"faithful\": false} or {\"score\": number}."
    )

    payload = {
        "instruction": instruction,
        "claim": claim_text,
        "source": source_text,
        "query": query,
    }

    async def _judge_with_provider(provider_obj: Any) -> float:
        from spoon_ai.schema import Message

        messages = [
            Message(role="system", content=sys_prompt),
            Message(role="user", content=json.dumps(payload, ensure_ascii=False)),
        ]

        try:
            resp = await provider_obj.chat(messages)
            text = getattr(resp, "content", "") or ""

            # Parse JSON
            try:
                obj = json.loads(text)
            except:
                start = text.find("{")
                end = text.rfind("}")
                if start != -1 and end != -1:
                    obj = json.loads(text[start:end+1])
                else:
                    return 0.0

            if isinstance(obj, dict):
                if "faithful" in obj:
                    return 1.0 if bool(obj["faithful"]) else 0.0
                if "score" in obj:
                    try:
                        return max(0.0, min(1.0, float(obj["score"])))
                    except:
                        return 0.0

            return 0.0

        except:
            return 0.0

    # Multi-provider
    if llm_providers:
        scores = await asyncio.gather(
            *[_judge_with_provider(p) for p in llm_providers]
        )

        if judge_aggregation == "intersection":
            return 1.0 if all(s >= 1.0 for s in scores) else 0.0

        if judge_aggregation == "majority":
            return 1.0 if sum(s >= 1.0 for s in scores) > len(scores)/2 else 0.0

        return 1.0 if any(s >= 1.0 for s in scores) else 0.0

    # Single provider
    return await _judge_with_provider(llm_provider)



