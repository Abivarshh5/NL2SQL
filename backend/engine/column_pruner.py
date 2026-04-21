import logging
import re
from typing import List, Dict, Set, Tuple
from sentence_transformers import util
import torch

logger = logging.getLogger(__name__)


class ColumnPruner:
    """
    Semantic column selection using 5-level rule hierarchy.
    
    Rules (in order):
    1. PK/FK columns (always keep for joins)
    2. Semantic embeddings (cosine similarity > 0.6)
    3. Keyword matching + synonym expansion
    4. ValueRAG hints (column values match question entities)
    5. Common columns fallback (id, name, date, amount, etc.)
    """
    
    def __init__(self, ctx, similarity_threshold: float = 0.6):
        self.ctx = ctx
        self.similarity_threshold = similarity_threshold
        
        # Common column name synonyms for keyword matching
        self.synonyms = {
            'duration': ['period', 'length', 'active_in_months', 'months', 'days'],
            'amount': ['total', 'price', 'cost', 'value', 'sum'],
            'active': ['status', 'state', 'enabled', 'subscription_state'],
            'paid': ['payment', 'is_paid', 'payment_status', 'fulfilled'],
            'customer': ['client', 'user', 'account', 'subscriber'],
            'order': ['purchase', 'transaction', 'sale'],
            'product': ['item', 'sku', 'good', 'commodity'],
            'date': ['time', 'created', 'timestamp', 'when'],
        }
    
    def prune(self, question: str, table_name: str, all_columns: List[str]) -> List[str]:
        """
        Select relevant columns for a table given a question.
        Returns subset of all_columns.
        """
        if not all_columns:
            return []
        
        # Rule 1: Always keep PK/FK columns
        pk_fk_cols = self._get_pk_fk_columns(table_name, all_columns)
        kept_cols = set(pk_fk_cols)
        
        remaining_cols = [c for c in all_columns if c not in kept_cols]
        if not remaining_cols:
            return all_columns
        
        # Rule 2: Semantic embeddings (if available)
        semantic_cols = self._apply_semantic_matching(question, table_name, remaining_cols)
        kept_cols.update(semantic_cols)
        remaining_cols = [c for c in remaining_cols if c not in semantic_cols]
        
        # Rule 3: Keyword matching with synonyms
        keyword_cols = self._apply_keyword_matching(question, remaining_cols)
        kept_cols.update(keyword_cols)
        remaining_cols = [c for c in remaining_cols if c not in keyword_cols]
        
        # Rule 4: ValueRAG hints
        valuerag_cols = self._apply_valuerag_hints(question, table_name, remaining_cols)
        kept_cols.update(valuerag_cols)
        remaining_cols = [c for c in remaining_cols if c not in valuerag_cols]
        
        # Rule 5: Common columns fallback
        common_cols = self._apply_common_columns(remaining_cols)
        kept_cols.update(common_cols)
        
        return sorted(list(kept_cols))
    
    def _get_pk_fk_columns(self, table_name: str, all_columns: List[str]) -> List[str]:
        """Rule 1: Always keep PK and FK columns."""
        pk_fk = []
        schema_data = self.ctx.schema_data
        tables = schema_data.get("tables", {})
        
        if table_name in tables:
            table_info = tables[table_name]
            
            # PK columns
            if "primary_key" in table_info:
                pk = table_info["primary_key"]
                if isinstance(pk, list):
                    pk_fk.extend([c for c in pk if c in all_columns])
                elif isinstance(pk, str) and pk in all_columns:
                    pk_fk.append(pk)
            
            # FK columns
            if "foreign_keys" in table_info:
                for fk in table_info["foreign_keys"]:
                    if isinstance(fk, dict) and "column" in fk:
                        col = fk["column"]
                        if col in all_columns:
                            pk_fk.append(col)
                    elif isinstance(fk, str) and fk in all_columns:
                        pk_fk.append(fk)
        
        return list(set(pk_fk))
    
    def _apply_semantic_matching(self, question: str, table_name: str, columns: List[str]) -> List[str]:
        """Rule 2: Match question semantics to column names using embeddings."""
        if not hasattr(self.ctx, 'table_selector') or not hasattr(self.ctx.table_selector, 'column_embeddings'):
            return []
        
        try:
            column_embeddings = self.ctx.table_selector.column_embeddings
            cache_key = f"{table_name}__embeddings"
            
            if cache_key not in column_embeddings:
                return []
            
            # Get question embedding
            question_embedding = self.ctx.table_selector.model.encode(question, convert_to_tensor=True)
            
            # Get column embeddings
            col_embed_data = column_embeddings[cache_key]
            
            semantic_matches = []
            for col in columns:
                if col in col_embed_data:
                    col_embedding = torch.tensor(col_embed_data[col])
                    similarity = util.pytorch_cos_sim(question_embedding, col_embedding).item()
                    
                    if similarity > self.similarity_threshold:
                        semantic_matches.append((col, similarity))
            
            # Return columns above threshold, sorted by similarity
            semantic_matches.sort(key=lambda x: x[1], reverse=True)
            return [col for col, _ in semantic_matches]
        
        except Exception as e:
            logger.warning(f"Semantic matching failed: {e}")
            return []
    
    def _apply_keyword_matching(self, question: str, columns: List[str]) -> List[str]:
        """Rule 3: Match question keywords to column names (with synonym expansion)."""
        question_words = set(re.findall(r'\b\w+\b', question.lower()))
        matches = []
        
        for col in columns:
            col_lower = col.lower()
            
            # Direct keyword match
            if any(word in col_lower for word in question_words):
                matches.append(col)
                continue
            
            # Synonym match
            for keyword, syns in self.synonyms.items():
                if keyword in question_words:
                    if any(syn in col_lower for syn in syns):
                        matches.append(col)
                        break
        
        return list(set(matches))
    
    def _apply_valuerag_hints(self, question: str, table_name: str, columns: List[str]) -> List[str]:
        """Rule 4: Check if column values match entities mentioned in question."""
        if not hasattr(self.ctx, 'data_sampler') or not self.ctx.data_sampler.cache:
            return []
        
        valuerag_matches = []
        cache = self.ctx.data_sampler.cache.get("tables", {})
        table_cache = cache.get(table_name, {})
        
        question_lower = question.lower()
        
        for col in columns:
            if col not in table_cache:
                continue
            
            col_info = table_cache[col]
            if not isinstance(col_info, dict):
                continue
            
            values = col_info.get("values", [])
            if not values:
                continue
            
            # Check if any column values appear in the question
            for val in values:
                if isinstance(val, str) and val.lower() in question_lower:
                    valuerag_matches.append(col)
                    break
        
        return list(set(valuerag_matches))
    
    def _apply_common_columns(self, columns: List[str]) -> List[str]:
        """Rule 5: Keep commonly useful columns (id, name, date, status, amount, etc.)."""
        common_prefixes = {'id', 'name', 'title', 'date', 'time', 'status', 'state', 
                          'amount', 'total', 'price', 'created', 'modified', 'email',
                          'count', 'quantity', 'description', 'label'}
        
        common_cols = []
        for col in columns:
            col_lower = col.lower()
            if any(col_lower.startswith(prefix) or col_lower.endswith(prefix) 
                   for prefix in common_prefixes):
                common_cols.append(col)
        
        return common_cols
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
        if not self.model or not self.column_embeddings:
            return False
        
        try:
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
