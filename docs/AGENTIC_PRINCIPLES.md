# Agentic AI principles in newsroom-ai

This project is a working reference for building agentic systems responsibly. Each principle below
names the concrete mechanism that implements it and where to find it in the code.

| # | Principle | How it is implemented | Where |
|---|---|---|---|
| 1 | **Single responsibility** | Agents, each with one job and a typed input/output contract | `agents/` |
| 2 | **Explicit orchestration** | A LangGraph `StateGraph`: parallel branches, a join, a bounded loop, an approval gate | `agents/pipeline.py` |
| 3 | **Right-sized models** | Every agent declares a tier; a router maps `fast` / `smart` to different models per provider | `agents/llm.py` · `LlmRouter` |
| 4 | **Structured outputs** | LangChain `with_structured_output` against Pydantic schemas, with automatic retries | `agents/llm.py` · `newsroom_core/models.py` |
| 5 | **Least privilege** | Each agent gets a scoped view of the MCP server with an allowlist and a call budget | `agents/guardrails.py` · `TOOL_POLICY` |
| 6 | **Untrusted input** | Web text is sanitized against prompt injection and wrapped as `<source>` data in prompts | `agents/guardrails.py` · `sanitize_untrusted` |
| 7 | **Content policy** | Explicit, graphic, self-harm and hate topics are excluded before any model sees them | `agents/guardrails.py` · `policy_violation` |
| 8 | **Grounding** | Names and numbers on air must appear in the source or the fact sheet | `agents/agents/editor.py` |
| 9 | **Verification in code** | Market numbers, quiz answers and attribution are checked deterministically, not by an LLM | `agents/agents/editor.py` · `QuizMaster.validate` |
| 10 | **Bounded autonomy** | At most two revision rounds; per-run LLM budget; hard 5-minute cap | `agents/pipeline.py` · `estimate.py` · `voice/producer.py` |
| 11 | **Graceful degradation** | Every LLM step has a deterministic fallback; a circuit breaker switches to them after repeated failures | `Agent.ask` · `_Metered` |
| 12 | **Human in the loop** | If guardrails had to rewrite on-air copy, the graph `interrupt`s for approval (`--review`) | `agents/pipeline.py` · `review_gate` |
| 13 | **Memory with scope** | RAG archive limited to a 7-day window; segment memory for explainers and quizzes | `newsroom_mcp/rag/store.py` · MCP tools |
| 14 | **Retrieval over recall** | Explainers come from a curated knowledge base, not the model's memory | `rag/explainers.md` |
| 15 | **Observability** | Every node, LLM call and tool call is a span; per-agent calls, latency and fallbacks are reported | `agents/observability.py` · `trace.jsonl` · `run_report.json` |
| 16 | **Auditability** | Every guardrail decision is logged with layer, rule, severity and agent | `guardrails.json` |
| 17 | **Transparency** | AI-generated hosts and AI production are disclosed in every description; disclaimer added by code | `voice/producer.py` |
| 18 | **No harmful advice** | Buy/sell language and price targets are rejected; no predictions by design | `agents/agents/editor.py` · `ADVICE_RE` |
| 19 | **Reproducibility** | Deterministic renders (precomputed lip-sync, seeded wardrobe), pinned dependencies | `services/studio/` · `uv.lock` |
| 20 | **Testability** | An offline path (sample data, mock LLM, silent TTS) runs the full graph in tests | `tests/` |

## Agent roster

| Agent | Tier | Tools (allowlist) | Fallback |
|---|---|---|---|
| Finance / AI / Bio desks | smart | `get_desk_news` | top stories by score with de-duplication |
| Assignment Editor | rules | `search_news_archive`, `get_article_details` | deterministic, no LLM |
| Deep Dive | smart | `search_explainers`, `search_news_archive`, `get_article_details`, `search_style_guide` | source-only template |
| Market Analyst | smart | `search_style_guide` | fact-sheet template |
| Scriptwriter | smart | `search_style_guide` | source-only copy |
| Hook Writer | **fast** | `search_style_guide` | headline + biggest mover |
| Explainer | smart | `search_explainers`, `recent_segments`, `search_style_guide` | sentences from the vetted entry |
| Quiz Master | **fast** | `recent_segments` | data-derived market quiz |
| Feature Writer (weekly) | smart | `search_explainers`, `recent_segments`, `get_site_news` | article built from the vetted entry and related headlines |
| Editor | rules | — | — |
| Packager | rules | — | — |
| Orchestrator | — | `get_market_snapshot`, `record_coverage`, `record_segment` | — |

The fast tier handles short, tightly constrained outputs whose correctness is verified in code. The
smart tier handles editorial judgment and writing where quality matters. With a hosted provider,
the same split cuts cost without changing any agent.

## Orchestration graph

```mermaid
flowchart TD
    START((start)) --> market
    market --> finance_desk & ai_desk & bio_desk & analyst
    finance_desk & ai_desk & bio_desk --> assignment
    assignment & analyst --> writer
    assignment --> deep_dive
    writer --> hook & explainer & quiz
    hook & explainer & quiz & deep_dive --> editor
    editor -. issues, ≤2 rounds .-> revise --> editor
    editor -. clean or limit .-> finalize
    finalize --> package --> review_gate --> publish --> END((end))
```

Generate the live version with `uv run newsroom-agents graph`.

## Guardrail layers

```mermaid
flowchart LR
    W[Web text] -->|sanitize + policy| S[Desks]
    S -->|"&lt;source&gt; data only"| L[LLM agents]
    L -->|scoped tools + budget| M[MCP server]
    L --> E[Editor: numbers, grounding, advice, PII]
    E -->|rewrite or fallback| P[Package + voice]
    E -->|needs_review| H{Human approval}
    H --> Pub[Publish + memory]
```

## Run artefacts

Every episode directory contains:

- `package.json` and `script.md`: the agents' hand-off to the voice service, with `needs_review` and `approved` recorded after the gate
- `run_report.json`: models per tier, LLM calls versus budget, per-agent usage, trace summary,
  editor first-pass rate, revisions, fallbacks and guardrail counts
- `guardrails.json`: each guardrail event, plus `needs_review`
- `trace.jsonl`: one span per node, LLM call and tool call, with timing
