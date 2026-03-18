# backend/engine/query_context.py
"""
Shared query infrastructure. Single initialization, reused across all queries.
Both server.py and eval_benchmark.py use this instead of duplicating setup logic.
"""

import os
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from backend.db.config import DatabaseConfig
from backend.db.connector import DatabaseConnector
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph
from backend.schema.sampler import DataSampler
from backend.agents.table_selector import TableSelector
from backend.agents.llm_client import LLMFactory
from backend.engine.executor import SQLExecutor
from backend.value_indexer import ValueIndexer

logger = logging.getLogger(__name__)

class QueryContext:
    """Pre-computed, reusable query infrastructure for text-to-SQL."""

    def __init__(self, db_config: Optional[DatabaseConfig] = None):
        self.db_config = db_config
        self.connector: Optional[DatabaseConnector] = None
        self.engine = None

        # These get populated in initialize()
        self.extractor: Optional[SchemaExtractor] = None
        self.schema_data: Optional[dict] = None
        self.kg: Optional[SchemaKnowledgeGraph] = None
        self.table_selector: Optional[TableSelector] = None
        self.data_sampler: Optional[DataSampler] = None
        self.value_indexer: Optional[ValueIndexer] = None
        self.llm_client = None
        self.join_path_cache: dict = {}

        self.history = None
        self._initialized = False

    def initialize(self):
        """One-time heavy initialization. Call once at startup."""
        if self._initialized:
            return

        logger.info("Initializing QueryContext...")
        start = time.time()

        if not self.db_config:
            raise ValueError("DatabaseConfig is required for initialization")

        self.connector = DatabaseConnector(self.db_config)
        self.connector.connect()
        self.engine = self.connector.engine

        # 1. Schema extraction (once)
        self.extractor = SchemaExtractor(self.connector)
        self.schema_data = self.extractor.extract_full_schema()
        logger.info(f"Schema extracted: {len(self.schema_data.get('tables', {}))} tables")

        # 2. Knowledge Graph (once)
        self.kg = SchemaKnowledgeGraph()
        self.kg.build_from_schema(self.schema_data)
        logger.info("Knowledge graph built")

        # Persist KG outputs so they reflect the currently connected DB
        from pathlib import Path
        kg_output_dir = str(Path(__file__).resolve().parents[2] / "backend" / "output" / "kg")
        self.kg.save_outputs(kg_output_dir, name="current_schema")
        logger.info(f"KG outputs saved to {kg_output_dir}")

        # 3. Table selector with precomputed embeddings (once)
        self.table_selector = TableSelector(self.schema_data, mode="v2", kg=self.kg)
        logger.info("Table selector ready")

        # 4. LLM client (once)
        self.llm_client = LLMFactory.get_client(provider="llama_server")

        # 5. Offline Data Sampler (once)
        self.data_sampler = DataSampler(self.engine, self.schema_data)
        # Rebuild cache logic runs in the background. It will load from cache automatically.
        import threading
        t = threading.Thread(target=self.data_sampler.build_cache)
        t.start()
        
        # 6. Value Indexer (once)
        self.value_indexer = ValueIndexer()
        self.value_indexer.index_database(self.connector, self.schema_data)
        
        # 6. Query history logger
        from backend.session_history import SessionHistoryManager
        self.history = SessionHistoryManager()
        self.history.initialize()
        logger.info("Session history logger ready")

        self._initialized = True
        logger.info(f"QueryContext initialized in {time.time() - start:.1f}s")

    def _extract_constraints(self, table_name: str, table_meta: dict) -> dict:
        """Tier 1: Pull constraints from schema metadata (no DB queries)."""
        constraints = {}
        for col in table_meta.get("columns", []):
            col_name = col.get("name", "")
            col_constraints = {}

            if col.get("primary_key"):
                col_constraints["primary_key"] = True
            if col.get("nullable") is False:
                col_constraints["not_null"] = True
            if col.get("default") is not None:
                col_constraints["default"] = str(col["default"])
            if col.get("autoincrement"):
                col_constraints["autoincrement"] = True

            # Foreign key info
            for fk in table_meta.get("foreign_keys", []):
                if col_name in fk.get("constrained_columns", []):
                    col_constraints["foreign_key"] = {
                        "table": fk.get("referred_table", ""),
                        "column": fk.get("referred_columns", [""])[0],
                        "schema": fk.get("referred_schema", ""),
                    }

            if col_constraints:
                constraints[col_name] = col_constraints

        return constraints

    # ── Join path caching ──

    def get_join_paths(self, tables: set) -> list:
        """Cached Steiner-tree / shortest-path join retrieval."""
        key = frozenset(tables)
        if key not in self.join_path_cache:
            self.join_path_cache[key] = self.kg.find_multi_table_join_path(list(tables))
        return self.join_path_cache[key]

    # ── Prompt Assembly ──

    def _build_compact_schema(self, table_name: str, is_primary: bool, strategy: str = "baseline") -> str:
        """Compact schema format instead of full DDL."""
        table_meta = self.schema_data["tables"].get(table_name, {})
        columns = table_meta.get("columns", [])
        constraints = self._extract_constraints(table_name, table_meta)

        col_parts = []
        for col in columns:
            name = col.get("name", "")
            col_type = str(col.get("type", "")).upper()

            # Skip junk for non-primary tables
            if not is_primary:
                junk = ["rowguid", "modifieddate", "modified_date", "guid"]
                if any(j in name.lower() for j in junk):
                    continue

            parts = [name]

            # Type
            parts.append(f"({col_type})")

            # Constraints
            col_cons = constraints.get(name, {})
            flags = []
            if col_cons.get("primary_key"):
                flags.append("PK")
            if col_cons.get("not_null") and not col_cons.get("primary_key"):
                flags.append("NOT NULL")
            if col_cons.get("foreign_key"):
                fk = col_cons["foreign_key"]
                fk_ref = f"{fk['schema']}.{fk['table']}" if fk.get("schema") else fk["table"]
                flags.append(f"FK→{fk_ref}.{fk['column']}")
            
            # Format graphrag dependencies specifically if needed
            if strategy == "graphrag" and flags:
                # GraphRAG topological link representation
                pass  # We could format edges differently here, but standard FK links are often fine for LLMs

            if flags:
                parts.append(",".join(flags))

            col_parts.append(" ".join(parts))

        if strategy == "graphrag":
            # GraphRAG: Enhanced graph representation
            col_str = " | ".join(col_parts)
            schema_line = f"[Node:{table_name}] {col_str}"
            # Add brief role if available
            if is_primary:
                schema_line += " [PRIMARY]"
        else:
            schema_line = f"{table_name}: " + " | ".join(col_parts)
        return schema_line

    def _build_prompt(self, question: str, primary_tables: list,
                      bridge_tables: list, join_clauses: list, strategy: str = "baseline") -> str:
        """Assemble the full structured single-pass prompt."""
        
        # Build schema_text
        schema_sections = []
        for t in primary_tables:
            schema_sections.append(self._build_compact_schema(t, is_primary=True, strategy=strategy))
        for t in bridge_tables:
            schema_sections.append(self._build_compact_schema(t, is_primary=False, strategy=strategy))
        
        if strategy == "graphrag":
            schema_sections.insert(0, "Sub-Graph Topology:")
            
        schema_text = "\n".join(schema_sections).strip()

        # Build join_hints_text
        join_hints_text = ""
        if strategy == "graphrag":
            if join_clauses:
                # GraphRAG: Enhanced edge representation with directionality
                edges = []
                for jc in join_clauses:
                    # Format: "JOIN target ON source.col = target.col"
                    # Extract direction for visualization
                    edges.append(f"  └─ {jc}")
                join_hints_text = "\n".join(edges)
                join_hints_text = "Edges (join paths):\n" + join_hints_text
            else:
                join_hints_text = "[Single node - no edges needed]"
        else:
            if join_clauses:
                join_hints_text = "\n".join([f"  {jc}" for jc in join_clauses])
            else:
                join_hints_text = "None needed."

        # Build samples_text
        sample_sections = []
        samples = self.data_sampler.get_samples_for_tables(primary_tables)
        if samples:
            for t_name, t_data in samples.items():
                sample_sections.append(f"Table: {t_name}")
                # Tier 2: Categoricals
                for col_name, col_info in t_data.items():
                    if col_name == "samples":
                        continue
                    vals_str = ", ".join(str(v) for v in col_info.get("values", [])[:10])
                    sample_sections.append(f"  {col_name} ({col_info.get('type', '')}) [vals: {vals_str}]")
                # Tier 3: Rows
                row_samples = t_data.get("samples", [])
                if row_samples:
                    sample_sections.append("  Sample rows:")
                    import json
                    for row in row_samples:
                        sample_sections.append(f"    {json.dumps(row, default=str)}")
        samples_text = "\n".join(sample_sections).strip() if sample_sections else "None available."

        # Add ValueRAG Hint if strategy is applied
        value_hints_text = ""
        if strategy == "valuerag" and self.value_indexer:
            value_hints = self.value_indexer.get_hint(question)
            if value_hints:
                value_hints_text = f"\n\n=== Value RAG Hints ===\n{value_hints}"

        # Final User Prompt Assembly
        prompt = f"""You are an expert SQL generator. Think step-by-step before writing SQL.

CRITICAL RULES — YOU MUST FOLLOW THESE:

1. Negation handling:
   - For "do not have", "without", "not", use NOT EXISTS or LEFT JOIN + IS NULL.
   - Never ignore the word "not" or "do not".

2. Counting:
   - Always use COUNT() with proper GROUP BY.
   - Make sure the join path is correct — never invent columns.

3. Output rules:
   - Generate ONLY the SQL query — nothing else.
   - Keep the query short and minimal (maximum 12 lines).
   - Use exact column names from the schema only.

Use ONLY the provided schema and join hints.
If a column does not exist, do NOT invent it.

Schema (relevant tables only):
{schema_text}

Join hints (use ONLY if necessary):
{join_hints_text}

Data samples (use for correct literal values):
{samples_text}{value_hints_text}

Current question:
{question}
"""
        return prompt.strip()

    # ── Main Query Pipeline ──

    def answer_query(self, question: str, strategy: str = "baseline") -> dict:
        """Full pipeline: select → join → prompt → generate → validate → execute."""
        if not self._initialized:
            self.initialize()

        timings = {}

        # Stage 1: Table selection
        t0 = time.time()
        selected_tables = self.table_selector.select_tables(question)
        timings["table_selection"] = time.time() - t0
        logger.info(f"Table selection took {timings['table_selection']:.2f} seconds")
        logger.info(f"Selected tables: {selected_tables}")

        if not selected_tables:
            return {
                "error": "No relevant tables found for the question.",
                "sql": None,
                "results": None,
                "timings": timings,
                "relevant_tables": [],
            }

        # Stage 2: KG join retrieval — only needed if 2+ tables selected
        t0 = time.time()
        if len(selected_tables) > 1:
            join_clauses = self.get_join_paths(set(selected_tables))
        else:
            join_clauses = []
        timings["join_retrieval"] = time.time() - t0
        logger.info(f"KG join retrieval took {timings['join_retrieval']:.2f} seconds")

        # Separate primary vs bridge tables
        primary_tables = list(selected_tables)
        all_join_tables = set()

        if isinstance(join_clauses, list):
            # Extract table names from join clauses (they might be standard dicts with from_table/to_table)
            for jc in join_clauses:
                if isinstance(jc, dict):
                    all_join_tables.add(jc.get('from_table'))
                    all_join_tables.add(jc.get('to_table'))

        # Standardize join formatting
        formatted_joins = []
        for jc in join_clauses:
            if isinstance(jc, dict):
                formatted_joins.append(f"JOIN {jc.get('to_table')} ON {jc.get('join_condition')}")
            else:
                formatted_joins.append(str(jc))

        bridge_tables = [t for t in all_join_tables if t and t not in primary_tables]
        logger.info(f"Primary: {primary_tables}, Bridge: {bridge_tables}")

        # Stage 3: Prompt assembly
        t0 = time.time()
        prompt = self._build_prompt(question, primary_tables, bridge_tables, formatted_joins, strategy=strategy)
        timings["prompt_assembly"] = time.time() - t0
        logger.info(f"Prompt assembly took {timings['prompt_assembly']:.2f} seconds | prompt length: {len(prompt)} chars")

        # Stage 4: SQL generation
        t0 = time.time()
        raw_sql = self.llm_client.generate(prompt)
        timings["llm_generation"] = time.time() - t0
        logger.info(f"LLM inference took {timings['llm_generation']:.2f} seconds")
        logger.info(f"Generated SQL: {raw_sql}")

        # Stage 5: Validation + execution
        t0 = time.time()

        # Clean the SQL
        cleaned_sql = self._clean_sql(raw_sql)

        # Validate with sqlglot if available
        validation_errors = self._validate_sql(cleaned_sql, primary_tables + bridge_tables)
        if validation_errors:
            logger.warning(f"Validation errors: {validation_errors}")
            # Attempt auto-fix for common issues
            cleaned_sql = self._auto_fix_sql(cleaned_sql, validation_errors)

        # Execute
        try:
            executor = SQLExecutor(self.connector)
            exec_result = executor.execute(cleaned_sql)
            timings["execution"] = time.time() - t0
            
            if exec_result["success"]:
                row_count = len(exec_result.get("data") or [])
                if self.history:
                    self.history.save_interaction(
                        session_id="server",
                        user_query=question,
                        generated_sql=cleaned_sql,
                        result_summary=f"{row_count} rows returned"
                    )
                return {
                    "sql": cleaned_sql,
                    "results": exec_result["data"],
                    "timings": timings,
                    "error": None,
                    "relevant_tables": primary_tables + bridge_tables,
                }
            else:
                if self.history:
                    self.history.save_interaction(
                        session_id="server",
                        user_query=question,
                        generated_sql=cleaned_sql,
                        result_summary=f"ERROR: {exec_result['error']}"
                    )
                return {
                    "sql": cleaned_sql,
                    "results": None,
                    "timings": timings,
                    "error": exec_result["error"],
                    "relevant_tables": primary_tables + bridge_tables,
                }
        except Exception as e:
            timings["execution"] = time.time() - t0
            return {
                "sql": cleaned_sql,
                "results": None,
                "timings": timings,
                "error": str(e),
                "relevant_tables": primary_tables + bridge_tables,
            }

    def _clean_sql(self, raw_sql: str) -> str:
        """Extract and clean SQL from LLM output."""
        if not raw_sql:
            return ""

        sql = raw_sql.strip()

        # Remove markdown code fences
        if sql.startswith("```"):
            lines = sql.split("\n")
            # Drop first line (```sql) and last line (```)
            lines = [l for l in lines if not l.strip().startswith("```")]
            sql = "\n".join(lines).strip()

        # Remove leading "sql" or "SQL" tag
        if sql.lower().startswith("sql"):
            sql = sql[3:].strip()

        # Ensure it starts with SELECT
        upper = sql.upper().strip()
        if not upper.startswith("SELECT") and not upper.startswith("WITH") and not upper.startswith("PRAGMA"):
            # Try to find SELECT in the output
            idx = upper.find("SELECT")
            if idx >= 0:
                sql = sql[idx:]

        # Remove trailing semicolons
        sql = sql.rstrip(";").strip()

        # Safety: must be SELECT only
        dangerous = ["INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE"]
        first_word = sql.strip().split()[0].upper() if sql.strip() else ""
        if first_word in dangerous:
            return ""

        # Add LIMIT if not present
        if "LIMIT" not in sql.upper() and "COUNT(" not in sql.upper():
            sql += "\nLIMIT 100"

        return sql

    def _validate_sql(self, sql: str, valid_tables: list) -> list:
        """Validate SQL against known schema using sqlglot."""
        errors = []
        try:
            import sqlglot
        except ImportError:
            return []  # Skip validation if sqlglot not installed

        try:
            parsed = sqlglot.parse_one(sql)
        except Exception as e:
            return [f"Parse error: {e}"]

        # Check referenced tables exist in our schema
        known_tables = set()
        for t in self.schema_data.get("tables", {}).keys():
            known_tables.add(t.lower())
            # Also add unqualified name
            if "." in t:
                known_tables.add(t.split(".")[-1].lower())

        for table_node in parsed.find_all(sqlglot.exp.Table):
            table_ref = table_node.name.lower()
            schema_ref = table_node.db.lower() if table_node.db else None
            fqn = f"{schema_ref}.{table_ref}" if schema_ref else table_ref

            if fqn not in known_tables and table_ref not in known_tables:
                errors.append(f"Unknown table: {fqn or table_ref}")

        # Check referenced columns exist
        known_columns = {}
        for tname, tmeta in self.schema_data.get("tables", {}).items():
            short_name = tname.split(".")[-1].lower()
            cols = {c["name"].lower() for c in tmeta.get("columns", [])}
            known_columns[tname.lower()] = cols
            known_columns[short_name] = cols

        for col_node in parsed.find_all(sqlglot.exp.Column):
            col_name = col_node.name.lower()
            table_ref = col_node.table.lower() if col_node.table else None

            # If table_ref is an alias, we can't easily resolve it without
            # full alias tracking, so only flag if we can be sure it's wrong
            if table_ref and table_ref in known_columns:
                if col_name not in known_columns[table_ref]:
                    errors.append(f"Unknown column: {table_ref}.{col_name}")

        return errors

    def _auto_fix_sql(self, sql: str, errors: list) -> str:
        """Attempt automatic fixes for common SQL errors."""
        fixed = sql

        for error in errors:
            if error.startswith("Unknown column:"):
                # Try fuzzy matching
                parts = error.replace("Unknown column: ", "").split(".")
                if len(parts) == 2:
                    table_ref, bad_col = parts
                    # Find the table in schema
                    for tname, tmeta in self.schema_data.get("tables", {}).items():
                        if tname.lower().endswith(table_ref):
                            col_names = [c["name"] for c in tmeta.get("columns", [])]
                            # Try case-insensitive match
                            for real_col in col_names:
                                if real_col.lower() == bad_col:
                                    fixed = fixed.replace(bad_col, real_col)
                                    break
                            # Try prefix match (e.g., "Name" -> "FirstName")
                            for real_col in col_names:
                                if bad_col in real_col.lower():
                                    fixed = fixed.replace(
                                        f"{table_ref}.{bad_col}",
                                        f"{table_ref}.{real_col}"
                                    )
                                    break

        return fixed
    
