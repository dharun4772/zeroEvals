from __future__ import annotations

import asyncio
import json
import math
import random
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
import os

from ..metrics.nlp import semantic_similarity

try:
    import pandas as pd  # type: ignore
except Exception as _e:  # pragma: no cover
    pd = None


def _ensure_pandas():
    if pd is None:
        raise RuntimeError("pandas is required for dataset generation. Please install `pandas`.")


def _default_single_chunk_prompt() -> str:
    return (
        "You are a dataset generator. Given a single text chunk, create ONE question that can be "
        "answered using ONLY this chunk, and provide the correct answer. Return JSON strictly as:\n"
        '{"question": "...", "answer": "..."}\n'
        "Make the question specific and unambiguous."
    )


def _default_multi_chunk_prompt() -> str:
    return (
        "You are a dataset generator. Given multiple text chunks, create ONE question that requires "
        "combining information from MULTIPLE chunks to answer, and provide the correct answer. Return JSON strictly as:\n"
        '{"question": "...", "answer": "..."}\n'
        "Ensure the answer is supported by the provided chunks."
    )


async def _call_llm_chat(
    provider: Any,
    system_prompt: str,
    user_payload: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """
    Call a spoon_ai-style provider.chat with Message[] and parse a JSON object from the response.
    """
    try:
        from spoon_ai.schema import Message  # type: ignore
    except Exception as e:  # pragma: no cover
        raise RuntimeError("spoon_ai is required to call the provided LLM provider") from e

    messages = [
        Message(role="system", content=system_prompt),
        Message(role="user", content=json.dumps(user_payload, ensure_ascii=False)),
    ]

    try:
        resp = await provider.chat(messages)  # expects async .chat
        text = (getattr(resp, "content", None) or "").strip()
        # Try parse JSON directly, else try to extract JSON object
        try:
            data = json.loads(text)
        except Exception:
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1 and end > start:
                data = json.loads(text[start : end + 1])
            else:
                return None
        if not isinstance(data, dict):
            return None
        # must contain question/answer
        if "question" not in data or "answer" not in data:
            return None
        return {"question": str(data["question"]).strip(), "answer": str(data["answer"]).strip()}
    except Exception:
        return None


def _run_async(coro):
    """
    Run an async coroutine from sync context safely.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        # Create a new loop in a separate thread
        return asyncio.run(asyncio.to_thread(lambda: asyncio.run(coro)))
    else:
        return asyncio.run(coro)


@dataclass
class SingleChunkGenerator:
    """
    Generates single-turn Q/A from individual chunks.
    """

    llm_provider: Any
    system_prompt: str = _default_single_chunk_prompt()

    async def generate_for_chunk(self, chunk: str) :  # -> Optional[Dict[str, Any]]
        payload = {"chunk": chunk}
        return await _call_llm_chat(self.llm_provider, self.system_prompt, payload)


@dataclass
class MultiChunkGenerator:
    """
    Generates single-turn Q/A from multiple related chunks.

    The generator selects top_k similar chunks around a seed chunk using semantic similarity.
    """

    llm_provider: Any
    system_prompt: str = _default_multi_chunk_prompt()
    top_k: int = 3
    encoder: Optional[Callable[[str], List[float]]] = None

    def select_similar_chunks(self, seed: str, pool: Sequence[str]) -> List[str]:
        """
        Returns top_k chunks most similar to seed (excluding seed itself).
        """
        scored: List[Tuple[float, str]] = []
        for c in pool:
            if c is seed:
                continue
            s = semantic_similarity(seed, c, encoder=self.encoder)
            scored.append((s, c))
        scored.sort(key=lambda x: x[0], reverse=True)
        chosen = [c for _, c in scored[: max(0, self.top_k - 1)]]  # excluding seed
        return [seed] + chosen if chosen else [seed]

    async def generate_for_seed(self, seed: str, pool: Sequence[str]) :  # -> Optional[Dict[str, Any]]
        chunks = self.select_similar_chunks(seed, pool)
        payload = {"chunks": chunks}
        return await _call_llm_chat(self.llm_provider, self.system_prompt, payload)


@dataclass
class SingleTurnDatasetBuilder:
    """
    Build single-turn synthetic datasets with a mix of single-chunk and multi-chunk questions.

    Parameters:
        llm_provider: spoon_ai provider with async .chat(Message[]) -> LLMResponse
        documents: list of raw text documents
        num_points: total number of rows to produce
        single_chunk_ratio: float in [0,1]; fraction of rows to sample from single-chunk generator
        chunk_size, overlap: parameters for simple chunker
        multi_top_k: number of total chunks (including seed) per multi-chunk question
        encoder: optional embedding function for semantic similarity in multi-chunk selection
    """

    llm_provider: Any
    documents: List[str]
    num_points: int
    single_chunk_ratio: float
    chunk_size: int = 1200
    overlap: int = 150
    multi_top_k: int = 3
    encoder: Optional[Callable[[str], List[float]]] = None

    def _build_chunk_pool(self) :  # -> List[str]
        """
        Build a pool of chunk texts using spoon_ai's BasicTextSplitter and DocumentLoader.
        - If an entry in `documents` is a filesystem path, we load it via DocumentLoader (file or directory).
        - Otherwise we treat the entry as raw text and split it via BasicTextSplitter.
        """
        try:
            from spoon_ai.retrieval.document_loader import BasicTaskError  # type: ignore
        except Exception:
            # Older versions may not have BasicTaskError; ignore
            BasicTaskError = Exception  # type: ignore
        try:
            from spoon_ai.retrieval.document_loader import BasicTextSplitter, DocumentLoader  # type: ignore
            from spoon_ai.retrieval.base import Document  # type: ignore
        except Exception as e:
            raise RuntimeError("spoon_ai.retrieval components are required for dataset chunking") from e

        # Configure splitter once
        splitter = BasicTextSplitter(chunk_size=self.chunk_size, chunk_overlap=self.overlap)
        loader = DocumentLoader()
        # Override loader's internal splitter to match our parameters
        try:
            loader.text_splitter = splitter  # type: ignore[attr-defined]
        except Exception:
            pass

        all_chunks: List[str] = []
        for entry in self.documents:
            if isinstance(entry, str) and os.path.exists(entry):
                # Load from filesystem (file or directory). loader returns split Documents.
                try:
                    if os.path.isdir(entry):
                        docs = loader.load_directory(entry)  # already split
                    else:
                        docs = loader.load_file(entry)  # already split
                except Exception:
                    docs = []
            else:
                # Treat as raw text, wrap into Document and split
                raw = entry or ""
                base_doc = Document(page_content=str(raw), metadata={})
                docs = splitter.split_documents([base_doc])

            for d in docs:
                text = (getattr(d, "page_content", None) or "").strip()
                if text:
                    all_chunks.append(text)

        return all_chunks

    async def generate_async(self) :  # -> "pd.DataFrame"
        _ensure_pandas()
        pool = self._build_chunk_pool()
        if not pool:
            raise ValueError("No chunks produced from documents; check inputs or chunking parameters.")

        n_single = int(round(self.num_points * max(0.0, min(1.0, self.single_chunk_ratio))))
        n_multi = max(0, self.num_points - n_single)

        single_gen = SingleChunkGenerator(self.llm_provider)
        multi_gen = MultiChunkGenerator(self.llm_provider, top_k=self.multi_top_k, encoder=self.encoder)

        rows: List[Dict[str, Any]] = []

        # ------- Single-chunk examples -------
        if n_single > 0:
            # sample with replacement if needed
            single_seeds = [random.choice(pool) for _ in range(n_single)]
            tasks = [single_gen.generate_for_chunk(ch) for ch in single_seeds]
            single_results = await asyncio.gather(*tasks, return_exceptions=True)
            for ch, res in zip(single_seeds, single_results):
                if isinstance(res, Exception) or res is None:
                    continue
                rows.append({
                    "question": res["question"],
                    "answer": res["answer"],
                    "relevant_chunks": [ch],
                })

        # ------- Multi-chunk examples -------
        if n_multi > 0:
            multi_seeds = [random.choice(pool) for _ in range(n_multi)]
            tasks = [multi_gen.generate_for_seed(seed, pool) for seed in multi_seeds]
            multi_results = await asyncio.gather(*tasks, return_exceptions=True)
            for seed, res in zip(multi_seeds, multi_results):
                if isinstance(res, Exception) or res is None:
                    continue
                # re-run selection to record chunks used (same deterministic order for this call)
                chosen = multi_gen.select_similar_chunks(seed, pool)
                rows.append({
                    "question": res["question"],
                    "answer": res["answer"],
                    "relevant_chunks": chosen,
                })

        # Build DataFrame
        return pd.DataFrame(rows, columns=["question", "answer", "relevant_chunks"])  # type: ignore

    def generate(self) :  # -> "pd.DataFrame"
        """
        Synchronous wrapper around generate_async().
        """
        return _run_async(self.generate_async())


