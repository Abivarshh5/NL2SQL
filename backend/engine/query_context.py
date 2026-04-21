# backend/engine/query_context.py
"""
Shared query infrastructure. Single initialization, reused across all queries.
Both server.py and eval_benchmark.py use this instead of duplicating setup logic.
"""

import os
import re
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional, List

from backend.db.config import DatabaseConfig
from backend.db.connector import DatabaseConnector
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph
from backend.schema.sampler import DataSampler
from backend.schema.formatter import SchemaFormatter
from backend.agents.table_selector import TableSelector
from backend.agents.llm_client import LLMFactory
from backend.engine.executor import SQLExecutor
from backend.value_indexer import ValueIndexer
from backend.engine.column_pruner import ColumnPruner
from backend.engine.filter_extractor import FilterExtractor, format_filter_hints
from backend.engine.join_minimizer import JoinMinimizer, JoinOptimizationHint
from backend.engine.prompt_builder import PromptBuilder, PromptBuilderV2

logger = logging.getLogger(__name__)

class QueryContext:
    """Pre-computed, reusable query infrastructure for text-to-SQL."""

    def __init__(self, db_config: Optional[DatabaseConfig] = None, 
                 use_history: bool = False, 
                 history_limit: int = 0, 
                 auto_limit: bool = True):
        self.db_config = db_config
        self.connector: Optional[DatabaseConnector] = None
        self.engine = None
        self.use_history = False  # Keep history off to reduce prompt size
        self.history_limit = 0    # Keep history off
        self.auto_limit = auto_limit

        # These get populated in initialize()
        self.extractor: Optional[SchemaExtractor] = None
        self.schema_data: Optional[dict] = None
        self.kg: Optional[SchemaKnowledgeGraph] = None
        self.table_selector: Optional[TableSelector] = None
        self.data_sampler: Optional[DataSampler] = None
        self.value_indexer: Optional[ValueIndexer] = None
        self.column_pruner: Optional[ColumnPruner] = None
        self.filter_extractor: Optional[FilterExtractor] = None
        self.join_minimizer: Optional[JoinMinimizer] = None
        self.llm_client = None
        self.prompt_builder: Optional[PromptBuilder] = None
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

        # 3. Establish unique database ID for caching
        # Include dialect to prevent collisions between different engines with same DB name
        dialect = self.connector.engine.dialect.name
        raw_db_name = self.db_config.database or "default_db"
        base_name = os.path.basename(str(raw_db_name)).split('.')[0] or "default"
        db_id = f"{dialect}_{base_name}"
        logger.info(f"Using database ID for caching: {db_id}")

        # 4. Table selector with precomputed embeddings (once)
        self.table_selector = TableSelector(self.schema_data, mode="v2", kg=self.kg, db_name=db_id)
        logger.info("Table selector ready")

        # 5. LLM client (once)
        # Allow callers (e.g., evaluation scripts) to inject a specific client/provider
        # before initialize() so we don't unconditionally load a provider.
        if self.llm_client is None:
            from backend.agents.llm_client import LLMFactory, DEFAULT_SYSTEM_PROMPT
            self.llm_client = LLMFactory.get_client(
                provider="llama_cpp",
                system_prompt=DEFAULT_SYSTEM_PROMPT,
            )

        # Start LLM warmup in background (non-blocking), unless explicitly disabled.
        # Useful for evaluation runs where concurrent warmup can interfere with local llama.cpp.
        disable_warmup = os.getenv("DISABLE_LLM_WARMUP", "0").strip().lower() in {"1", "true", "yes"}
        if not disable_warmup:
            import threading
            warmup_thread = threading.Thread(target=self._warmup_llm, daemon=True)
            warmup_thread.start()

        # 6. Offline Data Sampler (Dynamic caching)
        self.data_sampler = DataSampler(self.engine, self.schema_data, db_name=db_id)
        # Run background sampling unless explicitly disabled
        disable_sampling = os.getenv("DISABLE_DATA_SAMPLER", "0").strip().lower() in {"1", "true", "yes"}
        if not disable_sampling:
            import threading
            sampling_thread = threading.Thread(target=self.data_sampler.build_cache, daemon=True)
            sampling_thread.start()
        
        # 7. Value Indexer (once)
        self.value_indexer = ValueIndexer()
        self.value_indexer.index_database(self.connector, self.schema_data, db_name=db_id)
        
        # 8. Column Pruner with semantic embeddings support
        self.column_embeddings_dict = {}
        try:
            from backend.cache.cache_manager import CacheManager
            cache_mgr = CacheManager(db_id)
            cached_col_emb = cache_mgr.load_column_embeddings()
            if cached_col_emb:
                # Accept both list-based cache (columns + embeddings) and dict-based cache (table__embeddings)
                if isinstance(cached_col_emb, dict) and "columns" in cached_col_emb and "embeddings" in cached_col_emb:
                    for i, col_meta in enumerate(cached_col_emb.get("columns", [])):
                        key = (col_meta["table"], col_meta["column"])
                        self.column_embeddings_dict[key] = cached_col_emb["embeddings"][i]
                else:
                    for table_key, table_embeds in cached_col_emb.items():
                        if not table_key.endswith("__embeddings") or not isinstance(table_embeds, dict):
                            continue
                        table_name = table_key.replace("__embeddings", "")
                        for col_name, embed in table_embeds.items():
                            self.column_embeddings_dict[(table_name, col_name)] = embed
                logger.info(f"Loaded {len(self.column_embeddings_dict)} column embeddings available for semantic matching")
        except Exception as e:
            logger.debug(f"Column embeddings cache loading failed: {e}")
            
        self.column_pruner = ColumnPruner(
            self.schema_data, 
            self.value_indexer,
            column_embeddings=self.column_embeddings_dict if self.column_embeddings_dict else None,
            model=None # Lazy loaded in ColumnPruner._check_semantic_similarity
        )
        
        # 8. Remaining engines
        self.filter_extractor = FilterExtractor(self.schema_data)
        self.join_minimizer = JoinMinimizer(self.schema_data)
        self.prompt_builder = PromptBuilder(self, max_prompt_tokens=2000)
        logger.info("Prompt builder ready")
        
        # 10. Query history logger - Disabled as requested
        # from backend.session_history import SessionHistoryManager
        # self.history = SessionHistoryManager()
        # self.history.initialize()
        # logger.info("Session history logger ready")

        self._initialized = True
        logger.info(f"QueryContext initialized in {time.time() - start:.1f}s")

    def _warmup_llm(self):
        """Warmup LLM KV cache with the full system prompt to reduce query latency."""
        try:
            logger.info("Starting LLM KV cache warmup with system prompt...")
            # We don't need a user question, just the system prompt to seed the cache
            # The client will use its internal self.system_prompt (DEFAULT_SYSTEM_PROMPT)
            warmup_user_msg = "Warmup. Reply with 'READY'."
            self.llm_client.generate(warmup_user_msg)
            logger.info("✓ LLM KV cache is now seeded with System Instructions")
        except Exception as e:
            logger.warning(f"LLM warmup failed (non-blocking): {e}")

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

    def get_formatted_schema(self, table_list: Optional[List[str]] = None) -> str:
        """
        Get compact, token-efficient schema representation for LLM prompts.
        
        Args:
            table_list: Specific tables to include. If None, all tables.
        
        Returns:
            Compact schema string with type info and constraints (~1500 tokens vs 2000+ for JSON).
        """
        if not self.schema_data:
            raise RuntimeError("Schema not initialized. Call initialize() first.")
        return SchemaFormatter.format_schema(self.schema_data, table_list)

    def estimate_schema_tokens(self, table_list: Optional[List[str]] = None) -> int:
        """Estimate tokens needed for schema in LLM prompt."""
        schema_str = self.get_formatted_schema(table_list)
        return SchemaFormatter.estimate_tokens(schema_str)

    # ── Join path caching ──

    def get_join_paths(self, tables: set) -> list:
        """Cached Steiner-tree / shortest-path join retrieval."""
        if not self.kg:
            raise RuntimeError("KnowledgeGraph not initialized. Call initialize() first.")
        
        key = frozenset(tables)
        if key not in self.join_path_cache:
            self.join_path_cache[key] = self.kg.find_multi_table_join_path(list(tables))
        return self.join_path_cache[key]

    def _dedupe_by_short_name(self, tables: list) -> list:
        """
        If the extractor yields both qualified and unqualified duplicates
        (e.g., main.Track and chinook.track), keep a single canonical table per short name.
        """
        if not tables:
            return []

        by_short = {}
        for t in tables:
            short = (t.split(".")[-1] if t else t).lower()
            by_short.setdefault(short, []).append(t)

        out = []
        for short, variants in by_short.items():
            if len(variants) == 1:
                out.append(variants[0])
                continue

            # Prefer schema-qualified names that match the current DB namespace we already use.
            preferred = None
            for pref in ("chinook.", "main."):
                for v in variants:
                    if v.lower().startswith(pref):
                        preferred = v
                        break
                if preferred:
                    break
            out.append(preferred or sorted(variants, key=lambda x: (len(x), x))[0])

        return out

    def _expand_tables_with_fk_targets(self, selected_tables: list, question: str) -> list:
        """
        Expand selected tables to include FK-referenced tables.
        
        Problem: Query "customers from New York" might select only 'address' table,
        but 'address' has a FK to 'city' table. Without 'city', the LLM can't filter
        by actual city names (address only has city_id, not city name).
        
        Solution: Scan selected tables for FK columns, and if the FK target table's
        name appears in the question, auto-include it.
        """
        expanded = set(selected_tables)
        question_lower = question.lower()
        
        # Scan each selected table for FK relationships
        for table_name in selected_tables:
            table_meta = self.schema_data["tables"].get(table_name, {})
            foreign_keys = table_meta.get("foreign_keys", [])
            
            for fk in foreign_keys:
                fk_target_table = fk.get("referred_table", "")
                target_short_name = fk_target_table.split(".")[-1].lower() if "." in fk_target_table else fk_target_table.lower()
                
                # If FK target table name appears in question, include it
                # E.g., question has "city" and address has FK to city -> include city table
                if target_short_name in question_lower and target_short_name:
                    expanded.add(fk_target_table)
                    logger.info(f"Auto-expanded table: {table_name} → {fk_target_table} (found '{target_short_name}' in question)")
        
        return list(expanded)

    # ── Prompt Assembly ──

    def _build_compact_schema(self, table_name: str, is_primary: bool, strategy: str = "baseline", 
                              pruned_column_names: Optional[List[str]] = None) -> str:
        """Compact schema format instead of full DDL."""
        table_meta = self.schema_data["tables"].get(table_name, {})
        columns = table_meta.get("columns", [])
        constraints = self._extract_constraints(table_name, table_meta)

        # Quote table name if it contains spaces
        display_name = table_name
        if ' ' in table_name:
            quote = self._get_quote_char()
            display_name = f"{quote}{table_name}{quote}"

        col_parts = []
        for col in columns:
            name = col.get("name", "")
            
            # PRUNING: If a list of pruned columns is provided, only include those.
            if pruned_column_names is not None and name not in pruned_column_names:
                continue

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
            schema_line = f"[Node:{display_name}] {col_str}"
            # Add brief role if available
            if is_primary:
                schema_line += " [PRIMARY]"
        else:
            schema_line = f"{display_name}: " + " | ".join(col_parts)
        return schema_line

    def _save_schema_json(self):
        """Save the current schema/KG as JSON for visualization."""
        from pathlib import Path
        import json
        kg_output_dir = str(Path(__file__).resolve().parents[2] / "backend" / "output" / "kg")
        if not Path(kg_output_dir).exists():
            Path(kg_output_dir).mkdir(parents=True, exist_ok=True)
        json_path = Path(kg_output_dir) / "current_schema.json"
        with open(json_path, 'w') as f:
            json.dump(self.kg.export_to_json(), f, indent=2)
        return str(json_path)

    def _build_prompt(self, question: str, primary_tables: list,
                      bridge_tables: list, join_clauses: list, strategy: str = "baseline",
                      history_summary: str = "") -> str:
        """Assemble the full structured single-pass prompt."""
        
        quote = self._get_quote_char()
        
        # 1. Extract implicit filters from question
        filter_extraction = {}
        filter_hints_text = ""
        if self.filter_extractor:
            all_tables = list(set(primary_tables + bridge_tables))
            filter_extraction = self.filter_extractor.extract_filters(question, context_tables=all_tables)
            filter_hints_text = format_filter_hints(filter_extraction)
            if filter_hints_text:
                logger.info(f"Filter extraction: found {filter_extraction['filter_count']} implicit filters")
        
        # 2. Analyze join necessity
        join_optimization = {}
        join_optimization_text = ""
        if self.join_minimizer:
            all_tables = list(set(primary_tables + bridge_tables))
            join_optimization = self.join_minimizer.analyze(
                question, 
                selected_tables=all_tables
            )
            if join_optimization.get("can_simplify"):
                join_optimization_text = JoinOptimizationHint.get_optimization_instructions(join_optimization)
                logger.info(f"Join minimizer: can reduce {len(all_tables)} tables to {len(join_optimization.get('recommended_tables', []))}")
        
        # 3. Column pruning logic: Only send relevant columns to save tokens
        pruned_schema = {}
        if self.column_pruner:
            all_tables = list(set(primary_tables + bridge_tables))
            pruned_schema = self.column_pruner.prune(question, all_tables)
            logger.info(f"Column pruner: reduced columns across {len(all_tables)} tables")

        # Build schema_text
        schema_sections = []
        for t in primary_tables:
            pruned_cols = pruned_schema.get(t)
            schema_sections.append(self._build_compact_schema(t, is_primary=True, strategy=strategy, pruned_column_names=pruned_cols))
        for t in bridge_tables:
            pruned_cols = pruned_schema.get(t)
            schema_sections.append(self._build_compact_schema(t, is_primary=False, strategy=strategy, pruned_column_names=pruned_cols))
        
        if strategy == "graphrag":
            schema_sections.insert(0, "Sub-Graph Topology:")
            
        schema_text = "\n".join(schema_sections).strip()

        # Build join_hints_text with FK reference explanations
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
                join_hints = [f"  {jc}" for jc in join_clauses]
                
                # ADD FK explanations
                join_hints.append("\n⚠️ Foreign Key References:")
                for table_name in primary_tables:
                    table_meta = self.schema_data["tables"].get(table_name, {})
                    fks = table_meta.get("foreign_keys", [])
                    for fk in fks:
                        source_cols = fk.get("constrained_columns", [])
                        target_table = fk.get("referred_table", "")
                        target_cols = fk.get("referred_columns", [])
                        if source_cols and target_table and target_cols:
                            join_hints.append(
                                f"  • {table_name}.{source_cols[0]} references {target_table}.{target_cols[0]}"
                            )
                            join_hints.append(
                                f"    └─ Use: JOIN {target_table} ON {table_name}.{source_cols[0]} = {target_table}.{target_cols[0]}"
                            )
                
                join_hints_text = "\n".join(join_hints)
            else:
                join_hints_text = "None needed."

        # Build samples_text - optimized for token count
        sample_sections = []
        if not self.data_sampler:
            raise RuntimeError("DataSampler not initialized. Call initialize() first.")
        samples = self.data_sampler.get_samples_for_tables(primary_tables)
        if samples:
            for t_name, t_data in samples.items():
                sample_sections.append(f"TABLE: {t_name}")
                # Tier 1: Column types ONLY (no value previews)
                col_info = []
                for col_name, col_meta in t_data.items():
                    if col_name == "samples":
                        continue
                    col_type = col_meta.get("type", "")
                    col_info.append(f"{col_name}({col_type})")
                if col_info:
                    sample_sections.append(f"  Cols: {', '.join(col_info)}")
                
                # Tier 2: Only 1-2 sample rows (not full verbose JSON)
                row_samples = t_data.get("samples", [])
                if row_samples:
                    sample_sections.append("  Sample row:")
                    import json
                    # Only include first row to save tokens
                    sample_sections.append(f"    {json.dumps(row_samples[0], default=str)}")
        samples_text = "\n".join(sample_sections).strip() if sample_sections else ""

        # Add ValueRAG Hint if strategy is applied
        value_hints_text = ""
        if strategy == "valuerag":
            if not self.value_indexer:
                raise RuntimeError("ValueIndexer not initialized. Call initialize() first.")
            value_hints = self.value_indexer.get_hint(question)
            if value_hints:
                value_hints_text = f"\n\n=== Value RAG Hints ===\n{value_hints}"
                
        # Inject History
        history_text = ""
        if history_summary:
            history_text = f"\n\nConversation Context:\nUser intent derived from prior messages: {history_summary}"

        # Final User Prompt Assembly
        prompt = f"""You are an expert SQL generator. Think step-by-step before writing SQL.

CRITICAL RULES — YOU MUST FOLLOW THESE:

1. MINIMIZE JOINS (HIGH PRIORITY):
   - Avoid JOINs unless absolutely necessary.
   - Check if all needed data is available in a single table FIRST.
   - Only JOIN when you need data from multiple tables.
   {join_optimization_text}

2. IMPLICIT FILTERS (DO NOT FORGET):
   - Apply these filters extracted from the question:
{filter_hints_text if filter_hints_text else "   (No implicit filters detected)"}

3. COLUMN HALLUCINATION PREVENTION (MOST IMPORTANT):
   - ONLY use columns explicitly listed in the schema for each table.
   - NEVER assume a column exists in a related table.
   - NEVER use dot notation like "table1.related_field" unless that exact column is shown in the schema.
   - If you need data from another table, you MUST JOIN that table first.
   - Example: If you want city name but only see city_id in address, JOIN the city table.

4. Foreign Key Handling:
   - Always use the exact column names shown in join hints.
   - If "address references city", use the JOIN exactly as shown: "JOIN city ON address.city_id = city.city_id".
   - Never improvise or shorten join conditions.

5. Negation handling:
   - For "do not have", "without", "not", use NOT EXISTS or LEFT JOIN + IS NULL.
   - Never ignore the word "not" or "do not".

6. Counting:
   - Always use COUNT() with proper GROUP BY.
   - Make sure the join path is correct — never invent columns.

7. Output rules:
   - Generate ONLY the SQL query — nothing else.
   - Keep the query short and minimal (maximum 12 lines).
   - Use exact column names from the schema only.

8. Identifier quoting:
   - If a table or column name contains spaces or special characters, enclose it in {quote} quotes.
   - Example: SELECT * FROM {quote}Business Entity{quote}
   - Also quote aliases with spaces: SELECT SUM(amount) AS {quote}Total Revenue{quote}

Use ONLY the provided schema and join hints.
If a column does not exist, do NOT invent it.

Schema (relevant tables only):
{schema_text}
{history_text}
Join hints (use ONLY if necessary):
{join_hints_text}

Data samples (use for correct literal values):
{samples_text}{value_hints_text}

Current question:
{question}
"""
        return prompt.strip()

    def _build_repair_prompt(self, question: str, bad_sql: str, errors: list,
                             primary_tables: list, bridge_tables: list,
                             join_clauses: list, strategy: str = "baseline",
                             history_summary: str = "") -> str:
        """Build a strict repair prompt when the model used invalid tables/columns."""
        base_prompt = self._build_prompt(
            question=question,
            primary_tables=primary_tables,
            bridge_tables=bridge_tables,
            join_clauses=join_clauses,
            strategy=strategy,
            history_summary=history_summary
        )
        errors_text = "\n".join(f"- {e}" for e in errors) if errors else "- Unknown error"
        repair = f"""

The previous SQL was invalid. Fix it.

Invalid SQL:
{bad_sql}

Errors:
{errors_text}

Rules:
- Use ONLY tables and columns shown in the schema above.
- Do NOT invent any table or column.
- Return ONLY the corrected SQL.
"""
        return (base_prompt + repair).strip()

    # ── Main Query Pipeline ──

    def answer_query(self, question: str, strategy: str = "baseline",
                     use_history: bool = None, history_limit: int = None,
                     auto_limit: bool = None) -> dict:
        """Full pipeline: select → join → prompt → generate → validate → execute."""
        if not self._initialized:
            self.initialize()

        # Handle defaults
        if use_history is None:
            use_history = self.use_history
        if history_limit is None:
            history_limit = self.history_limit
        if auto_limit is None:
            auto_limit = self.auto_limit
            
        timings = {}
        
        # Summarize History First (if enabled)
        history_summary = ""  # Temporarily disabled
        # if use_history and self.history:
        #     t0_hist = time.time()
        #     raw_history = self.history.build_context_prompt(session_id="server", limit=history_limit)
        #     if raw_history:
        #         # LLM summarization for smaller token footprint
        #         summary_prompt = f"Summarize the user's intent based on these previous queries in one short sentence, then write 'Current Query:' at the end.\n\n{raw_history}\n\nSummary:"
        #         try:
        #             out = self.llm_client.generate(summary_prompt).strip()
        #             history_summary = out.replace("Current Query:", "").strip()
        #         except Exception as e:
        #             logger.debug(f"History summarization failed: {e}")
        #     timings["history_summarization"] = time.time() - t0_hist
        #     if history_summary:
        #         logger.info(f"History Context Summarized: {history_summary}")

        # Stage 1: Table selection
        t0 = time.time()
        if not self.table_selector:
            raise RuntimeError("TableSelector not initialized. Call initialize() first.")
        selected_tables = self.table_selector.select_tables(question)

        # Force-include tables hinted by value matches (prevents drift on entity-heavy queries).
        if self.value_indexer:
            try:
                # If the user quoted a literal, only force-match entities that hit those quoted values.
                quoted_literals = set()
                for m in re.finditer(r"'([^']+)'|\"([^\"]+)\"", question):
                    lit = (m.group(1) or m.group(2) or "").strip().lower()
                    if lit:
                        quoted_literals.add(lit)

                entity_matches = self.value_indexer.lookup(question)
                forced_tables = []
                for em in entity_matches:
                    score = float(em.get("score") or 0.0)
                    if score < 0.90:
                        continue
                    word = (em.get("word") or "").strip().lower()
                    col = (em.get("column") or "").strip().lower()
                    tbl = em.get("table")
                    if not tbl:
                        continue

                    # If user quoted something, don't force unrelated fuzzy hits.
                    if quoted_literals and word not in quoted_literals:
                        continue

                    # Only force "name/title-ish" columns (avoids pulling in invoice/customer noise).
                    if not (("name" in col) or ("title" in col)):
                        continue

                    forced_tables.append(tbl)
                if forced_tables:
                    selected_tables = list(set(selected_tables) | set(forced_tables))
            except Exception as e:
                logger.debug(f"Value index lookup failed: {e}")

        # Lightweight synonym forcing (e.g., users say "songs" but schema uses "track").
        q_lower = question.lower()
        if any(w in q_lower for w in ["song", "songs", "track", "tracks", "music", "title"]):
            trackish = [t for t in (self.schema_data or {}).get("tables", {}).keys() if "track" in t.lower()]
            if trackish:
                selected_tables = list(set(selected_tables) | set(trackish))
        timings["table_selection"] = time.time() - t0
        logger.info(f"Table selection took {timings['table_selection']:.2f} seconds")
        logger.info(f"Selected tables: {selected_tables}")

        if not selected_tables:
            self._save_schema_json()
            return {
                "error": "No relevant tables found for the question.",
                "sql": None,
                "results": None,
                "timings": timings,
                "relevant_tables": [],
            }

        # If schema extraction produced duplicates across namespaces, collapse them early.
        selected_tables = self._dedupe_by_short_name(selected_tables)
        
        # NEW: Expand selected tables to include FK-related tables (using KG)
        # E.g., if "address" is selected and question mentions "city", 
        # auto-include the "city" table since address has city_id FK
        expanded_tables = self._expand_tables_with_fk_targets(selected_tables, question)
        expanded_tables = self._dedupe_by_short_name(expanded_tables)
        logger.info(f"Expanded tables (with FK targets): {expanded_tables}")

        # Stage 2: KG join retrieval — use expanded tables
        t0 = time.time()
        if len(expanded_tables) > 1:
            join_clauses = self.get_join_paths(set(expanded_tables))
            logger.info(f"Found join clauses: {join_clauses}")
        else:
            logger.info(f"Only {len(expanded_tables)} table(s) - no joins needed")
            join_clauses = []
        timings["join_retrieval"] = time.time() - t0
        logger.info(f"KG join retrieval took {timings['join_retrieval']:.2f} seconds")

        # Separate primary vs bridge tables.
        # Important: if table selection is noisy, only keep the tables actually used by the join tree.
        join_tree_tables = set()
        if isinstance(join_clauses, list):
            for jc in join_clauses:
                if isinstance(jc, dict):
                    if jc.get("from_table"):
                        join_tree_tables.add(jc.get("from_table"))
                    if jc.get("to_table"):
                        join_tree_tables.add(jc.get("to_table"))

        # Standardize join formatting
        formatted_joins = []
        logger.info(f"Processing {len(join_clauses)} join clause(s)...")
        for jc in join_clauses:
            if isinstance(jc, dict):
                formatted_joins.append(f"JOIN {jc.get('to_table')} ON {jc.get('join_condition')}")
            else:
                formatted_joins.append(str(jc))
            logger.info(f"  Formatted join: {formatted_joins[-1]}")

        # Log join hints for user visibility
        if formatted_joins:
            logger.info(f"[JOIN HINTS] {len(formatted_joins)} join(s) to apply:")
            for jh in formatted_joins:
                logger.info(f"  {jh}")
        else:
            logger.info("[JOIN HINTS] None needed (single table query)")

        if join_tree_tables:
            primary_tables = [t for t in expanded_tables if t in join_tree_tables]
            bridge_tables = [t for t in join_tree_tables if t and t not in primary_tables]
        else:
            primary_tables = list(expanded_tables)
            bridge_tables = []
        logger.info(f"Primary: {primary_tables}, Bridge: {bridge_tables}")

        # Stage 3: Prompt assembly (using PromptBuilder)
        t0 = time.time()
        if not self.prompt_builder:
            raise RuntimeError("PromptBuilder not initialized. Call initialize() first.")
        
        # Use the new PromptBuilder which is more token-efficient
        prompt, build_metadata = self.prompt_builder.build(question, provided_tables=expanded_tables)
        logger.info(f"PromptBuilder metadata: {build_metadata}")
        timings["prompt_assembly"] = time.time() - t0
        logger.info(f"Prompt assembly took {timings['prompt_assembly']:.2f} seconds | total tokens: {build_metadata.get('total_tokens', 0)}, prompt length: {len(prompt)} chars")

        # Stage 4: SQL generation
        t0 = time.time()
        if not self.llm_client:
            raise RuntimeError("LLM client not initialized. Call initialize() first.")
        raw_sql = self.llm_client.generate(prompt)
        timings["llm_generation"] = time.time() - t0
        logger.info(f"LLM inference took {timings['llm_generation']:.2f} seconds")
        logger.info(f"Generated SQL: {raw_sql}")

        # Stage 5: Validation + execution
        t0 = time.time()

        # Clean the SQL
        cleaned_sql = self._clean_sql(raw_sql)
        
        # Apply auto-limit if enabled and not already present
        if auto_limit and "LIMIT" not in cleaned_sql.upper() and "COUNT(" not in cleaned_sql.upper():
            cleaned_sql += "\nLIMIT 100"

        # Attempt auto-fix for common issues
        cleaned_sql = self._auto_fix_sql(cleaned_sql, [])  # Always attempt, even if no errors

        # OPTIMIZATION: Only run LLM repair if needed (validation errors found)
        validation_errors = self._validate_sql(cleaned_sql, primary_tables + bridge_tables)
        
        if validation_errors:
            logger.info(f"Validation failed with {len(validation_errors)} errors. Attempting LLM repair...")
            repair_prompt = self._build_repair_prompt(
                question=question,
                bad_sql=cleaned_sql,
                errors=validation_errors,
                primary_tables=primary_tables,
                bridge_tables=bridge_tables,
                join_clauses=formatted_joins,
                strategy=strategy,
                history_summary=history_summary
            )
            repaired_sql = self.llm_client.generate(repair_prompt)
            cleaned_sql = self._clean_sql(repaired_sql)
            if auto_limit and "LIMIT" not in cleaned_sql.upper() and "COUNT(" not in cleaned_sql.upper():
                cleaned_sql += "\nLIMIT 100"
            
            # Final re-validation
            validation_errors = self._validate_sql(cleaned_sql, primary_tables + bridge_tables)
        else:
            logger.info("SQL validated successfully on first pass. Skipping repair.")

        # If invalid, return error without executing
        if validation_errors:
            timings["execution"] = time.time() - t0
            self._save_schema_json()
            return {
                "sql": cleaned_sql,
                "results": None,
                "timings": timings,
                "error": f"SQL validation failed: {validation_errors}",
                "relevant_tables": primary_tables + bridge_tables,
            }

        # Execute
        try:
            executor = SQLExecutor(self.connector)
            exec_result = executor.execute(cleaned_sql)
            timings["execution"] = time.time() - t0
            
            if exec_result["success"]:
                row_count = len(exec_result.get("data") or [])
                if self.history:
                    try:
                        self.history.save_interaction(
                            session_id="server",
                            user_query=question,
                            generated_sql=cleaned_sql,
                            result_summary=f"{row_count} rows returned"
                        )
                    except Exception as e:
                        logger.warning(f"Failed to save interaction history: {e}")
                self._save_schema_json()
                return {
                    "sql": cleaned_sql,
                    "results": exec_result["data"],
                    "timings": timings,
                    "error": None,
                    "relevant_tables": primary_tables + bridge_tables,
                }
            else:
                if self.history:
                    try:
                        self.history.save_interaction(
                            session_id="server",
                            user_query=question,
                            generated_sql=cleaned_sql,
                            result_summary=f"ERROR: {exec_result['error']}"
                        )
                    except Exception as e:
                        logger.warning(f"Failed to save interaction history: {e}")
                self._save_schema_json()
                return {
                    "sql": cleaned_sql,
                    "results": None,
                    "timings": timings,
                    "error": exec_result["error"],
                    "relevant_tables": primary_tables + bridge_tables,
                }
        except Exception as e:
            timings["execution"] = time.time() - t0
            self._save_schema_json()
            return {
                "sql": cleaned_sql,
                "results": None,
                "timings": timings,
                "error": str(e),
                "relevant_tables": primary_tables + bridge_tables,
            }

    def _get_quote_char(self) -> str:
        """Get the appropriate quote character for identifiers based on DB type."""
        if not self.db_config:
            return '"'  # default to double quote
        db_type = self.db_config.db_type
        if db_type.name == "MYSQL":
            return "`"
        elif db_type.name == "POSTGRESQL":
            return '"'
        else:  # SQLITE and others
            return '"'

    def _quote_identifiers_with_spaces(self, sql: str) -> str:
        """Quote table names and other identifiers that contain spaces."""
        quote = self._get_quote_char()
        
        # Pattern to match table names in FROM and JOIN clauses
        # This is simplistic; assumes no complex expressions
        def quote_if_needed(match):
            table = match.group(1).strip()
            if ' ' in table and not (table.startswith(quote) and table.endswith(quote)):
                return match.group(0).replace(table, f"{quote}{table}{quote}")
            return match.group(0)
        
        # FROM table
        sql = re.sub(r'\bFROM\s+([^\s,;]+)', quote_if_needed, sql, flags=re.IGNORECASE)
        # JOIN table
        sql = re.sub(r'\bJOIN\s+([^\s,;]+)', quote_if_needed, sql, flags=re.IGNORECASE)
        
        return sql

    def _quote_reserved_dotted_identifiers(self, sql: str) -> str:
        """
        Quote known reserved identifiers when they appear as dotted column refs.

        Example:
          Charges.Order -> Charges."Order"   (SQLite/Postgres)
          Charges.Order -> Charges.`Order`   (MySQL)

        This avoids accidental replacement of SQL keywords like ORDER BY by only
        targeting the dotted-column form.
        """
        quote = self._get_quote_char()
        reserved_cols = ["order"]

        fixed = sql
        for col in reserved_cols:
            # Match alias_or_table.<reserved_col> but do not touch already quoted forms.
            pattern = rf'(?i)\b([A-Za-z_][A-Za-z0-9_]*)\.{col}\b'
            fixed = re.sub(pattern, rf'\1.{quote}{col}{quote}', fixed)
        return fixed

    def _clean_sql(self, raw_sql: str) -> str:
        """Extract and clean SQL from LLM output, removing thinking tags and explanations."""
        if not raw_sql:
            return ""

        sql = raw_sql.strip()

        # Remove thinking tags and extended reasoning
        # Handle both <think>...</think> and variations
        import re
        sql = re.sub(r'<think>.*?</think>', '', sql, flags=re.DOTALL | re.IGNORECASE)
        sql = re.sub(r'<reasoning>.*?</reasoning>', '', sql, flags=re.DOTALL | re.IGNORECASE)
        sql = re.sub(r'<analysis>.*?</analysis>', '', sql, flags=re.DOTALL | re.IGNORECASE)
        sql = sql.strip()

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

        # Quote identifiers with spaces
        sql = self._quote_identifiers_with_spaces(sql)
        # Quote reserved dotted identifiers (e.g., Charges.Order)
        sql = self._quote_reserved_dotted_identifiers(sql)

        return sql

    def _validate_sql(self, sql: str, valid_tables: list) -> list:
        """Validate SQL against known schema using sqlglot."""
        errors = []
        # Known tables (both fully-qualified and unqualified)
        known_tables = set()
        for t in (self.schema_data or {}).get("tables", {}).keys():
            known_tables.add(t.lower())
            if "." in t:
                known_tables.add(t.split(".")[-1].lower())

        def _normalize_table_token(tok: str) -> str:
            tok = tok.strip().strip(";")
            tok = tok.strip("`").strip('"').strip("'")
            tok = tok.strip("[]").strip()
            return tok

        def _check_table_name(table_name: str):
            if not table_name:
                return
            name = _normalize_table_token(table_name).lower()
            if not name or name.startswith("(") or name in {"select"}:
                return
            short = name.split(".")[-1]
            if name not in known_tables and short not in known_tables:
                errors.append(f"Unknown table: {name}")

        # Prefer sqlglot when available (more accurate), but do a cheap fallback otherwise.
        try:
            import sqlglot
        except ImportError:
            for m in re.finditer(r"\bFROM\b\s+([^\s;]+)", sql, flags=re.IGNORECASE):
                _check_table_name(m.group(1))
            for m in re.finditer(r"\bJOIN\b\s+([^\s;]+)", sql, flags=re.IGNORECASE):
                _check_table_name(m.group(1))
            return errors

        try:
            parsed = sqlglot.parse_one(sql)
        except Exception as e:
            return [f"Parse error: {e}"]

        # Check referenced tables exist in our schema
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
        # Simple synonym map for common user terms -> real tables
        table_synonyms = {
            "song": "track",
            "songs": "track",
            "tracks": "track",
            "artists": "artist",
            "albums": "album",
        }

        for error in errors:
            if error.startswith("Unknown table:"):
                # Try synonym replacement first
                bad_table = error.replace("Unknown table:", "").strip()
                bad_table_short = bad_table.split(".")[-1].lower()
                if bad_table_short in table_synonyms:
                    replacement = table_synonyms[bad_table_short]
                    pattern = r"\b" + re.escape(bad_table_short) + r"\b"
                    fixed = re.sub(pattern, replacement, fixed)
                    continue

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
    
