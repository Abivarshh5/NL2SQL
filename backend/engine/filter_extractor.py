"""
Filter extraction for natural language to SQL WHERE clause hints.
"""

import logging
import re
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class FilterExtractor:
    """Extracts filter/constraint hints from natural language questions."""

    def __init__(self, schema_data: dict):
        """
        Initialize filter extractor.
        
        Args:
            schema_data: Schema dictionary from SchemaExtractor
        """
        self.schema_data = schema_data
        self.tables = schema_data.get("tables", {})

    def extract_filters(self, question: str, context_tables: Optional[List[str]] = None) -> Dict:
        """
        Extract potential filters from a natural language question.
        
        Args:
            question: Natural language question
            context_tables: Tables in the current query context
        
        Returns:
            Dictionary with extracted filter information
        """
        filters = {
            "where_clauses": [],
            "grouping_hints": [],
            "ordering_hints": [],
            "limit_hint": None,
            "filter_count": 0
        }
        
        q_lower = question.lower()
        
        # Look for LIMIT hints
        limit_match = re.search(r'(top|first|limit)\s+(\d+)', q_lower)
        if limit_match:
            filters["limit_hint"] = int(limit_match.group(2))
        
        # Look for GROUP BY hints
        if re.search(r'\bper\b|\beach\b|\bby\b', q_lower):
            per_match = re.search(r'\bper\s+(\w+)', q_lower)
            if per_match:
                filters["grouping_hints"].append(per_match.group(1))
        
        # Look for ORDER BY hints
        if re.search(r'(sort|order|ranked|highest|lowest|most|least)', q_lower):
            if 'descending' in q_lower or 'highest' in q_lower or 'most' in q_lower:
                filters["ordering_hints"].append("DESC")
            else:
                filters["ordering_hints"].append("ASC")

        filters["filter_count"] = (
            len(filters["where_clauses"]) +
            len(filters["grouping_hints"]) +
            len(filters["ordering_hints"]) +
            (1 if filters["limit_hint"] else 0)
        )
        
        return filters


def format_filter_hints(filter_extraction: Dict) -> str:
    """
    Format filter extraction results into hint text for the LLM.
    
    Args:
        filter_extraction: Output from FilterExtractor.extract_filters()
    
    Returns:
        Formatted hint text
    """
    hints = []
    
    if filter_extraction.get("limit_hint"):
        hints.append(f"- Limit results to {filter_extraction['limit_hint']} rows")
    
    for group_col in filter_extraction.get("grouping_hints", []):
        hints.append(f"- GROUP BY: {group_col}")
    
    for order in filter_extraction.get("ordering_hints", []):
        hints.append(f"- Order: {order}")
    
    return "\n".join(hints) if hints else ""
