# eval0 — Evaluation Toolkit for Agents, RAG, and UX

eval0 is a lightweight, extensible evaluation toolkit designed to help you measure the quality of LLM agents, RAG pipelines, tool use, citations, and end‑user experience (TTFT/TTLT). It integrates smoothly with the `spoon_ai` framework when you want LLM‑judged metrics or streaming callbacks, but it can also run with purely deterministic baselines.

## Highlights

- RAG metrics (non‑LLM and LLM‑judged):
  - Context Recall / Precision
  - MRR with semantic or LLM‑judged relevance
  - NDCG (optional)
- Generation metrics:
  - Answer Accuracy (exact/semantic or LLM‑judged)
  - Faithfulness (LLM‑only)
- Tool use:
  - Set‑based Precision/Recall/F1
  - Deterministic sequence scoring (order‑sensitive or order‑invariant)
- NLP metrics:
  - Semantic Similarity (cosine; pluggable encoder)
  - BLEU, ROUGE‑L (lightweight implementation; can use external libs)
- Citations:
  - Accuracy, Precision/Recall/F1 over citation IDs/URLs
- UX metrics:
  - TTFT/TTLT via spoon_ai streaming events or callback handler integration
- Synthetic dataset generation (single‑turn) from documents:
  - Single‑chunk and multi‑chunk Q/A generation using an LLM provider
  - Uses `spoon_ai.retrieval` BasicTextSplitter and DocumentLoader

---

## Install

From repo root:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip

# spoon-core (provides spoon_ai)
pip install -r ./spoon-core/requirements.txt
pip install -e ./spoon-core

# eval0 package (this folder)
pip install -e ./eval_package
```

Optional extras for better NLP metrics:

```bash
pip install sentence-transformers==3.0.1 sacrebleu==2.4.2 rouge-score==0.1.2
```

---

## Quickstart: Metrics

### RAG: Context Recall/Precision (non‑LLM)

```python
from eval0.metrics import rag

recall, precision = rag.context_recall_precision(
    retrieved_items=["p1","p2","p3"],
    ground_truth_items=["p2","pX"]
)
```

### RAG: LLM‑judged Context Matching

```python
import asyncio
from eval0.metrics import rag
from spoon_ai.llm.providers import OpenAIProvider

async def main():
    provider = OpenAIProvider()
    await provider.initialize({"api_key":"sk-...","model":"gpt-4o-mini"})

    recall, precision = await rag.context_recall_precision(
        retrieved_items=["..."],
        ground_truth_items=["..."],
        llm_provider=provider,      # or llm_providers=[p1,p2,...] with judge_aggregation
    )
    print(recall, precision)

asyncio.run(main())
```

### Generation: Answer Accuracy (semantic or LLM‑judged)

```python
from eval0.metrics import generation

# Non‑LLM semantic similarity threshold
score = generation.answer_accuracy("Paris", "The capital of France is Paris", semantic_threshold=0.7)

# LLM‑judged (uses spoon_ai provider)
# score = generation.answer_accuracy(pred, gold, llm_provider=provider)
```

### Generation: Faithfulness (LLM‑only)

```python
import asyncio
from eval0.metrics import generation
from spoon_ai.llm.providers import OpenAIProvider

async def main():
    provider = OpenAIProvider()
    await provider.initialize({"api_key":"sk-...","model":"gpt-4o-mini"})

    # Provide either a custom grader or the provider(s)
    score = await generation.faithfulness_llm_graded(
        claim_text="Claim produced by model",
        source_text="Supporting passage(s)",
        llm_provider=provider
    )
    print(score)

asyncio.run(main())
```

### Tool Use: Deterministic Scoring

```python
from eval0.metrics import tooluse

pred = [{"name":"search","args":{"q":"neo"}}, {"name":"fetch_price","args":{"sym":"NEO"}}]
ref  = [{"name":"search","args":{"q":"neo"}}, {"name":"fetch_price","args":{"sym":"NEO"}}]

# Set-based PR/F1
print(tooluse.tool_call_prf1(pred, ref, match_on_args=True))
print(tooluse.tool_call_accuracy(pred, ref, match_on_args=True))

# Order/args-aware sequence scoring
score = tooluse.tool_call_sequence_score(pred, ref, strict_order=True)
```

### UX: TTFT/TTLT

Event‑based:

```python
import asyncio
from eval0.tracing.spoon import ttft_ttlt_for_chat

async def main():
    ttft_ms, ttlt_ms = await ttft_ttlt_for_chat(chatbot, messages=[{"role":"user","content":"Hello"}])
    print(ttft_ms, ttlt_ms)

asyncio.run(main())
```

Callback‑based:

```python
from eval0.tracing.spoon import UXTimingCallback, ttft_ttlt_from_callback

cb = UXTimingCallback()
async for chunk in chatbot.astream(messages=[{"role":"user","content":"Hello"}], callbacks=[cb]):
    pass

print(ttft_ttlt_from_callback(cb))
```

---

## Synthetic Dataset Generation (Single‑Turn)

Generate single‑turn datasets from your documents (raw text, files, or directories). The builder uses `spoon_ai.retrieval`’s `BasicTextSplitter` and `DocumentLoader` for chunking/loading.

```python
import os
import asyncio
import pandas as pd
from eval0.datasets import SingleTurnDatasetBuilder
from spoon_ai.llm.providers import OpenAIProvider

RAW_DOCS = [
    "Neo is a blockchain platform ...",
    "Solana is a high-throughput blockchain ...",
]

async def main():
    provider = OpenAIProvider()
    await provider.initialize({"api_key": os.getenv("OPENAI_API_KEY"), "model": "gpt-4o-mini"})

    builder = SingleTurnDatasetBuilder(
        llm_provider=provider,
        documents=RAW_DOCS,        # or file/dir paths
        num_points=10,
        single_chunk_ratio=0.6,    # 60% single-chunk, 40% multi-chunk
        chunk_size=1000,
        overlap=200,
        multi_top_k=3,
        # encoder=my_encoder,      # optional for better semantic selection
    )

    df: pd.DataFrame = await builder.generate_async()
    print(df.head())               # columns: question, answer, relevant_chunks

asyncio.run(main())
```

How it works
- Single‑chunk examples: each chunk yields a Q/A that is answerable from that chunk alone (via LLM prompt).
- Multi‑chunk examples: a seed chunk is combined with the most similar chunks (semantic similarity) and the LLM generates a Q/A requiring multiple chunks.
- Output DataFrame has: question (str), answer (str), relevant_chunks (List[str]).

---

## Design Notes

- LLM‑judged paths accept a `spoon_ai` provider (or list) for multi‑judge aggregation:
  - Aggregations: `"union"` (any), `"intersection"` (all), `"majority"` (strict majority).
- Non‑LLM paths provide deterministic baselines (e.g., set overlap or semantic thresholds).
- You can plug in your own encoders for better similarity; otherwise a fallback bag‑of‑words cosine is used.
- For UX metrics, you can choose event streaming (simple) or callback integration (more control).

---

## Troubleshooting

- “pandas is required”: install it (`pip install pandas`).
- “spoon_ai is required”: ensure `pip install -e ./spoon-core` and your provider is initialized.
- OpenAI (or other providers) need proper environment variables (e.g., `OPENAI_API_KEY`). Check the `spoon-core` README for provider setup.

---

## License

MIT for eval0. See `spoon-core` for its license.
# eval0

Open evaluation toolkit for LLM agents, RAG systems, tool use, citations, and UX.

- Pure-Python, minimal deps, works standalone.
- Optional helpers to consume `spoon_ai` streaming events for TTFT/TTLT.

## Install

```bash
pip install -e ./eval0
```

## Quickstart

```python
from eval0.metrics import rag, generation, tooluse, nlp, citation, ux

# RAG
recall, precision = rag.context_recall_precision(
    retrieved_items=["a","b","c"],
    ground_truth_items=["a","x"]
)
mrr = rag.mrr([["a","b","c"]], [["a"]])
ndcg = rag.ndcg([["a","b","c"]], [[("a", 3), ("x", 2)]], k=3)

# Generation
acc = generation.answer_accuracy("Paris", "paris", normalize=True)

# Tool use
scores = tooluse.tool_call_prf1(
    predicted=[{"name":"search","args":{"q":"neo"}}],
    gold=[{"name":"search","args":{"q":"neo"}}],
    match_on_args=False
)

# NLP
bleu = nlp.bleu(["the cat is on the mat"], ["the cat is on mat"])
rouge = nlp.rouge_l_f1("the cat is on the mat", "the cat is on mat")
sim = nlp.semantic_similarity(
    "a quick brown fox", "a fast brown fox",
    encoder=None  # provide your own encoder(text)->vector for best results
)

# Citation
cit = citation.citation_prf1(
    predicted=["doi:10.1/abc", "https://x/y"],
    gold=["doi:10.1/abc"]
)

# UX (if you have spoon_ai events)
# ttft_ms, ttlt_ms = ux.ttft_ttlt_from_spoon_events(events)
```

## Design

- All metrics are pure functions with clear IO.
- BLEU/ROUGE-L and similarity have lightweight default implementations; you can plug in stronger libraries.
- TTFT/TTLT parser accepts `spoon_ai` ChatBot `astream_events()` outputs.


