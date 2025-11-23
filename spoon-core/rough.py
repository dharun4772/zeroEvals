# import asyncio
# from spoon_ai.llm.providers import OpenAIProvider
# from spoon_ai.schema import Message
# from eval0.tracing.spoon import UXTimingCallback
import os
# from dotenv import load_dotenv
# load_dotenv(override=True)
# async def main():
#     provider = OpenAIProvider()

#     await provider.initialize({
#         "api_key": os.getenv("OPENAI_API_KEY"),
#         "model": "gpt-4o-mini",    # or any OpenAI model
#     })

#     # Create the callback
#     ux = UXTimingCallback()

#     messages = [
#         Message(role="system", content="You are a helpful assistant."),
#         Message(role="user", content="Hello! How do I use this agent?")
#     ]

#     # Use the streaming path because callbacks only work here
#     async for chunk in provider.chat_stream(
#         messages=messages,
#         callbacks=[ux]        # <-- attach callback here
#     ):
#         print(chunk.delta, end="")

#     # After streaming finishes → compute TTFT and TTLT
#     ttft, ttlt = ux.ttft_ttlt_ms()

#     print(f"TTFT: {ttft:.2f} ms")
#     print(f"TTLT: {ttlt:.2f} ms")

# if __name__ == "__main__":
#     asyncio.run(main())


# import asyncio
# import json
# from spoon_ai.llm.providers import OpenAIProvider
# from eval0.metrics.rag import context_recall_precision

# async def main():
#     provider = OpenAIProvider()
#     await provider.initialize({
#         "api_key": os.getenv("OPENAI_API_KEY"),
#         "model": "gpt-4o-mini"
#     })

#     retrieved = ["apple", "banana"]
#     gold = ["banana"]

#     r, p = await context_recall_precision(
#         retrieved,
#         gold,
#         llm_provider=provider,
#     )

#     print("Recall:", r)
#     print("Precision:", p)

# asyncio.run(main())


# import asyncio
# from eval0.metrics.rag import mrr

# class FakeProv1:
#     async def chat(self, messages):
#         return type("R", (), {"content": "[[0,0]]"})

# class FakeProv2:
#     async def chat(self, messages):
#         return type("R", (), {"content": "[]"})

# async def main():
#     ranked = [["A"]]
#     gold = [["A"]]

#     result = await mrr(
#         ranked,
#         gold,
#         llm_providers=[FakeProv1(), FakeProv2()],
#         judge_aggregation="majority"
#     )
#     print(result)

# asyncio.run(main())


# save as: test_single_turn_basic.py
import os
import asyncio
import pandas as pd
from eval0.datasets import SingleTurnDatasetBuilder
from spoon_ai.llm.providers import OpenAIProvider  # or AnthropicProvider/GeminiProvider/etc.

# Optional: better semantic similarity for multi-chunk selection
# from sentence_transformers import SentenceTransformer
# st_model = SentenceTransformer("all-MiniLM-L6-v2")
# def encode(text: str): return st_model.encode(text).tolist()

RAW_DOCS = [
    """Neo is a blockchain platform and cryptocurrency designed to digitize assets using smart contracts.
    It supports a developer-friendly environment with multiple programming languages and a robust dApp ecosystem.""",
    """Solana is a high-throughput blockchain known for low transaction fees and fast confirmation times.
    It uses a unique Proof-of-History mechanism to achieve high performance."""
]

async def main():
    # 1) Init LLM provider (make sure OPENAI_API_KEY is set in env if using OpenAIProvider)
    api_key = os.getenv("OPENAI_API_KEY", "YOUR_OPENAI_KEY")
    provider = OpenAIProvider()
    await provider.initialize({"api_key": api_key, "model": "gpt-4o-mini"})  # choose your model

    # 2) Build dataset generator
    builder = SingleTurnDatasetBuilder(
        llm_provider=provider,
        documents=RAW_DOCS,             # can be raw strings or file/directory paths
        num_points=6,                    # total rows to generate
        single_chunk_ratio=0.5,            # 50% single-chunk, 50% multi-chunk
        chunk_size=800,
        overlap=120,
        multi_top_k=3,
        # encoder=encode,               # uncomment if using sentence-transformers
    )

    # 3) Generate dataset (async)
    df: pd.DataFrame = await builder.generate_async()
    print(df.head())
    print("\nSchema:", list(df.columns))
    print("\nSample row:\n", df.iloc[0])

if __name__ == "__main__":
    asyncio.run(main())