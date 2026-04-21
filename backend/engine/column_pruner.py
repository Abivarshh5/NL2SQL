# backend/engine/column_pruner.py

import re
import logging
from typing import List, Dict, Set, Optional, Tuple
import os

logger = logging.getLogger(__name__)

class ColumnPruner:
    """
    Intelligently prunes columns to reduce prompt size while maintaining accuracy.
    
    Rules for keeping a column (in order):
    1. It's a Primary Key or Foreign Key (Essential for JOINs).
    2. Semantic match via embeddings (if available) - high similarity to question.
    3. Keyword match - column name appears in question tokens.
    4. ValueRAG match - column values match entities in database.
    5. Common fallback - always keeps common columns (id, name, date, etc).
    """

    # Essential "context" keywords that we almost always want to keep if they exist
    COMMON_COLUMNS = {
        "id", "name", "title", "date", "created_at", "status", "type", 
        "description", "total", "amount", "duration", "period", "active"
    }
    
    # Semantic synonyms for better keyword matching
    SEMANTIC_SYNONYMS = {
        "duration": ["period", "length", "active_in_months", "period_in_months"],
        "months": ["duration", "period_active"],
        "period": ["duration", "length", "months"],
        "subscription": ["subscription_item", "subscription_id"],
        "plan": ["plan_id", "plan_name"],
    }

    def __init__(self, schema_data: dict, value_indexer=None, column_embeddings=None, model=None):
        self.schema_data = schema_data
        self.value_indexer = value_indexer
        self.column_embeddings = column_embeddings  # Cached embeddings: {(table, col): embedding_vector}
        self.model = model  # Sentence transformer model for computing similarity

    def prune(self, question: str, target_tables: list) -> dict:
        """
        Identify columns to keep for target_tables based on the question.
        Returns a dict: { table_name: [column_names_to_keep] }
        """
        q_lower = question.lower()
        q_tokens = set(re.findall(r'\w+', q_lower))
        
        # Expand tokens with semantic synonyms
        expanded_tokens = set(q_tokens)
        for token in q_tokens:
            if token in self.SEMANTIC_SYNONYMS:
                expanded_tokens.update(self.SEMANTIC_SYNONYMS[token])

        # Step 1: Get ValueRAG hints if available
        value_hints_cols = set()
        if self.value_indexer:
            hints = self.value_indexer.get_hint(question)
            if hints:
                # Value hints are typically "Table.Column: values"
                matches = re.findall(r'\.(\w+):', hints)
                value_hints_cols.update(matches)

        results = {}
        for table_name in target_tables:
            table_meta = self.schema_data.get("tables", {}).get(table_name, {})
            if not table_meta:
                continue

            columns = table_meta.get("columns", [])
            fks = table_meta.get("foreign_keys", [])
            fk_cols = set()
            for fk in fks:
                fk_cols.update(fk.get("constrained_columns", []))

            keep_cols = []
            for col in columns:
                col_name = col.get("name", "")
                c_lower = col_name.lower()

                # Rule 1: Always keep PK and FK
                if col.get("primary_key") or col_name in fk_cols:
                    keep_cols.append(col_name)
                    continue

                # Rule 2: Semantic similarity (if embeddings available)
                if self._check_semantic_similarity(table_name, col_name, question, c_lower):
                    keep_cols.append(col_name)
                    continue

                # Rule 3: Keyword match (with synonym expansion)
                if any(token == c_lower or c_lower in token for token in expanded_tokens if len(token) > 2):
                    keep_cols.append(col_name)
                    continue

                # Rule 4: ValueRAG match
                if col_name in value_hints_cols:
                    keep_cols.append(col_name)
                    continue

                # Rule 5: Common fallback context
                if c_lower in self.COMMON_COLUMNS:
                    keep_cols.append(col_name)
                    continue
            
            # Ensure we don't return an empty list if nothing matched
            if not keep_cols:
                pk_cols = [c.get("name") for c in columns if c.get("primary_key")]
                keep_cols = pk_cols if pk_cols else [columns[0].get("name")] if columns else []

            results[table_name] = keep_cols

        return results

    def _check_semantic_similarity(self, table_name: str, col_name: str, question: str, c_lower: str) -> bool:
        """Check if column is semantically similar to the question."""
        if not self.column_embeddings:
            return False
        
        try:
            # Lazy load the model only when semantic search is genuinely triggered
            if self.model is None:
                logger.info("Lazy-loading SentenceTransformer for column pruning...")
                from sentence_transformers import SentenceTransformer
                self.model = SentenceTransformer("all-MiniLM-L6-v2")

            # Get the precomputed column embedding
            key = (table_name, col_name)
            if key not in self.column_embeddings:
                return False
            
            col_embedding = self.column_embeddings[key]
            
            # Compute question embedding
            q_embedding = self.model.encode(question, convert_to_tensor=False)
            
            # Compute cosine similarity
            from sklearn.metrics.pairwise import cosine_similarity
            similarity = cosine_similarity([q_embedding], [col_embedding])[0][0]
            
            # Threshold: keep if similarity > 0.6
            return similarity > 0.6
        except Exception as e:
            logger.debug(f"Semantic similarity check failed for {table_name}.{col_name}: {e}")
            return False
