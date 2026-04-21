"""
Schema formatter for compact, token-efficient representations.
"""

import logging

logger = logging.getLogger(__name__)


class SchemaFormatter:
    """Formats schema data into compact representations for LLM prompts."""

    @staticmethod
    def format_schema(schema_data: dict, table_list=None) -> str:
        """
        Format schema into compact, token-efficient text.
        
        Args:
            schema_data: Full schema dictionary from SchemaExtractor
            table_list: Specific tables to include. If None, include all.
        
        Returns:
            Compact schema string with table descriptions and column types.
        """
        if not schema_data:
            return ""
        
        tables = schema_data.get("tables", {})
        
        # Filter to requested tables if provided
        if table_list:
            tables = {k: v for k, v in tables.items() if k in table_list}
        
        if not tables:
            return ""
        
        lines = []
        for table_name, table_info in tables.items():
            # Table header
            lines.append(f"## {table_name}")
            
            # Columns
            columns = table_info.get("columns", [])
            if columns:
                for col in columns:
                    if isinstance(col, dict):
                        col_name = col.get("name", "")
                        col_type = col.get("type", "")
                        if col_name:
                            lines.append(f"  - {col_name} ({col_type})")
                    else:
                        lines.append(f"  - {col}")
        
        return "\n".join(lines)

    @staticmethod
    def estimate_tokens(text: str) -> int:
        """
        Rough token estimate using 1 token ≈ 4 characters rule.
        
        Args:
            text: Text to estimate tokens for
        
        Returns:
            Estimated token count
        """
        return max(1, len(text) // 4)
