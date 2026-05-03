import re
from typing import Dict, List, Tuple, Set
from difflib import SequenceMatcher
from backend.db.connector import DatabaseConnector
from backend.schema.extractor import SchemaExtractor

class ValueIndexer:
    """
    Lite version of entity search.
    Scans the database for descriptive string values and indexes them
    to provide context hints for the LLM.
    """
    def __init__(self):
        # Maps value (lowercase) -> Set of (table_name, column_name)
        self.index: Dict[str, Set[Tuple[str, str]]] = {}
        # Maps numeric column (table.col) -> (min, max, avg) for range hints
        self.numeric_ranges: Dict[str, Tuple[float, float, float]] = {}
        # Maps date column (table.col) -> (min_date, max_date) for temporal hints
        self.date_ranges: Dict[str, Tuple[str, str]] = {}
        # Strategy: index columns that look like names, titles, categories, PLUS numeric/date columns
        self.targeted_patterns = [
            r'name', r'title', r'label', r'category', r'type', r'genre', r'artist', r'track', r'band', r'city', r'country'
        ]

    def index_database(self, connector: DatabaseConnector, schema_data: dict, limit_per_col: int = 1000, db_name: str = None):
        """
        Scans the database and builds an index of unique string values.
        Checks for cached index first to speed up initialization.
        """
        # Try to load from cache first
        from backend.cache.cache_manager import CacheManager
        cache = CacheManager(db_name or "chinook")
        cached_data = cache.load_value_index()
        
        if cached_data:
            # Use cached index
            cached_index = cached_data.get("index", {})
            # Convert lists back to sets of tuples
            self.index = {}
            for k, v_list in cached_index.items():
                try:
                    # v_list is a list of [table, column] pairs (JSON converted tuples to lists)
                    # Convert back to set of tuples
                    self.index[k] = set(tuple(item) if isinstance(item, list) else item for item in v_list)
                except:
                    # Fallback if format is unexpected
                    self.index[k] = set()
            print(f"OK Loaded value index from cache ({len(self.index)} indexed values)")
            return
        
        # No cache found, build from database
        print("Scanning database for descriptive values (first run, will be cached)...")
        self.index = {}
        tables = schema_data.get("tables", {})

        for table_name, table_meta in tables.items():
            schema_name = table_meta.get("schema")
            # For SQLite 'main' is usually the default and can be omitted in queries
            # but SQLAlchemy often includes it.
            
            for column in table_meta.get("columns", []):
                col_name = column["name"]
                col_type = str(column["type"]).lower()

                # Index string-like columns that match our patterns
                is_string = any(t in col_type for t in ["varchar", "text", "string", "char", "ntext", "nvarchar"])
                matches_pattern = any(re.search(pat, col_name, re.IGNORECASE) for pat in self.targeted_patterns)

                # Index numeric columns for range hints (price, salary, quantity, etc.)
                is_numeric = any(t in col_type for t in ["int", "bigint", "smallint", "decimal", "numeric", "float", "double", "real"])
                is_numeric_col = is_numeric and any(re.search(pat, col_name, re.IGNORECASE) 
                                                    for pat in [r'price', r'salary', r'quantity', r'count', r'amount', r'rate', r'cost', r'value', r'total'])
                
                # Index date columns for temporal hints (date, created, modified, etc.)
                is_date = any(t in col_type for t in ["date", "datetime", "timestamp", "time"])
                is_date_col = is_date and any(re.search(pat, col_name, re.IGNORECASE)
                                             for pat in [r'date', r'created', r'modified', r'start', r'end', r'from', r'to'])

                if is_string and matches_pattern:
                    try:
                        # Extract unique values. Handle schema qualification if present.
                        if "." in table_name:
                            parts = table_name.split(".")
                            # Quote each part: "main"."Artist"
                            quoted_table = ".".join([f'"{p}"' for p in parts])
                        else:
                            quoted_table = f'"{table_name}"'

                        query = f"SELECT DISTINCT \"{col_name}\" FROM {quoted_table} WHERE \"{col_name}\" IS NOT NULL LIMIT {limit_per_col}"
                        
                        rows = connector.execute_query(query)
                        count_for_col = 0
                        for row in rows:
                            val = str(row[col_name]).strip()
                            if val:
                                val_lower = val.lower()
                                if val_lower not in self.index:
                                    self.index[val_lower] = set()
                                self.index[val_lower].add((table_name, col_name))
                                count_for_col += 1
                        # print(f"  - Indexed {count_for_col} values for {table_name}.{col_name}")
                    except Exception as e:
                        print(f"  - Error indexing {table_name}.{col_name}: {e}")
                        pass
                
                # Index numeric ranges for WHERE clauses (price > 100, salary between X and Y)
                elif is_numeric_col:
                    try:
                        if "." in table_name:
                            parts = table_name.split(".")
                            quoted_table = ".".join([f'"{p}"' for p in parts])
                        else:
                            quoted_table = f'"{table_name}"'
                        
                        query = f"SELECT MIN(\"{col_name}\"), MAX(\"{col_name}\"), AVG(\"{col_name}\") FROM {quoted_table} WHERE \"{col_name}\" IS NOT NULL"
                        rows = connector.execute_query(query)
                        if rows:
                            row = rows[0]
                            min_val = float(row[list(row.keys())[0]]) if row[list(row.keys())[0]] is not None else 0
                            max_val = float(row[list(row.keys())[1]]) if row[list(row.keys())[1]] is not None else 0
                            avg_val = float(row[list(row.keys())[2]]) if row[list(row.keys())[2]] is not None else 0
                            col_key = f"{table_name}.{col_name}"
                            self.numeric_ranges[col_key] = (min_val, max_val, avg_val)
                    except Exception as e:
                        pass  # Silently skip if numeric extraction fails
                
                # Index date ranges for temporal queries (date > '2020-01-01', created between ...)
                elif is_date_col:
                    try:
                        if "." in table_name:
                            parts = table_name.split(".")
                            quoted_table = ".".join([f'"{p}"' for p in parts])
                        else:
                            quoted_table = f'"{table_name}"'
                        
                        query = f"SELECT MIN(\"{col_name}\"), MAX(\"{col_name}\") FROM {quoted_table} WHERE \"{col_name}\" IS NOT NULL"
                        rows = connector.execute_query(query)
                        if rows:
                            row = rows[0]
                            min_date = str(row[list(row.keys())[0]]) if row[list(row.keys())[0]] is not None else None
                            max_date = str(row[list(row.keys())[1]]) if row[list(row.keys())[1]] is not None else None
                            if min_date and max_date:
                                col_key = f"{table_name}.{col_name}"
                                self.date_ranges[col_key] = (min_date, max_date)
                    except Exception as e:
                        pass  # Silently skip if date extraction fails
        
        print(f"Indexed {len(self.index)} unique values across targeted columns.")
        
        # Save to cache for next time
        try:
            cache.save_value_index(self.index, metadata={"tables_scanned": len(tables)})
        except Exception as e:
            print(f"Warning: Could not save value index cache: {e}")

    def _normalize(self, text: str) -> str:
        """Normalize text for fuzzy matching: lowercase, remove spaces/hyphens."""
        return re.sub(r'[\s\-_]+', '', text.lower())
    
    def _fuzzy_match_score(self, query_term: str, indexed_val: str, threshold: float = 0.75) -> Tuple[float, str]:
        """
        Calculate similarity score between query term and indexed value.
        Tries both original and normalized versions.
        
        Returns: (score, matched_value) if score >= threshold, else (0, "")
        """
        # Normalize versions
        query_norm = self._normalize(query_term)
        indexed_norm = self._normalize(indexed_val)
        
        # Direct exact match
        if query_term.lower() == indexed_val.lower():
            return (1.0, indexed_val)
        
        # Normalized match (handles "newyork" vs "new york")
        if query_norm == indexed_norm and len(query_norm) > 2:
            return (0.95, indexed_val)
        
        # Fuzzy string matching using SequenceMatcher
        # Try both original and normalized versions
        score1 = SequenceMatcher(None, query_term.lower(), indexed_val.lower()).ratio()
        score2 = SequenceMatcher(None, query_norm, indexed_norm).ratio()
        max_score = max(score1, score2)
        
        if max_score >= threshold:
            return (max_score, indexed_val)
        
        return (0.0, "")

    def lookup(self, query_text: str) -> List[dict]:
        """
        Searches the index for values in the query using fuzzy matching.
        Handles variations like "newyork" vs "new york" automatically.
        Returns a list of matches sorted by match quality.
        """
        # Extract potential value references from query
        words = re.findall(r'\w+', query_text.lower())
        stop_words = {'the', 'and', 'for', 'list', 'show', 'all', 'with', 'starts', 'ends', 'that', 'where', 'find', 'from', 'me'}
        value_terms = [w for w in words if len(w) > 2 and w not in stop_words]
        
        # Also extract 2-3 word phrases that might be entity names
        phrases = re.findall(r'\b\w+\s+\w+(?:\s+\w+)?\b', query_text.lower())
        value_terms.extend([p.strip() for p in phrases if len(p.strip()) > 4])

        matches = []
        found_entities = set()

        # Fuzzy match each term against indexed values
        for term in value_terms:
            for indexed_val, locations in self.index.items():
                score, matched_val = self._fuzzy_match_score(term, indexed_val, threshold=0.7)
                
                if score > 0:
                    for table, col in locations:
                        entity_key = f"{table}.{col}:{matched_val}"
                        if entity_key not in found_entities:
                            matches.append({
                                "word": matched_val,
                                "table": table,
                                "column": col,
                                "score": score,
                                "query_term": term
                            })
                            found_entities.add(entity_key)
        
        # Sort by score (best matches first)
        matches.sort(key=lambda m: (-m["score"], m["word"]))
        
        return matches[:20]  # Return top 20 matches

    def get_hint(self, query_text: str, allowed_tables: Set[str] = None) -> str:
        """
        Returns a formatted string containing hints for the LLM.
        Includes fuzzy-matched string values, numeric ranges, and date ranges.
        """
        matches = self.lookup(query_text)
        allowed_tables = {t.lower() for t in allowed_tables} if allowed_tables else None
        
        if allowed_tables:
            filtered = []
            for m in matches:
                t = m.get("table", "").lower()
                short = t.split(".")[-1] if t else ""
                if t in allowed_tables or short in allowed_tables:
                    filtered.append(m)
            matches = filtered
        
        hints = []
        
        # String entity hints with fuzzy match quality indicators
        if matches:
            hints.append("Database Value Hints (including fuzzy matches):")
            grouped = {}
            for m in matches:
                key = (m["table"], m["column"])
                if key not in grouped:
                    grouped[key] = []
                query_term = m.get("query_term", "")
                score = m.get("score", 0)
                matched_val = m["word"]
                
                # Show if this is a fuzzy match or exact match
                if score == 1.0:
                    display = f"'{matched_val}'"
                elif score >= 0.9:
                    display = f"'{matched_val}' (exact, normalized)"
                else:
                    display = f"'{matched_val}' (fuzzy match: {query_term} → {matched_val})"
                
                grouped[key].append(display)
            
            for (table, col), vals in grouped.items():
                vals_str = ", ".join(vals[:5])  # show top 5 matches
                hints.append(f"- String values in '{table}'.'{col}': {vals_str}")
        
        # Numeric range hints
        query_lower = query_text.lower()
        numeric_keywords = ['price', 'salary', 'amount', 'quantity', 'cost', 'rate', 'total', 'value']
        for col_key, (min_val, max_val, avg_val) in self.numeric_ranges.items():
            # Only include if keyword mentioned in query
            col_short = col_key.split('.')[-1].lower()
            if any(kw in query_lower for kw in numeric_keywords) or col_short in query_lower:
                if allowed_tables:
                    table_part = ".".join(col_key.split(".")[:-1]).lower()
                    short_table = table_part.split(".")[-1] if table_part else ""
                    if table_part not in allowed_tables and short_table not in allowed_tables:
                        continue
                if not hints:
                    hints.append("Database Value Hints:")
                hints.append(f"- Numeric column {col_key}: range [{min_val:.2f}, {max_val:.2f}], avg {avg_val:.2f}")
        
        # Date range hints
        date_keywords = ['date', 'before', 'after', 'between', 'created', 'modified', 'start', 'end']
        for col_key, (min_date, max_date) in self.date_ranges.items():
            col_short = col_key.split('.')[-1].lower()
            if any(kw in query_lower for kw in date_keywords) or col_short in query_lower:
                if allowed_tables:
                    table_part = ".".join(col_key.split(".")[:-1]).lower()
                    short_table = table_part.split(".")[-1] if table_part else ""
                    if table_part not in allowed_tables and short_table not in allowed_tables:
                        continue
                if not hints:
                    hints.append("Database Value Hints:")
                hints.append(f"- Date column {col_key}: range [{min_date}, {max_date}]")
        
        return "\n".join(hints) if hints else ""
    
    def suggest_values(self, query_text: str, allowed_tables: Set[str] = None) -> Dict[str, List[dict]]:
        """
        Returns a structured dict of value suggestions for the user.
        Useful for autocomplete/recommendations in the UI.
        
        Format:
        {
            "newyork": [
                {
                    "value": "New York",
                    "table": "customers",
                    "column": "city",
                    "match_quality": "exact_normalized"
                }
            ]
        }
        """
        matches = self.lookup(query_text)
        allowed_tables = {t.lower() for t in allowed_tables} if allowed_tables else None
        
        if allowed_tables:
            filtered = []
            for m in matches:
                t = m.get("table", "").lower()
                short = t.split(".")[-1] if t else ""
                if t in allowed_tables or short in allowed_tables:
                    filtered.append(m)
            matches = filtered
        
        # Group by query term to show alternatives
        suggestions = {}
        for m in matches:
            query_term = m.get("query_term", "")
            if query_term not in suggestions:
                suggestions[query_term] = []
            
            score = m.get("score", 0)
            if score == 1.0:
                quality = "exact"
            elif score >= 0.9:
                quality = "exact_normalized"
            else:
                quality = f"fuzzy_{int(score*100)}"
            
            suggestions[query_term].append({
                "value": m["word"],
                "table": m["table"],
                "column": m["column"],
                "match_quality": quality,
                "score": round(score, 3)
            })
        
        return suggestions
