# backend/schema/steiner_tree_switch.py
"""
Steiner Tree Provider - Switch between NetworkX and manual implementations.

Usage in knowledge_graph.py:
    from backend.schema.steiner_tree_switch import get_steiner_tree_solver
    
    # In get_join_paths():
    solver = get_steiner_tree_solver(self.graph, method="manual")
    # or
    solver = get_steiner_tree_solver(self.graph, method="networkx")
"""

import logging
from typing import Tuple, List

logger = logging.getLogger(__name__)


def get_steiner_tree_solver(graph, method: str = "networkx"):
    """
    Get a Steiner tree solver.
    
    Args:
        graph: NetworkX graph
        method: "networkx" (default) or "manual"
    
    Returns:
        Callable that takes terminals list and returns (nodes, edges)
    """
    if method == "manual":
        from backend.schema.steiner_tree_manual import SteinerTreeSolver
        solver = SteinerTreeSolver(graph)
        return lambda terminals: solver.solve_mst(terminals)
    
    elif method == "networkx":
        def networkx_solver(terminals):
            import networkx as nx
            valid_terminals = [t for t in terminals if t in graph.nodes()]
            if len(valid_terminals) < 2:
                return [], []
            
            try:
                steiner = nx.approximation.steiner_tree(graph, valid_terminals)
                nodes = list(steiner.nodes())
                edges = list(steiner.edges())
                return nodes, edges
            except Exception as e:
                logger.warning(f"NetworkX steiner_tree failed: {e}. Returning empty.")
                return [], []
        
        return networkx_solver
    
    else:
        raise ValueError(f"Unknown method: {method}. Use 'networkx' or 'manual'.")


# Enum-like constants for clarity
STEINER_METHOD_NETWORKX = "networkx"
STEINER_METHOD_MANUAL = "manual"

# Global config (can be set at startup)
STEINER_CURRENT_METHOD = STEINER_METHOD_NETWORKX


def set_steiner_method(method: str):
    """Set the global Steiner tree method for all solvers."""
    global STEINER_CURRENT_METHOD
    if method not in [STEINER_METHOD_NETWORKX, STEINER_METHOD_MANUAL]:
        raise ValueError(f"Invalid method: {method}")
    STEINER_CURRENT_METHOD = method
    logger.info(f"Steiner tree method set to: {method}")


def get_current_steiner_method():
    """Get the current global Steiner tree method."""
    return STEINER_CURRENT_METHOD
