from typing import List, Callable, Optional
import math


def _tokenize(text: str) -> List[str]:
    return (text or "").strip().split()


def _n_grams(tokens: List[str], n: int) -> List[tuple]:
    if n <= 0 or len(tokens) < n:
        return []
    return [tuple(tokens[i:i+n]) for i in range(len(tokens) - n + 1)]


def bleu(reference: str, hypothesis: str, max_n: int = 4, smooth: bool = True) -> float:
    """
    Simple BLEU-N (cumulative up to max_n) with optional add-one smoothing.
    """
    ref_toks = _tokenize(reference)
    hyp_toks = _tokenize(hypothesis)
    if not hyp_toks:
        return 0.0

    precisions = []
    for n in range(1, max_n + 1):
        ref_ngrams = _n_grams(ref_toks, n)
        hyp_ngrams = _n_grams(hyp_toks, n)
        if not hyp_ngrams:
            precisions.append(0.0)
            continue

        ref_counts = {}
        for g in ref_ngrams:
            ref_counts[g] = ref_counts.get(g, 0) + 1
        clip = 0
        hyp_counts = {}
        for g in hyp_ngrams:
            hyp_counts[g] = hyp_counts.get(g, 0) + 1
        for g, c in hyp_counts.items():
            clip += min(c, ref_counts.get(g, 0))

        if smooth:
            p_n = (clip + 1) / (len(hyp_ngrams) + 1)
        else:
            p_n = clip / len(hyp_ngrams) if len(hyp_ngrams) else 0.0
        precisions.append(p_n)

    # geometric mean
    if any(p == 0 for p in precisions):
        geo = 0.0
    else:
        geo = math.exp(sum(math.log(p) for p in precisions) / max_n)

    # brevity penalty
    ref_len = len(ref_toks)
    hyp_len = len(hyp_toks)
    if hyp_len == 0:
        return 0.0
    bp = 1.0 if hyp_len > ref_len else math.exp(1 - ref_len / hyp_len) if hyp_len > 0 else 0.0

    return bp * geo


def _lcs(a: List[str], b: List[str]) -> int:
    # classic DP for LCS length
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if a[i - 1] == b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[m][n]


def rouge_l_f1(reference: str, hypothesis: str) -> float:
    """
    ROUGE-L F1 using LCS.
    """
    ref = _tokenize(reference)
    hyp = _tokenize(hypothesis)
    if not ref and not hyp:
        return 1.0
    if not ref or not hyp:
        return 0.0
    lcs = _lcs(ref, hyp)
    prec = lcs / len(hyp) if hyp else 0.0
    rec = lcs / len(ref) if ref else 0.0
    if prec + rec == 0:
        return 0.0
    return 2 * prec * rec / (prec + rec)


def cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def semantic_similarity(
    text_a: str,
    text_b: str,
    encoder: Optional[Callable[[str], List[float]]] = None,
) -> float:
    """
    Returns cosine similarity between vectorized texts.
    - Provide `encoder(text)->vector` for best results (e.g., sentence-transformers).
    - Without encoder, falls back to a simple bag-of-words tf-idf-lite cosine.
    """
    if encoder is not None:
        try:
            va = encoder(text_a)
            vb = encoder(text_b)
            return cosine_similarity(va, vb)
        except Exception:
            return 0.0

    # Lightweight fallback: bag-of-words counts cosine
    def bow(text: str) -> List[float]:
        toks = [t.lower() for t in _tokenize(text)]
        vocab = {}
        for t in toks:
            vocab[t] = vocab.get(t, 0) + 1
        # project into sorted vocab space for stable cosine
        items = sorted(vocab.items())
        return [float(v) for _, v in items]

    # align sparse spaces by merging vocabularies
    toks_a = [t.lower() for t in _tokenize(text_a)]
    toks_b = [t.lower() for t in _tokenize(text_b)]
    vocab = sorted(set(toks_a) | set(toks_b))
    vec_a = [float(toks_a.count(w)) for w in vocab]
    vec_b = [float(toks_b.count(w)) for w in vocab]
    return cosine_similarity(vec_a, vec_b)


