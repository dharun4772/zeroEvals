from typing import List, Dict


def _norm(s: str) -> str:
    return (s or "").strip().lower()


def _to_set(items: List[str]) -> set:
    return { _norm(x) for x in (items or []) if _norm(x) }


def citation_prf1(predicted: List[str], gold: List[str]) -> Dict[str, float]:
    """
    Precision/Recall/F1 over citation IDs/URLs (string-matched, case-insensitive).
    """
    p = _to_set(predicted)
    g = _to_set(gold)

    tp = len(p & g)
    fp = len(p - g)
    fn = len(g - p)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    return {"precision": precision, "recall": recall, "f1": f1}


def citation_accuracy(predicted: List[str], gold: List[str]) -> float:
    """
    Accuracy = 1.0 if exact set match (case-insensitive), else 0.0.
    """
    return 1.0 if _to_set(predicted) == _to_set(gold) else 0.0


