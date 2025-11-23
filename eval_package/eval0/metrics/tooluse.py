from typing import Dict, Any, List, Tuple
import warnings


def _tool_key(t: Dict[str, Any], match_on_args: bool) -> Tuple:
    name = t.get("name")
    if not match_on_args:
        return (name,)
    args = t.get("args", {}) or {}
    # order-invariant args
    args_tuple = tuple(sorted(args.items()))
    return (name, args_tuple)


def tool_call_prf1(
    predicted: List[Dict[str, Any]],
    gold: List[Dict[str, Any]],
    match_on_args: bool = False,
) -> Dict[str, float]:
    """
    Compute precision/recall/F1 for a single instance tool-call set.
    """
    p_keys = {_tool_key(t, match_on_args) for t in (predicted or [])}
    g_keys = {_tool_key(t, match_on_args) for t in (gold or [])}

    tp = len(p_keys & g_keys)
    fp = len(p_keys - g_keys)
    fn = len(g_keys - p_keys)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def tool_call_accuracy(
    predicted: List[Dict[str, Any]],
    gold: List[Dict[str, Any]],
    match_on_args: bool = False,
) -> float:
    """
    Accuracy = 1.0 if sets match exactly, else 0.0 (single instance).
    """
    p_keys = {_tool_key(t, match_on_args) for t in (predicted or [])}
    g_keys = {_tool_key(t, match_on_args) for t in (gold or [])}
    return 1.0 if p_keys == g_keys else 0.0


def _sorted_key_for_call(tc: Dict[str, Any]) -> Tuple:
    """
    Order-invariant key for a tool call dict {
        "name": str,
        "args": dict
    }
    """
    name = tc.get("name")
    args = tc.get("args", {}) or {}
    key: List[Any] = [name]
    for k, v in sorted(args.items()):
        key.append(k)
        key.append(str(v))
    return tuple(key)


def _args_exact_match_score(pred_args: Dict[str, Any], ref_args: Dict[str, Any]) -> float:
    """
    Average exact-match over reference arg keys.
    - Both empty → 1.0
    - Reference empty → 0.0
    - Missing/unequal args reduce score; extra predicted args get no credit.
    """
    preds = pred_args or {}
    refs = ref_args or {}
    if not refs and not preds:
        return 1.0
    if not refs:
        return 0.0
    if not isinstance(refs, dict) or not isinstance(preds, dict):
        return 0.0
    score = 0.0
    for k in refs.keys():
        if k in preds and str(preds[k]) == str(refs[k]):
            score += 1.0
    return score / max(1, len(refs.keys()))


def tool_call_sequence_score(
    predicted: List[Dict[str, Any]],
    reference: List[Dict[str, Any]],
    *,
    strict_order: bool = True,
) -> float:
    """
    Deterministic, non-LLM evaluation for tool call sequences.
    - strict_order=True: sequences must match in order; else score=0
    - strict_order=False: treat calls as parallel; sort both sides (name+args)

    Scoring:
    1) Sequence alignment gate: if sequences don't align (post-sort if non-strict), score=0
    2) Argument accuracy: per paired call (by position), average exact-match over reference arg keys
    3) Coverage penalty: if lengths differ, compare overlapping prefix only and multiply by (overlap/reference_len)
    """
    pred_calls = list(predicted or [])
    ref_calls = list(reference or [])

    # Edge cases
    if not pred_calls and not ref_calls:
        return 1.0
    if not pred_calls:
        warnings.warn("No predicted tool calls provided.")
        return 0.0
    if not ref_calls:
        warnings.warn("Reference tool calls are empty but predictions exist.")
        return 0.0

    # Non-strict: sort by name+args key to treat as parallel set
    if not strict_order:
        pred_calls = sorted(pred_calls, key=_sorted_key_for_call)
        ref_calls = sorted(ref_calls, key=_sorted_key_for_call)

    # Length mismatch handling
    if len(pred_calls) != len(ref_calls):
        overlap = min(len(pred_calls), len(ref_calls))
        warnings.warn(
            f"Length mismatch: predicted ({len(pred_calls)}) vs reference ({len(ref_calls)}). "
            f"Only the first {overlap} calls will be compared; applying coverage penalty."
        )
    else:
        overlap = len(ref_calls)

    # Sequence alignment gate (compare names on the compared portion)
    pred_seq = [c.get("name") for c in pred_calls[:overlap]]
    ref_seq = [c.get("name") for c in ref_calls[:overlap]]
    aligned = (pred_seq == ref_seq)
    if not aligned:
        return 0.0

    # Argument accuracy over paired calls
    arg_sum = 0.0
    for pc, rc in zip(pred_calls[:overlap], ref_calls[:overlap]):
        if pc.get("name") != rc.get("name"):
            continue
        arg_sum += _args_exact_match_score(pc.get("args", {}), rc.get("args", {}))

    # Average over reference length (as denominator), then coverage penalty
    base = arg_sum / max(1, len(ref_calls))
    coverage_penalty = overlap / max(1, len(ref_calls))
    return base * coverage_penalty

