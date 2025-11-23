from typing import Iterable, List, Sequence, Tuple, Dict, Any, Optional, Set, Callable
import math
import asyncio
import inspect
import json
from .nlp import semantic_similarity
import json


def _to_set(items: Iterable[Any]) -> set:
    return set(items or [])

async def context_recall_precision(
    retrieved_items: Iterable[Any],
    ground_truth_items: Iterable[Any],
    *,
    llm_provider : Optional[Any] = None,
    llm_providers: Optional[List[Any]] = None,
    judge_aggregation: str = "union",
    prompt: Optional[str] = None,
) -> Tuple[float, float]:
    """
    Compute context recall and precision given retrieved and gold items.

    - recall = |retrieved ∩ gold| / |gold|
    - precision = |retrieved ∩ gold| / |retrieved|

    Optional LLM-based matching:
    - Provide `llm_provider(retrieved_items, gold_items, prompt) -> Set[Tuple[int,int]]`
      returning matched index pairs (retrieved_index, gold_index). The matcher may be
      sync or async; both are supported.
    - If `llm_provider` is provided, recall/precision are computed from the matched pairs:
        recall = |unique gold indices covered| / |gold|
        precision = |unique retrieved indices matched| / |retrieved|
    - If `prompt` is None, a default prompt will be used (from eval0_prompts if available).
    """
    # LLM-based path
    if llm_provider is not None or (llm_providers and len(llm_providers) > 0):
        r_list = list(retrieved_items or [])
        g_list = list(ground_truth_items or [])

        # Short-circuit degenerate cases
        if not g_list and not r_list:
            return 1.0, 1.0
        if not g_list:
            return 1.0, 0.0 if r_list else 1.0
        if not r_list:
            return 0.0, 1.0

        # Default prompt
        if prompt is None:
            prompt = _default_context_match_prompt()
        
        system_prompt = "You are a careful, JSON-only evaluator."
        # Multiple-judge path
        if llm_providers and len(llm_providers) > 0:
            async def _judge_with_provider(provider_obj: Any) -> Set[Tuple[int, int]]:
                from spoon_ai.schema import Message  # type: ignore
                sys_prompt_local = "You are a careful, JSON-only evaluator."

                payload = {
                    "instruction": prompt,
                    "retrieved": r_list,
                    "ground_truth": g_list,
                }

                messages = [
                    Message(role="system", content=sys_prompt_local),
                    Message(role="user", content=json.dumps(payload, ensure_ascii=False)),
                ]

                try:
                    resp = await provider_obj.chat(messages)
                    text = getattr(resp, "content", "") or ""
                    # extract JSON
                    try:
                        pairs = json.loads(text)
                    except:
                        start = text.find("[")
                        end = text.rfind("]")
                        if start != -1 and end != -1 and end > start:
                            pairs = json.loads(text[start:end+1])
                        else:
                            return set()
                    result = set()
                    for item in pairs or []:
                        if isinstance(item, (list, tuple)) and len(item) == 2:
                            ri, gj = item
                            if 0 <= ri < len(r_list) and 0 <= gj < len(g_list):
                                result.add((ri, gj))
                    return result

                except Exception:
                    return set()

            # -------- Run async gathering of all providers --------
            result_sets = await asyncio.gather(
                *[_judge_with_provider(prov) for prov in llm_providers]
            )
            if judge_aggregation == "intersection":
                combined: Set[Tuple[int, int]] = set.intersection(*result_sets) if result_sets else set()
            elif judge_aggregation == "majority":
                counts: Dict[Tuple[int, int], int] = {}
                for s in result_sets:
                    for p in s:
                        counts[p] = counts.get(p, 0) + 1
                combined = {p for p, c in counts.items()}
            else:  # union
                combined = set()
                for s in result_sets:
                    combined |= s

            if not combined:
                return 0.0, 0.0 if r_list else 1.0

            covered_gold = {j for (_, j) in combined}
            matched_retrieved = {i for (i, _) in combined}
            recall = len(covered_gold) / len(g_list) if g_list else 1.0
            precision = len(matched_retrieved) / len(r_list) if r_list else 1.0
            return recall, precision

        try:
            from spoon_ai.schema import Message  # type: ignore
        except Exception as e:
            raise RuntimeError("spoon_ai is required to use build_llm_matcher_from_spoon_provider") from e
        
        sys_prompt = system_prompt or "You are a careful, JSON-only evaluator."
        payload = {
            "instruction": _default_context_match_prompt(),
            "retrieved": list(retrieved_items or []),
            "ground_truth": list(ground_truth_items or []),
        }
        user_content = json.dumps(payload, ensure_ascii=False)

        messages = [
            Message(role="system", content=sys_prompt),
            Message(role="user", content=json.dumps(payload)),
        ]
        # resp = await llm_provider.chat(messages)
        try:
            resp = await llm_provider.chat(messages)  # LLMResponse with .content
            text = getattr(resp, "content", "") or ""
            # Try direct JSON
            try:
                pairs = json.loads(text)
            except Exception:
                # Try to recover JSON array substring
                start = text.find("[")
                end = text.rfind("]")
                if start != -1 and end != -1 and end > start:
                    pairs = json.loads(text[start : end + 1])
                else:
                    return set()
            result: Set[Tuple[int, int]] = set()
            for item in pairs or []:
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    ri, gj = int(item[0]), int(item[1])
                    if 0 <= ri < len(retrieved_items) and 0 <= gj < len(ground_truth_items):
                        result.add((ri, gj))
        except Exception:
            result = set()
        if not result:
            return 0.0, 0.0 if r_list else 1.0

        covered_gold = {j for (_, j) in result}
        matched_retrieved = {i for (i, _) in result}

        recall = len(covered_gold) / len(g_list) if g_list else 1.0
        precision = len(matched_retrieved) / len(r_list) if r_list else 1.0
        return recall, precision

    # Non-LLM (set) path
    retrieved = _to_set(retrieved_items)
    gold = _to_set(ground_truth_items)
    if not gold and not retrieved:
        return 1.0, 1.0
    if not gold:
        return 1.0, 0.0 if retrieved else 1.0
    if not retrieved:
        return 0.0, 1.0
    inter = len(retrieved.intersection(gold))
    recall = inter / len(gold) if len(gold) else 1.0
    precision = inter / len(retrieved) if len(retrieved) else 1.0
    return recall, precision


async def mrr(
    ranked_lists: Sequence[Sequence[Any]],
    gold_lists: Sequence[Sequence[Any]],
    *,
    llm_provider: Optional[Any] = None,
    llm_providers: Optional[List[Any]] = None,
    judge_aggregation: str = "union",  # "union" | "intersection" | "majority"
    prompt: Optional[str] = None,
    semantic_threshold: float = 0.75,
    encoder: Optional[Callable[[str], List[float]]] = None,
) -> float:
    """
    Mean Reciprocal Rank across queries.
    """
    assert len(ranked_lists) == len(gold_lists), "Input sizes must match"
    total = 0.0
    n = len(ranked_lists)
    if n == 0:
        return 0.0

    # ----------------- CLEAN ASYNC PROVIDER CALL -----------------
    async def _judge_with_provider_single(provider_obj: Any, item: Any, gold_seq: Sequence[Any], prompt_text: str) -> bool:
        try:
            from spoon_ai.schema import Message  # type: ignore
        except Exception as e:
            raise RuntimeError("spoon_ai is required to use LLM judge providers in MRR") from e

        sys_prompt_local = "You are a careful, JSON-only evaluator."
        payload = {
            "instruction": prompt_text,
            "retrieved": [item],
            "ground_truth": list(gold_seq),
        }

        messages = [
            Message(role="system", content=sys_prompt_local),
            Message(role="user", content=json.dumps(payload, ensure_ascii=False)),
        ]

        try:
            resp = await provider_obj.chat(messages)
            text = getattr(resp, "content", "") or ""

            # parse JSON
            try:
                pairs = json.loads(text)
            except:
                start = text.find("[")
                end = text.rfind("]")
                if start != -1 and end != -1:
                    pairs = json.loads(text[start:end+1])
                else:
                    return False

            # check if any returned (ri, gj) pair has ri == 0
            for p in pairs or []:
                if isinstance(p, (list, tuple)) and len(p) == 2:
                    ri, gj = p
                    if ri == 0 and 0 <= gj < len(gold_seq):
                        return True
            return False

        except Exception:
            return False
    # --------------------------------------------------------------------

    def _aggregate(decisions: List[bool]) -> bool:
        if not decisions:
            return False
        if judge_aggregation == "intersection":
            return all(decisions)
        if judge_aggregation == "majority":
            return sum(decisions) > (len(decisions) / 2.0)
        return any(decisions)  # union

    # ======================== MAIN LOOP ==============================
    for ranks, gold in zip(ranked_lists, gold_lists):

        # ---------------- LLM-BASED RELEVANCE ----------------
        if llm_provider is not None or (llm_providers and len(llm_providers) > 0):
            prompt_text = prompt or _default_context_match_prompt()
            rr = 0.0

            for idx, item in enumerate(ranks, start=1):

                if llm_providers and len(llm_providers) > 0:
                    # MULTI-JUDGE MODE → gather async calls
                    decisions = await asyncio.gather(
                        *[_judge_with_provider_single(prov, item, gold, prompt_text)
                          for prov in llm_providers]
                    )
                    relevant = _aggregate(decisions)
                    print(decisions)
                else:
                    # SINGLE PROVIDER
                    relevant = await _judge_with_provider_single(llm_provider, item, gold, prompt_text)

                if relevant:
                    rr = 1.0 / idx
                    break

            total += rr
            continue

        # ---------------- NON-LLM MATCHING (semantic) ----------------
        rr = 0.0
        for idx, item in enumerate(ranks, start=1):
            item_text = str(item)
            relevant = any(
                semantic_similarity(item_text, str(g), encoder=encoder) >= semantic_threshold
                for g in gold
            )
            if relevant:
                rr = 1.0 / idx
                break
        total += rr

    return total / n



# def ndcg(
#     ranked_lists: Sequence[Sequence[Any]],
#     qrels: Sequence[Sequence[Tuple[Any, int]]],
#     k: Optional[int] = None,
# ) -> float:
#     """
#     Normalized Discounted Cumulative Gain at k.

#     - ranked_lists[i]: ranking for query i
#     - qrels[i]: list of (item, relevance) pairs for query i
#     - relevance >= 0 (0 = non-relevant)
#     """
#     assert len(ranked_lists) == len(qrels), "Input sizes must match"
#     if not ranked_lists:
#         return 0.0

#     def dcg(ranking: Sequence[Any], rel_map: Dict[Any, int], top_k: Optional[int]) -> float:
#         s = 0.0
#         lim = len(ranking) if top_k is None else min(len(ranking), top_k)
#         for i in range(lim):
#             rel = rel_map.get(ranking[i], 0)
#             if rel > 0:
#                 s += (2**rel - 1) / math.log2(i + 2)
#         return s

#     scores = []
#     for ranking, rels in zip(ranked_lists, qrels):
#         rel_map = {doc: rel for doc, rel in rels}
#         ideal = sorted(rel_map.items(), key=lambda x: x[1], reverse=True)
#         ideal_ranking = [d for d, _ in ideal]
#         dcg_val = dcg(ranking, rel_map, k)
#         idcg_val = dcg(ideal_ranking, rel_map, k)
#         scores.append(dcg_val / idcg_val if idcg_val > 0 else 0.0)
#     return sum(scores) / len(scores)


def _default_context_match_prompt() -> str:
    # Try to load from external prompts repo if installed
    try:
        from eval0_prompts.rag import DEFAULT_CONTEXT_MATCH_PROMPT  # type: ignore
        return DEFAULT_CONTEXT_MATCH_PROMPT
    except Exception:
        # Local fallback
        return (
            "You are an evaluator. Given two lists:\n"
            "1) Retrieved chunks (R)\n"
            "2) Ground-truth chunks (G)\n\n"
            "Identify all pairs (i,j) where retrieved R[i] contains information relevant "
            "to answering or supporting ground-truth G[j]. Focus on factual support, not stylistic similarity.\n"
            "Return strictly a JSON array of pairs like [[ri, gj], [ri, gj], ...] using 0-based indices.\n"
        )


