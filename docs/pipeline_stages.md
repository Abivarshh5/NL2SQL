# Text-to-SQL — Detailed Pipeline Stages

This document explains **every stage** of the Text-to-SQL pipeline in detail — what input it receives, what technology processes it, how the data transforms, and what output it produces.

---

## Stage 0 — One-Time Initialization (Happens at Startup & DB Connection)

### Stage 0A — Database Connection

- **When it runs:** When the user clicks "Test & Connect" in the UI, or when the CLI (`main.py`) starts.
- **Technology:** SQLAlchemy (`create_engine`, `text`)
- **Input:** User-provided database credentials:
  - `db_type` — one of `sqlite`, `postgresql`, or `mysql`
  - `database` — file path (for SQLite) or database name (for PostgreSQL/MySQL)
  - `host` — server address (default: `localhost`)
  - `port` — port number (PostgreSQL: `5432`, MySQL: `3306`)
  - `username` and `password` — authentication credentials
- **What happens:**
  1. `DatabaseConfig.get_connection_string()` builds a SQLAlchemy connection URL from the credentials. For SQLite it looks like `sqlite:///path/to/file.sqlite`, for PostgreSQL it looks like `postgresql://user:pass@host:port/dbname`. Special characters in credentials are URL-encoded using `urllib.parse.quote_plus`.
  2. `DatabaseConnector.connect()` calls `create_engine()` to create a SQLAlchemy engine object.
  3. It immediately verifies the connection by executing `SELECT 1` inside a `with engine.connect()` block. If this fails, the connection is rejected.
  4. On success, the engine object is stored in memory for all subsequent operations.
- **Output:** A live `SQLAlchemy Engine` object that can be used for schema inspection and query execution.
- **File:** `backend/db/config.py` (config), `backend/db/connector.py` (connector)

---

### Stage 0B — Schema Extraction

- **When it runs:** Immediately after a successful database connection, inside the `background_init()` function.
- **Technology:** SQLAlchemy Inspector API
- **Input:** The live SQLAlchemy Engine from Stage 0A.
- **What happens:**
  1. `SchemaExtractor` creates an `Inspector` object from the engine using `inspect(engine)`.
  2. It calls `inspector.get_schema_names()` to discover all schemas in the database. System schemas like `information_schema`, `pg_catalog`, `performance_schema`, `mysql`, and `sys` are filtered out. For MySQL, only the schema matching the connected database is kept. For PostgreSQL, all user schemas (including `public`) are kept. For SQLite, the schema is always `main`.
  3. For each schema, it calls `inspector.get_table_names(schema)` to get all table names.
  4. For each table, it extracts:
     - **Columns** via `inspector.get_columns(table, schema)` — returns each column's name, data type, and nullability.
     - **Primary keys** via `inspector.get_pk_constraint(table, schema)` — returns the list of columns that form the primary key.
     - **Foreign keys** via `inspector.get_foreign_keys(table, schema)` — returns each FK's source columns, target table, and target columns.
  5. Tables are stored with fully qualified names like `main.Track` (schema.table) to avoid name collisions across schemas.
  6. All foreign keys are collected into a flat list with full source/target table names.
  7. **Data Sampling Module:** The extractor provides `get_table_samples` and `get_table_samples_v2` to optionally fetch a limited number of rows/columns from tables. This is used later to provide semantic context to the LLM without blowing up the prompt size.
- **Output:** A Python dictionary with two keys:
  - `tables` — a dict mapping each table name to its columns, primary keys, and schema.
  - `foreign_keys` — a list of all FK relationships with source/target table and column mappings.
  - Example: For Chinook SQLite, this produces 11 tables and 11 foreign key relationships.
- **File:** `backend/schema/extractor.py`

---

### Stage 0C — Knowledge Graph Construction

- **When it runs:** Right after schema extraction completes, still inside `background_init()`.
- **Technology:** NetworkX (`nx.Graph`, `nx.DiGraph`)
- **Input:** The full schema dictionary from Stage 0B.
- **What happens:**
  1. `SchemaKnowledgeGraph` creates an empty **undirected** NetworkX graph (`nx.Graph()`). Undirected because SQL joins work in both directions.
  2. **Node creation:** For every table in the schema, it adds one node to the graph. Each node stores:
     - `node_type` = "table"
     - `columns` = list of column names
     - `primary_keys` = list of PK column names
     - `column_details` = full column metadata (name, type, nullable, primary_key flag)
  3. **Edge creation:** For every foreign key relationship, it adds one edge between the source and target tables. Each edge stores:
     - `relationship_type` = "foreign_key"
     - `source_columns` = the FK columns on the source side
     - `target_columns` = the referenced columns on the target side
     - `join_condition` = a pre-built SQL string like `"main.Album.ArtistId = main.Artist.ArtistId"`
  4. If two tables have **multiple** FK relationships (e.g., an `Employee` table with both `ReportsTo` and `ManagerId` pointing to itself), the extra FKs are stored in an `extra_fk_conditions` list on the existing edge.
  5. **Cycle detection:** A temporary directed graph is built from the FK relationships, and `nx.find_cycle()` is called to detect circular references in the schema. If found, a warning is printed (but processing continues).
  6. The graph is saved to disk as:
     - A **JSON file** containing nodes and links (for potential frontend visualization).
     - A **PNG image** visualized using Matplotlib with light-blue circular nodes and grey edges labeled with join conditions.
- **Output:** A `SchemaKnowledgeGraph` object containing a populated NetworkX graph. For example, Chinook produces a graph with 11 nodes (tables) and 11 edges (FK relationships).
- **File:** `backend/schema/knowledge_graph.py`

---

### Stage 0D — Embedding Pre-computation

- **When it runs:** During `TableSelector` initialization (last step of `background_init()`).
- **Technology:** Sentence-Transformers (`all-MiniLM-L6-v2` model), NumPy
- **Input:** All table names and their column names from the schema dictionary.
- **What happens:**
  1. The `SentenceTransformer("all-MiniLM-L6-v2")` model is loaded. This is a ~80MB pre-trained model that converts text into 384-dimensional dense vectors.
  2. For every table, a textual description is constructed. The table name is **repeated multiple times** for emphasis (name boosting):
     ```
     "Table name: main.Track. main.Track. main.Track. main.Track.
      This table is called main.Track.
      Columns: TrackId, Name, AlbumId, MediaTypeId, GenreId, Composer, Milliseconds, Bytes, UnitPrice."
     ```
  3. All table descriptions are encoded in one batch using `model.encode(corpus)`. This produces a matrix of shape `(N_tables × 384)` where each row is the embedding vector for one table.
  4. The embeddings and corresponding table names are stored in memory for use during query-time similarity search.
- **Output:** Two objects stored in the `TableSelector`:
  - `table_names_list` — ordered list of table names (e.g., `["main.Track", "main.Artist", ...]`)
  - `table_embeddings` — NumPy array of shape `(11, 384)` for Chinook
- **File:** `backend/agents/table_selector.py` (method `_init_v2()`)

---

## Stages 1–5 — Per-Query Pipeline (Runs Every Time the User Asks a Question)

---

### Stage 1 — Table Selection (Dual-Mode Search)

- **When it runs:** Every time a question is submitted via the chat or CLI.
- **Technology:** Python `re` module (V1), Sentence-Transformers + NumPy (V2)
- **Input:** The user's natural language question as a plain string. Example: `"Show all tracks with artist names"`
- **What happens:**
  1. **V1 — Keyword Matching** (`_select_v1()`):
     - The question is lowercased and tokenized into individual words using `re.findall(r'\w+', q_lower)`.
     - **Pluralization Handling:** An 's' is stripped from the end of tokens to seamlessly match singular table/column names (e.g., "employees" matches "employee").
     - Every table in the schema is scored using a heavily weighted system to reduce noise:
       - **Table match:** If the table name (after the schema dot) matches a token → **+25 points**.
       - **ID/PK match:** If a column token matches an identity or Primary Key column (e.g., "id") → **+10 points**.
       - **Standard column match:** → **+5 points**.
       - Substring matches add minor points (+10 for table substring, +5 for column substring).
     - Tables scoring less than 5 points are discarded. The remaining tables are sorted by score descending and the top `top_k` (default 5) are returned.
  2. **V2 — Semantic Search** (`_select_v2()`):
     - The question is encoded into a 384-dimensional vector using the same SentenceTransformer model from Stage 0D.
     - **Cosine similarity** is computed between the question vector and every pre-computed table embedding vector using `np.dot(table_embeddings, q_embedding.T)`.
     - Tables with similarity above **0.3 threshold** are kept. The remaining are sorted by similarity descending and the top `top_k` are returned.
  3. **Union:** The results from V1 and V2 are combined using a set union (`V1 ∪ V2`). This ensures:
     - V1 catches exact keyword matches that V2 might rank lower due to semantic distance.
     - V2 catches synonym and semantic matches that V1 would miss entirely (e.g., "purchasers" matching `Customer` table).
- **Output:** A list of relevant table names. Example: `["main.Track", "main.Artist", "main.Album"]`
- **File:** `backend/agents/table_selector.py` (methods `select_tables()`, `_select_v1()`, `_select_v2()`)

---

### Stage 2 — Knowledge Graph Join Path Computation

- **When it runs:** Immediately after table selection, when `get_retrieved_schema()` is called.
- **Technology:** NetworkX (`steiner_tree`, `shortest_path` BFS)
- **Input:** The list of selected table names from Stage 1. Example: `["main.Track", "main.Artist", "main.Album"]`
- **What happens:**
  1. **Table name resolution:** Each table name is resolved case-insensitively against the graph nodes. This handles edge cases like MySQL returning lowercased table names vs the graph storing capitalized names. If a name like `"artist"` is given, it resolves to `"main.Artist"`.
  2. **Steiner tree computation:** `nx.approximation.steiner_tree(graph, valid_tables)` is called. This finds the **minimum subgraph** of the Knowledge Graph that connects all the selected tables. It may include **intermediate tables** not in the original selection (e.g., if the user asks about "tracks and invoices", the Steiner tree would include `Album` and `InvoiceLine` as bridge tables).
  3. **Fallback pairwise paths:** If the Steiner tree computation fails (e.g., disconnected graph), it falls back to computing `shortest_path` between every consecutive pair of tables using BFS.
  4. **Edge extraction:** For every edge in the computed tree, the join metadata is extracted:
     - `from_table` — the source table
     - `to_table` — the destination table
     - `join_condition` — the pre-built SQL join string from Stage 0C (e.g., `"main.Album.ArtistId = main.Artist.ArtistId"`)
  5. **Retrieved schema assembly:** The full column metadata for every table in the tree (selected + intermediate) is pulled from the original schema. The result includes:
     - `tables` — only the relevant tables with their full column details.
     - `joins` — ordered list of join operations needed.
     - `join_sql_hints` — pre-formatted SQL JOIN clauses ready for prompt injection.
  6. The retrieved schema is saved to `backend/output/kg/retrieved_schema.json` for debugging/inspection.
- **Output:** A retrieved schema dictionary containing:
  - `tables`: Only 3 tables (out of 11) with full column metadata.
  - `joins`: `[{from: "Artist", to: "Album", condition: "..."}, {from: "Album", to: "Track", condition: "..."}]`
  - `join_sql_hints`: `["JOIN main.Album ON ...", "JOIN main.Track ON ..."]`
- **Why this matters:** This is the **core innovation** of the system. Instead of the LLM guessing how tables connect (which leads to wrong JOINs), the Knowledge Graph provides **mathematically correct** join paths computed by graph algorithms. The LLM never has to figure out the FK relationships — they are handed to it as facts.
- **File:** `backend/schema/knowledge_graph.py` (methods `retrieve_schema()`, `find_multi_table_join_path()`)

---

### Stage 3 — Prompt Assembly

- **When it runs:** After schema retrieval, inside the `/query` endpoint handler.
- **Technology:** Python string formatting
- **Input:** The retrieved schema from Stage 2 + the original user question.
- **What happens:**
  1. **Table Definitions & Smart Sampling** are built from the retrieved schema. For each table, the format includes its columns:
     ```
     Table: main.Artist
       Columns: ArtistId (INTEGER), Name (NVARCHAR(120))
     ```
     - **Smart Sampling:** Only tables *explicitly requested* (Primary Tables) get data samples. Intermediate "Bridge" tables found by the Steiner Tree are skipped to save prompt space. Up to 3 rows of data are fetched, filtering out junk metadata columns (e.g., `rowguid`, `ModifiedDate`), and appended to the table definition.
  2. **Join hints** are appended if available from the KG retrieval:
     ```
     Join Path (Use these relationships!):
     JOIN main.Album ON Album.ArtistId = Artist.ArtistId
     JOIN main.Track ON Track.AlbumId = Album.AlbumId
     ```
  3. **System prompt** is dynamically generated based on the database dialect (e.g., PostgreSQL, MySQL, SQLite) and includes strict negative constraints:
     - Output ONLY raw SQL.
     - Only use provided tables/columns.
     - **USE THE PROVIDED JOIN PATHS. Do not invent junction tables.**
  4. **User prompt** is assembled by combining the schema definitions, join instructions, the user's question, and a trailing `"SQL Query:"` marker.
  5. The key design choice here is that the prompt contains **only the relevant tables**, **exact join conditions**, and **targeted data samples**. This prevents the LLM from:
     - Hallucinating non-existent table/column names.
     - Guessing incorrect JOIN conditions or junction tables.
     - Failing due to values being hidden (e.g., knowing that Status = 'Shipped' instead of '1').
- **Output:** Two strings — a system prompt and a user prompt, ready to send to the LLM.
- **File:** `backend/server.py` (inside the `/query` endpoint)

---

### Stage 4 — LLM SQL Generation

- **When it runs:** After prompt assembly, inside the `/query` endpoint handler.
- **Technology:** Ollama (local LLM server running on `localhost:11434`), Gemma 3 model, `ollama` Python library, `backoff` library for retry logic.
- **Input:** The system prompt and user prompt from Stage 3.
- **What happens:**
  1. `OllamaClient.generate()` is called with the user prompt and system prompt.
  2. The method constructs a `messages` list in the OpenAI-style chat format:
     - `[{role: "system", content: system_prompt}, {role: "user", content: user_prompt}]`
  3. `ollama.chat(model="gemma3:latest", messages=messages)` sends the request to the locally running Ollama server.
  4. Ollama loads the Gemma 3 model (if not already loaded) and runs inference to generate a SQL query.
  5. The raw response text is extracted from `response['message']['content']`.
  6. If the Ollama call fails (server down, model not loaded, timeout), the `@backoff.on_exception` decorator retries up to **3 times** with exponential backoff before raising the error.
  7. Everything happens **locally** — no data is sent to any external API or cloud service.
- **Output:** A raw string containing the LLM's generated SQL, which may include markdown formatting like `` ```sql `` and `` ``` `` markers.
- **File:** `backend/agents/llm_client.py`

---

### Stage 5 — Cleanup, Execution, & Response

- **When it runs:** Immediately after the LLM returns its output.
- **Technology:** `SQLExecutor` (Regex cleaning, SQLAlchemy execution), FastAPI JSON response
- **Input:** The raw LLM output string from Stage 4. Example:
  ```
  ```sql
  SELECT t.Name AS TrackName, a.Name AS ArtistName
  FROM main.Track t
  JOIN main.Album al ON t.AlbumId = al.AlbumId
  JOIN main.Artist a ON al.ArtistId = a.ArtistId;
  ```
  ```
- **What happens:**
  1. **Aggressive Cleaning:** Markdown code block markers and common LLM prefixes (like `ite SELECT` or `SQL Query:`) are stripped using regex.
  2. **Safety Check:** The `SQLExecutor.is_safe_query()` method ensures the query strictly starts with `SELECT`, `WITH`, or `PRAGMA`. Any queries containing destructive keywords (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`) are immediately rejected.
  3. **Limit Enforcement:** A `LIMIT 100` clause is automatically appended to the query if one does not exist to prevent database overload.
  4. **Execution:** The cleaned string is passed to SQLAlchemy's engine to execute against the real database.
  5. The cleaned SQL, the query results (data + columns), and the list of relevant table names are packaged into a JSON response.
- **Output:** A JSON response sent to the frontend:
  ```json
  {
    "success": true,
    "sql": "SELECT ...",
    "relevant_tables": ["main.Track", "main.Artist", "main.Album"],
    "message": "SQL generated successfully"
  }
  ```
- **File:** `backend/engine/executor.py`, `backend/server.py` (inside the `/query` endpoint)

---

### Frontend Display

- **When it runs:** When the Axios response arrives in the React frontend.
- **Technology:** React, Framer Motion (animations), Lucide Icons
- **Input:** The JSON response from Stage 5.
- **What happens:**
  1. The response is parsed by Axios.
  2. A new message object is added to the `messages` state array with type `"bot"`.
  3. The message component renders:
     - A text description: `"I've analyzed the Knowledge Graph and generated the following SQL logic:"`
     - **Table badges** — each relevant table name is displayed as a styled pill/badge with a search icon.
     - **SQL code block** — the generated SQL is displayed in a dark code block with a monospace font, labeled "Generated SQL Logic".
  4. If the query failed, an error message is shown instead.
  5. The loading spinner (`"KG reasoning in progress..."`) is dismissed.
- **Output:** The user sees the generated SQL in the chat and can copy it or ask a follow-up question.
- **File:** `frontend/src/App.tsx`

---

## Summary Table

| Stage | Name | Technology | Input | Output |
|-------|------|------------|-------|--------|
| **0A** | Database Connection | SQLAlchemy | Credentials | Live Engine |
| **0B** | Schema Extraction | SQLAlchemy Inspector | Live Engine | `{tables, foreign_keys}` dict |
| **0C** | Knowledge Graph Build | NetworkX | Schema dict | Graph with table nodes + FK edges |
| **0D** | Embedding Precompute | SentenceTransformer (all-MiniLM-L6-v2) | Table descriptions | Matrix of 384-dim vectors |
| **1** | Table Selection | Regex (V1) + SentenceTransformer + NumPy (V2) | User question | List of relevant table names |
| **2** | Join Path Computation | NetworkX Steiner Tree | Selected table names | Retrieved schema + join SQL hints |
| **3** | Prompt Assembly | Python string formatting | Retrieved schema + question | System prompt + User prompt |
| **4** | SQL Generation | Ollama + Gemma 3 (local) | LLM prompt | Raw SQL string |
| **5** | Cleanup & Response | Python + FastAPI | Raw SQL | Clean JSON response |
| **UI** | Frontend Display | React + Framer Motion | JSON response | Chat message with table badges + SQL |
