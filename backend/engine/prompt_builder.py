import logging
import re
from typing import List, Optional, Dict, Tuple
from sqlalchemy import inspect, text

logger = logging.getLogger(__name__)

class PromptBuilder:
    def __init__(self, ctx, max_prompt_tokens: int = 4000):
        self.ctx = ctx
        self.max_prompt_tokens = max_prompt_tokens

    def build(self, question: str, provided_tables: Optional[List[str]] = None, top_k_tables: int = 5) -> Tuple[str, Dict]:
        metadata = {
            "question": question,
            "tables_selected": [],
            "join_hints": [],
            "filter_hints": [],
            "schema_tokens": 0,
            "total_tokens": 0,
        }
        
        if provided_tables is not None:
            selected_tables = provided_tables
        else:
            try:
                selected_tables = self.ctx.table_selector.select_tables(question, top_k=top_k_tables)
            except:
                selected_tables = list(self.ctx.schema_data.get("tables", {}).keys())[:top_k_tables]
        
        # Filter out tables not mentioned in question (unless required for joins)
        selected_tables = self._filter_unnecessary_tables(question, selected_tables)
        
        metadata["tables_selected"] = selected_tables
        
        jit_schema_lines = []
        zero_data_warnings = []
        
        engine = self.ctx.engine
        
        try:
            # 1. Use compact formatted schema from context
            schema_str = self.ctx.get_formatted_schema(selected_tables)
            
            # 2. Add empty table warnings if known from schema_data
            for full_table_name in selected_tables:
                table_meta = self.ctx.schema_data["tables"].get(full_table_name, {})
                if table_meta.get("row_count") == 0:
                    zero_data_warnings.append(
                        f"The table {full_table_name} is completely empty (0 rows). Do not query it."
                    )
        except Exception as e:
            logger.warning(f"Schema retrieval error: {e}")
            schema_str = self.ctx.get_formatted_schema(selected_tables)
        
        # 3. Generate Join Hints using FK relationships
        join_hints = []
        try:
            fk_map = self.ctx.schema_data.get("fk_relationships", {})
            
            # Build join hints for each pair of selected tables
            for i, from_table in enumerate(selected_tables):
                for to_table in selected_tables[i+1:]:
                    # Check direct FK relationship
                    if from_table in fk_map:
                        for fk_rel in fk_map[from_table]:
                            if fk_rel.get("to_table") == to_table:
                                from_col = fk_rel.get("from_column")
                                to_col = fk_rel.get("to_column")
                                cond = f"{from_table}.{from_col} = {to_table}.{to_col}"
                                
                                # Generate safe alias suggestions
                                safe_aliases = self._suggest_safe_aliases([to_table])
                                safe_alias = safe_aliases.get(to_table, "t1")
                                
                                # Make the hint explicit
                                join_hint = f"JOIN {to_table} {safe_alias} ON {cond}"
                                join_hints.append(join_hint)
        except:
            pass
        
        metadata["join_hints"] = join_hints
        
        filter_hints = self._extract_filter_hints(question, selected_tables)
        
        # 3. Add Data Context (Boolean/Categorical hints)
        value_hints = self._get_value_context(selected_tables)
        
        metadata["filter_hints"] = filter_hints + value_hints
        
        sections = []
        sections.append("## SCHEMA\n" + schema_str)
        
        # Add reserved keyword warnings
        reserved_warnings = self._get_reserved_keyword_warnings(selected_tables)
        if reserved_warnings:
            sections.append("## ⚠️ RESERVED KEYWORDS\n" + "\n".join(reserved_warnings))
        
        if join_hints:
            sections.append("## JOINS\n" + "\n".join(join_hints))
            
        all_constraints = filter_hints + value_hints + zero_data_warnings
        if all_constraints:
            sections.append("## CONSTRAINTS & DATA CONTEXT\n" + "\n".join(all_constraints))
        
        # Add aggregation hints if question contains "per", "each", "by"
        agg_hints = self._get_aggregation_hints(question, selected_tables)
        if agg_hints:
            sections.append("## AGGREGATION HINTS\n" + "\n".join(agg_hints))
            
        sections.append("## QUESTION\n" + question)
        sections.append("## INSTRUCTIONS\n" +
            "- Return ONLY the SQL code.\n" +
            "- Use the exact table and column names provided in the schema.\n" +
            "- IMPORTANT: For filtering, use the distinct values listed in the DATA CONTEXT if provided.\n" +
            "- When joining tables, use SAFE aliases (e.g., 'ord' for orders_returns, NOT 'or' which is reserved).\n" +
            "- When aggregating 'per X', include GROUP BY with the X column.\n" +
            "- For DISTINCT customer results from joins, ensure the join condition uses the correct FK column names.")
        
        prompt = "\n\n".join(sections)
        total_tokens = len(prompt) // 4
        metadata["total_tokens"] = total_tokens
        
        if total_tokens > self.max_prompt_tokens and len(selected_tables) > 2:
            return self.build(question, provided_tables=selected_tables[:-1])
        
        return prompt, metadata

    def _get_value_context(self, selected_tables: List[str]) -> List[str]:
        """Detect custom boolean literals (e.g. 'Yes'/'No') for selected tables."""
        hints = []
        if not hasattr(self.ctx, "data_sampler") or not self.ctx.data_sampler.cache:
            return hints
            
        cache = self.ctx.data_sampler.cache.get("tables", {})
        
        for table in selected_tables:
            if table in cache:
                table_samples = cache[table]
                for col_name, col_info in table_samples.items():
                    # Compact format: "table.col: [values] (not boolean)"
                    if isinstance(col_info, dict) and col_info.get("custom_boolean"):
                        vals = col_info.get("values", [])
                        hints.append(f"- {table}.{col_name}: {vals} (not boolean)")
                            
        return hints

    def _extract_filter_hints(self, question: str, selected_tables: List[str]) -> List[str]:
        return []

    def _get_reserved_keyword_warnings(self, selected_tables: List[str]) -> List[str]:
        """
        Compact reserved keyword warnings.
        e.g., 'orders_returns' table → avoid 'or', use 'ord' or 'ot' instead
        """
        SQL_RESERVED = {'or', 'and', 'not', 'in', 'is', 'select', 'from', 'where', 'group', 'by',
                       'order', 'join', 'inner', 'left', 'right', 'on', 'as', 'with', 'union',
                       'all', 'distinct', 'limit', 'offset', 'top', 'key', 'table', 'column',
                       'if', 'then', 'else', 'when', 'case', 'between', 'like', 'null',
                       'true', 'false', 'sum', 'count', 'avg', 'min', 'max'}
        
        warnings = []
        for table_name in selected_tables:
            short_name = table_name.split('.')[-1].lower()
            
            # Check if first 1-2 letters are reserved
            for alias_len in [1, 2, 3]:
                potential_alias = short_name[:alias_len]
                if potential_alias in SQL_RESERVED:
                    safe_alias = potential_alias + '_t'
                    warnings.append(f"{short_name}: avoid '{potential_alias}' (reserved) → use '{safe_alias}'")
                    break
        
        return warnings

    def _get_aggregation_hints(self, question: str, selected_tables: List[str]) -> List[str]:
        """
        Detect aggregation patterns and provide GROUP BY guidance (condensed format).
        """
        hints = []
        q_lower = question.lower()
        
        # Check for "per X" pattern
        if re.search(r'\bper\b|\beach\b|\bby\b\s+\w+', q_lower):
            per_match = re.search(r'\bper\s+(\w+)', q_lower)
            each_match = re.search(r'\beach\s+(\w+)', q_lower)
            by_match = re.search(r'\bgroup\s+by\s+(\w+)|\bby\s+(\w+)', q_lower)
            
            group_col = None
            if per_match:
                group_col = per_match.group(1)
            elif each_match:
                group_col = each_match.group(1)
            elif by_match:
                group_col = by_match.group(1) or by_match.group(2)
            
            if group_col:
                hints.append(f"GROUP BY {group_col}")
                
        # Check for aggregate functions (condensed: just function name)
        agg_funcs = ['sum', 'count', 'average', 'avg', 'minimum', 'min', 'maximum', 'max', 'total']
        for agg in agg_funcs:
            if agg in q_lower:
                hints.append(f"Use {agg.upper()}()")
                break
        
        return hints

    def _suggest_safe_aliases(self, table_names: List[str]) -> Dict[str, str]:
        """
        Generate safe aliases for tables, avoiding SQL reserved keywords.
        """
        SQL_RESERVED = {'or', 'and', 'not', 'in', 'is', 'select', 'from', 'where', 'group', 'by',
                       'order', 'join', 'inner', 'left', 'right', 'on', 'as', 'with', 'union',
                       'all', 'distinct', 'limit', 'offset', 'top', 'key', 'table', 'column',
                       'if', 'then', 'else', 'when', 'case', 'between', 'like', 'null',
                       'true', 'false', 'sum', 'count', 'avg', 'min', 'max'}
        
        aliases = {}
        counter = 1
        
        for table_name in table_names:
            short_name = table_name.split('.')[-1].lower()
            
            # Try progressively longer prefixes until we find a non-reserved one
            for alias_len in range(1, len(short_name) + 1):
                potential_alias = short_name[:alias_len]
                if potential_alias not in SQL_RESERVED:
                    aliases[table_name] = potential_alias
                    break
            else:
                # If all prefixes are reserved, use generic alias
                aliases[table_name] = f"t{counter}"
                counter += 1
        
        return aliases

    def _build_fallback_joins(self, selected_tables: List[str]) -> List[dict]:
        """
        Build join hints directly from FK metadata when KG fails.
        """
        if not selected_tables or len(selected_tables) < 2:
            return []
        
        joins = []
        schema_data = self.ctx.schema_data
        tables_dict = schema_data.get("tables", {})
        fk_rels = schema_data.get("fk_relationships", {})
        
        # Build join graph
        for from_table in selected_tables:
            if from_table not in fk_rels:
                continue
            
            for fk_rel in fk_rels[from_table]:
                to_table = fk_rel.get("to_table")
                if to_table not in selected_tables:
                    continue
                
                from_col = fk_rel.get("from_column")
                to_col = fk_rel.get("to_column")
                joins.append({
                    "from": from_table,
                    "to": to_table,
                    "condition": f"{from_table}.{from_col} = {to_table}.{to_col}"
                })
        
        return joins

    def _filter_unnecessary_tables(self, question: str, tables: List[str]) -> List[str]:
        """Remove tables unlikely to be relevant to the question."""
        q_lower = question.lower()
        relevant = []
        
        for table in tables:
            table_lower = table.lower()
            # Keep if table name appears in question or is a join table
            if table_lower in q_lower or any(part in q_lower for part in table_lower.split('_')):
                relevant.append(table)
            elif len(relevant) == 0:  # Always keep first table
                relevant.append(table)
        
        return relevant if relevant else tables[:3]
import logging
import re
from typing import List, Optional, Dict, Tuple
from sqlalchemy import inspect, text

logger = logging.getLogger(__name__)

class PromptBuilder:
    def __init__(self, ctx, max_prompt_tokens: int = 4000):
        self.ctx = ctx
        self.max_prompt_tokens = max_prompt_tokens

    def build(self, question: str, provided_tables: Optional[List[str]] = None, top_k_tables: int = 5) -> Tuple[str, Dict]:
        metadata = {
            "question": question,
            "tables_selected": [],
            "join_hints": [],
            "filter_hints": [],
            "schema_tokens": 0,
            "total_tokens": 0,
        }
        
        if provided_tables is not None:
            selected_tables = provided_tables
        else:
            try:
                selected_tables = self.ctx.table_selector.select_tables(question, top_k=top_k_tables)
            except:
                selected_tables = list(self.ctx.schema_data.get("tables", {}).keys())[:top_k_tables]
        
        # Filter out tables not mentioned in question (unless required for joins)
        selected_tables = self._filter_unnecessary_tables(question, selected_tables)
        
        metadata["tables_selected"] = selected_tables
        
        jit_schema_lines = []
        zero_data_warnings = []
        
        engine = self.ctx.engine
        
        try:
            # 1. Use compact formatted schema from context
            schema_str = self.ctx.get_formatted_schema(selected_tables)
            
            # 2. Add empty table warnings if known from schema_data
            for full_table_name in selected_tables:
                table_meta = self.ctx.schema_data["tables"].get(full_table_name, {})
                if table_meta.get("row_count") == 0:
                    zero_data_warnings.append(
                        f"The table {full_table_name} is completely empty (0 rows). Do not query it."
                    )
            
            metadata["schema_tokens"] = len(schema_str) // 4
        except Exception as e:
            logger.error(f"Schema generation failed: {e}")
            return self._fallback_prompt(question), metadata
        except Exception as e:
            logger.error(f"JIT schema generation failed: {e}")
            return self._fallback_prompt(question), metadata
        
        join_hints = []
        if len(selected_tables) > 1:
            raw_joins = []
            try:
                raw_joins = self.ctx.get_join_paths(set(selected_tables))
            except Exception as e:
                logger.debug(f"KG join path resolution failed: {e}, using FK fallback")
            
            # If KG returns empty or fails, build from schema FKs directly
            if not raw_joins:
                raw_joins = self._build_fallback_joins(selected_tables)
            
            # Enhanced join hints with explicit examples and safe aliases
            for join in raw_joins:
                to_t = join.get("to_table")
                cond = join.get("join_condition")
                
                if not to_t or not cond:
                    continue
                
                # Generate safe alias suggestions
                safe_aliases = self._suggest_safe_aliases([to_t])
                safe_alias = safe_aliases.get(to_t, "t1")
                
                # Make the hint more explicit
                join_hint = f"JOIN {to_t} {safe_alias} ON {cond}"
                join_hints.append(join_hint)
        
        metadata["join_hints"] = join_hints
        
        filter_hints = self._extract_filter_hints(question, selected_tables)
        
        # 3. Add Data Context (Boolean/Categorical hints)
        value_hints = self._get_value_context(selected_tables)
        
        metadata["filter_hints"] = filter_hints + value_hints
        
        sections = []
        sections.append("## SCHEMA\n" + schema_str)
        
        # Add reserved keyword warnings
        reserved_warnings = self._get_reserved_keyword_warnings(selected_tables)
        if reserved_warnings:
            sections.append("## ⚠️ RESERVED KEYWORDS\n" + "\n".join(reserved_warnings))
        
        if join_hints:
            sections.append("## JOINS\n" + "\n".join(join_hints))
            
        all_constraints = filter_hints + value_hints + zero_data_warnings
        if all_constraints:
            sections.append("## CONSTRAINTS & DATA CONTEXT\n" + "\n".join(all_constraints))
        
        # Add aggregation hints if question contains "per", "each", "by"
        agg_hints = self._get_aggregation_hints(question, selected_tables)
        if agg_hints:
            sections.append("## AGGREGATION HINTS\n" + "\n".join(agg_hints))
            
        sections.append("## QUESTION\n" + question)
        sections.append("## INSTRUCTIONS\n" +
            "- Return ONLY the SQL code.\n" +
            "- Use the exact table and column names provided in the schema.\n" +
            "- IMPORTANT: For filtering, use the distinct values listed in the DATA CONTEXT if provided.\n" +
            "- When joining tables, use SAFE aliases (e.g., 'ord' for orders_returns, NOT 'or' which is reserved).\n" +
            "- When aggregating 'per X', include GROUP BY with the X column.\n" +
            "- For DISTINCT customer results from joins, ensure the join condition uses the correct FK column names.")
        
        prompt = "\n\n".join(sections)
        total_tokens = len(prompt) // 4
        metadata["total_tokens"] = total_tokens
        
        if total_tokens > self.max_prompt_tokens and len(selected_tables) > 2:
            return self.build(question, provided_tables=selected_tables[:-1])
        
        return prompt, metadata

    def _get_value_context(self, selected_tables: List[str]) -> List[str]:
        """Detect custom boolean literals (e.g. 'Yes'/'No') for selected tables."""
        hints = []
        if not hasattr(self.ctx, "data_sampler") or not self.ctx.data_sampler.cache:
            return hints
            
        cache = self.ctx.data_sampler.cache.get("tables", {})
        
        for table in selected_tables:
            if table in cache:
                table_samples = cache[table]
                for col_name, col_info in table_samples.items():
                    # Only provide hints for columns explicitly marked as custom boolean
                    # to keep the prompt clean and focused.
                    if isinstance(col_info, dict) and col_info.get("custom_boolean"):
                        vals = col_info.get("values", [])
                        hints.append(f"- {table}.{col_name}: {vals} (not boolean)")
                            
        return hints

    def _extract_filter_hints(self, question: str, selected_tables: List[str]) -> List[str]:
        return []

    def _get_reserved_keyword_warnings(self, selected_tables: List[str]) -> List[str]:
        """
        Warn about SQL reserved keywords that could cause alias issues.
        e.g., 'orders_returns' table → alias 'or' is reserved
        """
        SQL_RESERVED = {'or', 'and', 'not', 'in', 'is', 'select', 'from', 'where', 'group', 'by',
                       'order', 'join', 'inner', 'left', 'right', 'on', 'as', 'with', 'union',
                       'all', 'distinct', 'limit', 'offset', 'top', 'key', 'table', 'column',
                       'if', 'then', 'else', 'when', 'case', 'between', 'like', 'null',
                       'true', 'false', 'sum', 'count', 'avg', 'min', 'max'}
        
        warnings = []
        for table_name in selected_tables:
            # Generate likely short aliases
            short_name = table_name.split('.')[-1].lower()
            
            # Check if first 1-2 letters are reserved
            for alias_len in [1, 2, 3]:
                potential_alias = short_name[:alias_len]
                if potential_alias in SQL_RESERVED:
                    safe_alias = potential_alias + '_t'  # Suggest safe alternative
                    warnings.append(f"{short_name}: avoid '{potential_alias}' (reserved) → use '{safe_alias}'")
                    break
        
        return warnings

    def _get_aggregation_hints(self, question: str, selected_tables: List[str]) -> List[str]:
        """
        Detect aggregation patterns in question and provide GROUP BY guidance.
        """
        hints = []
        q_lower = question.lower()
        
        # Check for "per X" pattern (customers per state, revenue per customer, etc)
        if re.search(r'\bper\b|\beach\b|\bby\b\s+\w+', q_lower):
            # Find the grouping dimension
            per_match = re.search(r'\bper\s+(\w+)', q_lower)
            each_match = re.search(r'\beach\s+(\w+)', q_lower)
            by_match = re.search(r'\bgroup\s+by\s+(\w+)|\bby\s+(\w+)', q_lower)
            
            group_col = None
            if per_match:
                group_col = per_match.group(1)
            elif each_match:
                group_col = each_match.group(1)
            elif by_match:
                group_col = by_match.group(1) or by_match.group(2)
            
            if group_col:
                hints.append(f"GROUP BY {group_col}")
                
        # Check for aggregate functions mentioned
        agg_funcs = ['sum', 'count', 'average', 'avg', 'minimum', 'min', 'maximum', 'max', 'total']
        for agg in agg_funcs:
            if agg in q_lower:
                hints.append(f"Use {agg.upper()}()")
                break
        
        return hints

    def _suggest_safe_aliases(self, table_names: List[str]) -> Dict[str, str]:
        """
        Generate safe aliases for tables, avoiding SQL reserved keywords.
        """
        SQL_RESERVED = {'or', 'and', 'not', 'in', 'is', 'select', 'from', 'where', 'group', 'by',
                       'order', 'join', 'inner', 'left', 'right', 'on', 'as', 'with', 'union',
                       'all', 'distinct', 'limit', 'offset', 'top', 'key', 'table', 'column',
                       'if', 'then', 'else', 'when', 'case', 'between', 'like', 'null',
                       'true', 'false', 'sum', 'count', 'avg', 'min', 'max'}
        
        aliases = {}
        counter = 1
        
        for table_name in table_names:
            short_name = table_name.split('.')[-1].lower()
            
            # Try progressively longer prefixes until we find a non-reserved one
            for alias_len in range(1, len(short_name) + 1):
                potential_alias = short_name[:alias_len]
                if potential_alias not in SQL_RESERVED:
                    aliases[table_name] = potential_alias
                    break
            else:
                # If all prefixes are reserved, use generic alias
                aliases[table_name] = f"t{counter}"
                counter += 1
        
        return aliases

    def _build_fallback_joins(self, selected_tables: List[str]) -> List[dict]:
        """
        Build join hints directly from FK metadata when KG fails.
        Connects tables using foreign key relationships.
        """
        if not selected_tables or len(selected_tables) < 2:
            return []
        
        joins = []
        schema_data = self.ctx.schema_data
        tables_dict = schema_data.get("tables", {})
        
        # Build a graph of FK relationships
        # For each selected table, find which other selected tables it can join to
        for table_name in selected_tables:
            if table_name not in tables_dict:
                continue
            
            table_meta = tables_dict[table_name]
            fks = table_meta.get("foreign_keys", [])
            
            for fk in fks:
                referred_table = fk.get("referred_table")
                
                # Only include joins to other selected tables
                if referred_table not in selected_tables:
                    continue
                
                constrained_cols = fk.get("constrained_columns", [])
                referred_cols = fk.get("referred_columns", [])
                
                if constrained_cols and referred_cols:
                    local_col = constrained_cols[0]
                    ref_col = referred_cols[0]
                    
                    # Generate safe alias for referred table
                    ref_alias = self._suggest_safe_aliases([referred_table]).get(referred_table, "rt")
                    local_alias = self._suggest_safe_aliases([table_name]).get(table_name, "lt")
                    
                    # Build join condition
                    join_condition = f"{local_alias}.{local_col} = {ref_alias}.{ref_col}"
                    
                    joins.append({
                        "to_table": referred_table,
                        "join_condition": join_condition
                    })
        
        return joins

    def _filter_unnecessary_tables(self, question: str, selected_tables: List[str]) -> List[str]:
        """
        Be conservative: only remove tables that are truly irrelevant.
        Keep bridge tables that might be needed for joins.
        
        Instead of removing tables, we prioritize - keep the most relevant ones.
        """
        q_lower = question.lower()
        
        # Don't filter if only 2-3 tables (likely minimal already)
        if len(selected_tables) <= 3:
            return selected_tables
        
        # Don't filter - let the knowledge graph decide what to keep via joins
        # Removing tables breaks bridge relationships
        # Better to let LLM use only the tables it needs
        logger.debug(f"Keeping all {len(selected_tables)} tables (bridge relationships preserved)")
        
        return selected_tables[:5]  # Hard limit at 5 to avoid huge prompts

    def _fallback_prompt(self, question: str) -> str:
        return f"SQL: {question}"

class PromptBuilderV2(PromptBuilder):
    pass
# backend/engine/prompt_builder.py
