DEFAULT_CONTEXT_MATCH_PROMPT = (
    "You are an evaluator for retrieval-augmented generation.\n"
    "You are given two lists:\n"
    "- Retrieved passages: an ordered list R[0..n-1]\n"
    "- Ground-truth passages: an ordered list G[0..m-1]\n\n"
    "Task: determine which retrieved passages contain information that is relevant to and supports\n"
    "any of the ground-truth passages. Consider relevance as factual support for answering questions or\n"
    "covering the same key facts. Do not mark passages as relevant for superficial lexical overlap only.\n\n"
    "Output strictly a JSON array of matched index pairs [[ri, gj], ...] where ri is the index in R and\n"
    "gj is the index in G (0-based). Do not include any extra text.\n"
)


