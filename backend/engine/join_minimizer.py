"""
Join optimization and minimization for efficient SQL queries.
"""

import logging
import re
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class JoinMinimizer:
    """Analyzes and minimizes unnecessary joins in SQL queries."""

    def __init__(self, schema_data: dict):
        """
        Initialize join minimizer.
        
        Args:
            schema_data: Schema dictionary from SchemaExtractor
        """
        self.schema_data = schema_data
        self.tables = schema_data.get("tables", {})
        self.foreign_keys = schema_data.get("foreign_keys", [])

    def analyze(self, question: str, selected_tables: List[str]) -> Dict:
        """
        Analyze whether joins can be simplified or removed.
        
        Args:
            question: Natural language question
            selected_tables: Tables selected for the query
        
        Returns:
            Dictionary with optimization suggestions
        """
        result = {
            "can_simplify": False,
            "removed_joins": [],
            "reason": "",
            "recommendation": ""
        }
        
        # If only one table selected, no joins possible
        if len(selected_tables) <= 1:
            return result
        
        q_lower = question.lower()
        
        # Check if question specifically asks for joins
        needs_join = any(word in q_lower for word in ['join', 'combine', 'together', 'with', 'and', 'related'])
        
        # If question doesn't mention relationships, could simplify
        if not needs_join and len(selected_tables) > 2:
            result["can_simplify"] = True
            result["removed_joins"] = selected_tables[1:]
            result["reason"] = "Question doesn't explicitly require joins between multiple tables"
            result["recommendation"] = f"Consider using only {selected_tables[0]}"
        
        return result


class JoinOptimizationHint:
    """Formats join optimization recommendations as hints for the LLM."""

    @staticmethod
    def get_optimization_instructions(optimization: Dict) -> str:
        """
        Convert join optimization analysis into LLM hints.
        
        Args:
            optimization: Output from JoinMinimizer.analyze()
        
        Returns:
            Formatted hint text for the LLM
        """
        hints = []
        
        if optimization.get("can_simplify"):
            hints.append(f"⚠️ Optimization: {optimization.get('reason', 'Joins can be simplified')}")
            if optimization.get("removed_joins"):
                hints.append(f"   Consider removing joins for: {', '.join(optimization['removed_joins'])}")
        
        if optimization.get("recommendation"):
            hints.append(f"→ {optimization['recommendation']}")
        
        return "\n".join(hints) if hints else ""
