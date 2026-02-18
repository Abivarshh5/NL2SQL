# Text-to-SQL Implementation Plan

## Current Status
- **Database Connector**: ✅ Complete (SQLite, MySQL, Postgres support)
- **Schema Extractor**: ✅ Complete (Extracts tables, columns, FKs)
- **Knowledge Graph**: ✅ Complete (Pathfinding, Schema Pruning, Visualization)

## Remaining Work Split

### 👤 Person A: The "Engine" & LLM Integration
**Focus**: Building the machinery to talk to the AI and execute code safely.

1.  **LLM Client (`backend/agents/llm_client.py`)**
    *   Create a generic `LLMClient` class.
    *   Implement support for OpenAI (and/or Anthropic/local models).
    *   Handle API keys via environment variables `.env`.
    *   Implement basic retry logic for API failures.

2.  **SQL Execution Sandbox (`backend/engine/executor.py`)**
    *   Build a wrapper around `DatabaseConnector.execute_query`.
    *   **Safety**: Ensure only `SELECT` statements are allowed (regex check).
    *   **Limits**: Enforce a `LIMIT 100` if the user didn't specify one.
    *   **Error Handling**: If SQL fails, catch the error and return a clean message (this is needed for "Self-Correction" later).

3.  **Main Orchestrator (`backend/main.py`)**
    *   The entry point script.
    *   Coordinate the flow: `Question -> Table Selection -> Prompt -> LLM -> SQL -> Result`.
    *   For now, just call the functions Person B builds.

---

### 👤 Person B: The "Context" & Prompt Engineering
**Focus**: Ensuring the AI understands *what* to write.

1.  **Table Selector (`backend/agents/table_selector.py`)**
    *   The Schema is too big to send all of it. We need to pick relevant tables.
    *   **V1 (Basic)**: Keyword matching. If user says "customer", pick `Customer` table.
    *   **V2 (Advanced)**: Compute embeddings of table names/descriptions and find semantic matches to the question.

2.  **Prompt Builder (`backend/agents/prompt_builder.py`)**
    *   Design the *System Prompt*: "You are a specialized SQL data analyst..."
    *   Create a function `build_prompt(user_question, pruned_schema, join_hints)`.
    *   Format the **Pruned Schema** (from our Knowledge Graph) into a clear markdown/text format for the LLM.
    *   Include the **Join Hints** (e.g., "Use `JOIN albums ON artists.id = albums.artist_id`").

3.  **Result Formatter**
    *   How should the answer look? Just a table? A summary sentence?
    *   (Optional) If using Pandas, format the output dataframe.
