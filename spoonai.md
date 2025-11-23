# SpoonAI Framework Guide

This document consolidates practical, code-level guidance for building AI agents with `spoon_ai` in Python, covering setup, LLM providers, agents, tools, memory, graphs, MCP, payments, retrieval, observability, and best practices.

## Overview

- Core primitives: `ChatBot`, `BaseAgent` subclasses (`ToolCallAgent`, `SpoonReactAI`, `GraphAgent`), `ToolManager` and `BaseTool`, `StateGraph`.
- Unified LLM architecture with fallback, load balancing, monitoring, and normalization.
- First-class MCP tool integration and auto-registration of paywalled x402 tools.
- Short-term memory management with trimming/summarization and checkpointing.
- Graph-based workflows with routing, parallel groups, and summarization nodes.

## Installation and Config

- Python `3.12+` recommended.
- Install project requirements and load `.env`:
  - `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `GEMINI_API_KEY`
  - Optional Web3 and tooling: `PRIVATE_KEY`, `RPC_URL`, `TURNKEY_*`, `TAVILY_API_KEY`, `OKX_*`
- When importing `spoon_ai` in Python, configuration is read from environment variables. CLI tooling can read `config.json` and export to environment for you.

References:
- `repos/spoon-core-main/README.md:77–118`

## LLM Architecture

- Use `ChatBot` with the LLM Manager by default; provider selection is environment-first.
- Providers: OpenAI, Anthropic, Gemini, DeepSeek, OpenRouter (OpenAI-compatible base URL).
- Fallback, load balancing, monitoring and streaming are managed by `LLMManager`.

Basic chat and tools:

```python
import asyncio
from spoon_ai.llm import LLMManager, ConfigurationManager

async def main():
    cm = ConfigurationManager()
    llm = LLMManager(cm)
    res = await llm.chat([{"role": "user", "content": "Hello"}])
    print(res.content)

    tools = [{"name": "get_weather", "description": "Get weather"}]
    res = await llm.chat_with_tools(
        messages=[{"role": "user", "content": "What's the weather?"}],
        tools=tools,
        provider="openai",
    )
    print(res.content)

asyncio.run(main())
```

References:
- `repos/spoon-core-main/README.md:295–329`
- `repos/spoon-core-main/spoon_ai/llm/README.md:34–69`
- `repos/spoon-core-main/spoon_ai/llm/manager.py:551–581`

OpenRouter via OpenAI-compatible interface:

```python
from spoon_ai.chat import ChatBot
from spoon_ai.agents import SpoonReactAI

openrouter_agent = SpoonReactAI(
    llm=ChatBot(
        model_name="anthropic/claude-sonnet-4",
        llm_provider="openai",
        base_url="https://openrouter.ai/api/v1",
    )
)
```

References:
- `repos/spoon-core-main/README.md:446–471`

Provider configuration and fallback:

```python
from spoon_ai.llm import LLMManager
llm = LLMManager()
llm.set_fallback_chain(["openai", "anthropic", "gemini"])
```

References:
- `repos/spoon-core-main/README.md:390–401`
- `repos/spoon-core-main/spoon_ai/llm/manager.py:799–815`

Monitoring and stats:

```python
from spoon_ai.llm import get_debug_logger, get_metrics_collector
debug = get_debug_logger()
metrics = get_metrics_collector()
stats = metrics.get_provider_stats("openai")
```

References:
- `repos/spoon-core-main/README.md:426–444`

## ChatBot and Memory

- `ChatBot` uses the LLM Manager and supports short-term memory strategies.
- Memory strategies: `summarize` (LLM summarization) or `trim` (heuristic token capping).
- Checkpointing: save/restore/list per thread via `ShortTermMemoryManager`.

Usage:

```python
from spoon_ai.chat import ChatBot, ShortTermMemoryConfig

chatbot = ChatBot(
    llm_provider="openai",
    model_name="gpt-4.1",
    enable_short_term_memory=True,
    short_term_memory_config=ShortTermMemoryConfig(
        enabled=True,
        strategy="summarize",
        max_tokens=8000,
        messages_to_keep=5,
    ),
)

response = await chatbot.ask([
    {"role": "user", "content": "Plan a trip to Kyoto"}
])
```

References:
- `repos/spoon-core-main/spoon_ai/chat.py:100–171`
- `repos/spoon-core-main/spoon_ai/memory/short_term_manager.py:76–157`
- `repos/spoon-core-main/spoon_ai/memory/short_term_manager.py:158–237`

## Tools

- Define tools by extending `BaseTool` and register with `ToolManager`.
- Tools can be native or MCP-backed; SpoonReactAI and graph tooling can combine both.

Define a tool:

```python
from spoon_ai.tools.base import BaseTool

class MyTool(BaseTool):
    name = "my_tool"
    description = "Example"
    parameters = {
        "type": "object",
        "properties": {"param": {"type": "string"}},
        "required": ["param"],
    }
    async def execute(self, param: str) -> str:
        return f"ok: {param}"
```

Register and execute:

```python
from spoon_ai.tools import ToolManager
tm = ToolManager([MyTool()])
result = await tm.execute(name="my_tool", tool_input={"param": "x"})
```

References:
- `repos/spoon-core-main/spoon_ai/tools/base.py:7–33`
- `repos/spoon-core-main/spoon_ai/tools/tool_manager.py:10–63`

MCP tools:

- Wrap external tools and transport via `MCPTool` with `stdio`, `SSE`, `WS`, or HTTP streaming.
- Dynamic parameter discovery and health checks are built in.

```python
from spoon_ai.tools.mcp_tool import MCPTool

mcp_tool = MCPTool(
    name="tavily-search",
    description="Web search",
    mcp_config={"command": "npx", "args": ["--yes", "tavily-mcp"], "env": {"TAVILY_API_KEY": "..."}},
)
```

References:
- `repos/spoon-core-main/spoon_ai/tools/mcp_tool.py:25–73`
- `repos/spoon-core-main/spoon_ai/tools/mcp_tool.py:124–181`

Toolkit integration (optional):

- Import toolkits for crypto, data platforms, storage, social; tools may require external deps.
- See configuration flags in `ToolkitConfig`.

References:
- `repos/spoon-core-main/spoon_ai/tools/toolkit_integration.py:1–33`
- `repos/spoon-core-main/spoon_ai/tools/toolkit_integration.py:322–371`

## Agents

### ToolCallAgent

- ReAct-style agent that selects and invokes tools.
- Supports MCP tool caching, finish-reason termination, and error-aware tool execution.

```python
from spoon_ai.agents.toolcall import ToolCallAgent
from spoon_ai.tools import ToolManager
from spoon_ai.chat import ChatBot
from pydantic import Field

class MyAgent(ToolCallAgent):
    name = "my_agent"
    system_prompt = "You have tools"
    next_step_prompt = "Decide next action"
    available_tools: ToolManager = Field(default_factory=lambda: ToolManager([MyTool()]))

agent = MyAgent(llm=ChatBot(llm_provider="openai", model_name="gpt-4.1"))
res = await agent.run("Use my_tool")
```

References:
- `repos/spoon-core-main/spoon_ai/agents/toolcall.py:23–41`
- `repos/spoon-core-main/spoon_ai/agents/toolcall.py:109–206`
- `repos/spoon-core-main/spoon_ai/agents/toolcall.py:327–401`

### SpoonReactAI

- A `ToolCallAgent` variant with MCP client mixin and prompt templating.
- Auto-attaches x402 payment tools when `X402_*` config is present.

```python
from spoon_ai.agents.spoon_react import SpoonReactAI
agent = SpoonReactAI()  # auto-selects optimal provider via ConfigurationManager
await agent.initialize()
result = await agent.run("Search web for latest Bitcoin price")
```

References:
- `repos/spoon-core-main/spoon_ai/agents/spoon_react.py:37–57`
- `repos/spoon-core-main/spoon_ai/agents/spoon_react.py:126–160`

### GraphAgent

- Executes `StateGraph` workflows instead of per-step ReAct.
- Good for multi-step pipelines, routing, parallelism, and synthesis.

```python
from spoon_ai.graph import StateGraph
from spoon_ai.agents.graph_agent import GraphAgent
from spoon_ai.chat import ChatBot

def inc(state):
    return {"counter": state.get("counter", 0) + 1}

graph = StateGraph(dict)
graph.add_node("inc", inc)
graph.set_entry_point("inc").add_edge("inc", "__end__")

agent = GraphAgent(name="workflow", description="demo", llm=ChatBot(), graph=graph)
out = await agent.run("start")
```

References:
- `repos/spoon-core-main/spoon_ai/agents/graph_agent.py:19–39`
- `repos/spoon-core-main/spoon_ai/agents/graph_agent.py:74–154`

## Graph System

- `StateGraph` provides nodes, edges, conditional routing, parallel groups, intelligent/LLM routing, and summarization.
- Checkpointing via `InMemoryCheckpointer` and state history helpers.

Key APIs:

- Add nodes: `add_node(name, handler)`
- Conditional edges: `add_conditional_edges(start, router_fn, path_map)`
- Parallel execution: `add_parallel_group(name, nodes, config)`
- Summarization: `SummarizationNode` to compress history before LLM calls
- Entry/End markers: `set_entry_point`, `__end__`

References:
- `repos/spoon-core-main/spoon_ai/graph/engine.py:279–399`
- `repos/spoon-core-main/spoon_ai/graph/engine.py:401–428`
- `repos/spoon-core-main/spoon_ai/graph/engine.py:219–277`
- `repos/spoon-core-main/spoon_ai/graph/builder.py:147–232`

Example (live research assistant):

```python
from spoon_ai.graph import StateGraph
from spoon_ai.agents.graph_agent import GraphAgent
from spoon_ai.chat import ChatBot

# Build nodes and routing (see example file for full flow)
research_graph = StateGraph(dict)
# ... add nodes and conditional edges ...

agent = GraphAgent(
    name="live_research_assistant",
    description="LLM + tavily-search",
    llm=ChatBot(),
    graph=research_graph,
    preserve_state=False,
)
result = await agent.run("What's the latest on AI?")
```

References:
- `repos/spoon-core-main/examples/agent/graph_agent_demo.py:648–676`

## MCP Integration

- Use `MCPTool` directly or via graph `HighLevelGraphAPI` and `MCPIntegrationManager`.
- Register tool specs by intent and create tools on demand.

```python
from spoon_ai.graph.builder import HighLevelGraphAPI, MCPToolSpec

api = HighLevelGraphAPI(state_schema=dict)
api.register_mcp_tool(
    intent_category="news",
    spec=MCPToolSpec(name="tavily-search"),
    config={"command": "npx", "args": ["--yes", "tavily-mcp"], "env": {"TAVILY_API_KEY": "..."}},
)

tool = api.create_mcp_tool("tavily-search")
```

References:
- `repos/spoon-core-main/spoon_ai/graph/mcp_integration.py:69–125`
- `repos/spoon-core-main/spoon_ai/tools/README_MCP_TOOLS.md:1–35`

## Payments (x402)

- Configure `X402_*` env vars to enable payments and paywalled endpoints.
- Auto-registered tools in `SpoonReactAI`: `x402_create_payment`, `x402_paywalled_request`.
- CLI helpers: `python -m spoon_ai.payments.cli ...` and FastAPI gateway.

References:
- `repos/spoon-core-main/README.md:125–173`
- `repos/spoon-core-main/spoon_ai/agents/spoon_react.py:126–160`

## Turnkey SDK

- Secure signing for EVM transactions/messages via `Turnkey`.
- Tools provided in `turnkey_tools.py` for operations.

References:
- `repos/spoon-core-main/README.md:331–352`
- `repos/spoon-core-main/spoon_ai/tools/turnkey_tools.py:1–25`

## Retrieval

- Retrieval clients: `ChromaClient`, `QdrantClient` via `get_retrieval_client`.
- Use agents’ `add_documents` or custom RAG mixins for indexing.

References:
- `repos/spoon-core-main/spoon_ai/retrieval/__init__.py:1–15`
- `repos/spoon-core-main/spoon_ai/agents/base.py:391–405`

## Observability

- Callbacks: `StreamingStdOutCallbackHandler`, `StreamEventCallbackHandler`, `StreamingStatisticsCallback`.
- Streaming tokens and tool events via `ChatBot.astream_events` and run log patches.

Examples:

```python
from spoon_ai.chat import ChatBot
from spoon_ai.callbacks import StreamingStdOutCallbackHandler

chatbot = ChatBot(llm_provider="openai")
async for chunk in chatbot.astream([
    {"role": "user", "content": "Explain MPC wallets"}
], callbacks=[StreamingStdOutCallbackHandler()]):
    pass
```

References:
- `repos/spoon-core-main/spoon_ai/callbacks/__init__.py:1–48`
- `repos/spoon-core-main/spoon_ai/chat.py:760–939`
- `repos/spoon-core-main/spoon_ai/runnables/__init__.py:1–25`

## Examples

Simple weather agent with a tool:

```python
from spoon_ai.agents.toolcall import ToolCallAgent
from spoon_ai.tools import ToolManager
from spoon_ai.tools.base import BaseTool
from spoon_ai.chat import ChatBot
from pydantic import Field
import aiohttp

class SmartWeatherTool(BaseTool):
    name = "smart_weather"
    description = "Get weather and outfit suggestions"
    parameters = {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}
    async def execute(self, city: str) -> str:
        async with aiohttp.ClientSession() as s:
            geocode = await (await s.get(f"https://nominatim.openstreetmap.org/search?q={city}&format=json&limit=1")).json()
        lat, lon = geocode[0]["lat"], geocode[0]["lon"]
        async with aiohttp.ClientSession() as s:
            weather = await (await s.get(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true&timezone=auto")).json()
        t = weather.get("current_weather", {}).get("temperature")
        return f"City {city}, Temp {t}°C"

class MyInfoAgent(ToolCallAgent):
    name = "my_info_agent"
    system_prompt = "You can use tools"
    next_step_prompt = "Decide next"
    max_steps = 5
    available_tools: ToolManager = Field(default_factory=lambda: ToolManager([SmartWeatherTool()]))

async def main():
    agent = MyInfoAgent(llm=ChatBot(llm_provider="openai", model_name="gpt-4.1"))
    agent.clear()
    print(await agent.run("Weather in Hong Kong?"))
```

References:
- `repos/spoon-core-main/examples/agent/my_agent_demo.py:12–75`
- `repos/spoon-core-main/examples/agent/my_agent_demo.py:78–121`

Graph demo with live tool integration:

References:
- `repos/spoon-core-main/examples/agent/graph_agent_demo.py:33–154`
- `repos/spoon-core-main/examples/agent/graph_agent_demo.py:606–705`

## Usage Patterns

- ReAct loop: subclass `ToolCallAgent`, supply `system_prompt`, `next_step_prompt`, and `available_tools`; call `agent.run()` with a user request.
- Step termination: when no tool calls are chosen and finish reason indicates completion, `ToolCallAgent.run()` returns early with final content (`repos/spoon-core-main/spoon_ai/agents/toolcall.py:208–173`).
- Memory-first chat: use `ChatBot.ask()` for single-shot interactions with optional short-term memory summarization (`repos/spoon-core-main/spoon_ai/chat.py:959–981`).
- Graph workflows: build a `StateGraph` with analysis → domain research → validation → synthesis nodes; route using `add_conditional_edges` and end with `__end__` (`repos/spoon-core-main/spoon_ai/graph/engine.py:279–399`).
- Observability: stream structured events with `ChatBot.astream_events()` to capture prompts, LLM start/end, token stream, and tool events (`repos/spoon-core-main/spoon_ai/chat.py:760–939`).

## Running the Examples

- Prepare environment:
  - Create `.env` with `OPENAI_API_KEY` (and other provider keys as needed).
  - For live web search via Tavily MCP, set `TAVILY_API_KEY` and run the MCP server per its instructions.

- Run the tool-call agent demo:

```
python repos/spoon-core-main/examples/agent/my_agent_demo.py
```

- Run the graph research assistant demo:

```
python repos/spoon-core-main/examples/agent/graph_agent_demo.py
```

Notes:
- The demos load `.env` automatically (`repos/spoon-core-main/examples/agent/my_agent_demo.py:10`, `repos/spoon-core-main/examples/agent/graph_agent_demo.py:26–28`).
- The graph demo expects an MCP `tavily-search` tool; ensure the server is running before execution (`repos/spoon-core-main/examples/agent/graph_agent_demo.py:698–701`).

## Best Practices

- Prefer `ChatBot` with LLM Manager; `use_llm_manager=False` is deprecated and auto-corrected.
- Configure through environment variables; CLI `config.json` is for CLI workflows only.
- Use tool schemas (`parameters`) that match provider expectations for function calling.
- For MCP tools, ensure transport and env are correct; dynamic schema loading is deferred and retried.
- Enable short-term memory summarization for long conversations; handle `latest_summary` and checkpoint APIs as needed.
- For OpenRouter, set `llm_provider="openai"` and override `base_url` appropriately.
- Use fallback chains and `health_check_all()` in production to improve resilience.

References:
- `repos/spoon-core-main/spoon_ai/chat.py:135–171`
- `repos/spoon-core-main/spoon_ai/llm/README.md:628–636`
- `repos/spoon-core-main/spoon_ai/llm/manager.py:835–872`

## Troubleshooting

- Provider not found: ensure provider modules are imported and registered.
- Configuration errors: verify required env vars like `OPENAI_API_KEY` are set.
- Authentication/rate limits: use retries and fallback chains via `LLMManager`.
- MCP tool execution failures: verify `mcp_config` transport and server health.
- Finish-reason termination: `ToolCallAgent` can return final content early when no tools are selected.

References:
- `repos/spoon-core-main/spoon_ai/llm/README.md:393–516`
- `repos/spoon-core-main/spoon_ai/agents/toolcall.py:423–434`