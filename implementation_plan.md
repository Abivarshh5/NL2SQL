# Text-to-SQL Implementation Plan

## Current Status

### ✅ Implemented
1.  **Database Connector** (`backend/db/`)
    *   Unified interface for SQLite/MySQL/Postgres.
    *   Connection testing.

2.  **Schema Extractor** (`backend/schema/extractor.py`)
    *   Extracts tables, columns, PKs.
    *   Works across DBs.

3.  **Knowledge Graph** (`backend/schema/knowledge_graph.py`)
    *   Pathfinding & Schema Retrieval logic.
    *   Cross-DB compatibility (MySQL lowercasing).
    *   Visualization & Helpers.

4.  **LLM Client** (`backend/agents/llm_client.py`)
    *   Generic `LLMEngine` architecture.
    *   Specific `OllamaClient` implementation.
    *   Configured for local `gemma3:latest`.
    *   Includes retry logic (`backoff`).

5.  **SQL Executor** (`backend/engine/executor.py`)
    *   Safe execution wrapper.
    *   Read-only checks (SELECT only).
    *   Automatic `LIMIT` enforcement.

6.  **Orchestrator** (`backend/main.py`)
    *   Interactive CLI loop for testing connection.
    *   Connects DB -> LLM -> SQL -> Result.
    *   Currently uses *basic inline prompts* (Placeholder).

---

### ⏸️ Paused / External Dependencies
**(Waiting for external code pull as per user request)**

1.  **Table Selector**
    *   (Original Plan: `backend/agents/table_selector.py`)
    *   Status: **Not Implemented**.
    *   Reason: User will provide relevant implementation.

2.  **Prompt Matcher / Builder**
    *   (Original Plan: `backend/agents/prompt_builder.py`)
    *   Status: **Not Implemented / Removed**.
    *   Reason: User indicated prompt matching work is being done externally.
    *   *Note*: `backend/main.py` currently uses a minimal inline formatter for connection testing only.

---

## Next Steps
1.  Pull external work (Table Selector / Prompt Matcher).
2.  Integrate external components into `backend/main.py`.
3.  Test full pipeline with complex queries.
