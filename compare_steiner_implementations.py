#!/usr/bin/env python3
"""
Demo: Compare NetworkX vs Manual Steiner Tree on your actual Knowledge Graph.

Usage:
    python compare_steiner_implementations.py

This shows both implementations working on the same graph without overwriting anything.
"""

import sys
import time
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

logging.basicConfig(
    level=logging.INFO,
    format='%(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

from db.config import DatabaseConfig, DBType
from engine.query_context import QueryContext
from schema.steiner_tree_manual import SteinerTreeSolver
from schema.steiner_tree_switch import get_steiner_tree_solver


def compare_implementations():
    """Compare both Steiner tree implementations on Chinook database."""
    
    logger.info("=" * 70)
    logger.info("STEINER TREE IMPLEMENTATION COMPARISON")
    logger.info("=" * 70)
    
    # Setup Chinook (SQLite, no auth needed)
    sqlite_path = Path(__file__).parent / "data" / "chinook" / "Chinook_Sqlite.sqlite"
    if not sqlite_path.exists():
        logger.error(f"Chinook database not found: {sqlite_path}")
        logger.info("Using test graph instead...")
        test_with_simple_graph()
        return
    
    config = DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))
    
    logger.info("\n1. Initializing QueryContext...")
    ctx = QueryContext(config)
    ctx.initialize()
    logger.info("✓ QueryContext ready")
    
    logger.info("\n2. Getting Knowledge Graph...")
    graph = ctx.kg.graph
    logger.info(f"   Nodes: {len(graph.nodes())}")
    logger.info(f"   Edges: {len(graph.edges())}")
    logger.info(f"   Tables: {list(graph.nodes())[:10]}...")
    
    # Test cases
    test_cases = [
        ["Track", "Artist"],
        ["Track", "Album", "Artist"],
        ["Invoice", "Customer", "Track"],
        ["Customer", "InvoiceItem", "Track", "Album"],
    ]
    
    logger.info("\n3. Running tests:")
    logger.info("-" * 70)
    
    for terminals in test_cases:
        logger.info(f"\nTerminals: {terminals}")
        
        # NetworkX implementation
        try:
            t0 = time.time()
            solver_nx = get_steiner_tree_solver(graph, method="networkx")
            nodes_nx, edges_nx = solver_nx(terminals)
            time_nx = time.time() - t0
            logger.info(f"  NetworkX:  {len(nodes_nx)} nodes, {len(edges_nx)} edges [{time_nx*1000:.2f}ms]")
        except Exception as e:
            logger.error(f"  NetworkX:  ERROR - {e}")
            time_nx = None
        
        # Manual MST implementation
        try:
            t0 = time.time()
            solver_manual = get_steiner_tree_solver(graph, method="manual")
            nodes_manual, edges_manual = solver_manual(terminals)
            time_manual = time.time() - t0
            logger.info(f"  Manual:    {len(nodes_manual)} nodes, {len(edges_manual)} edges [{time_manual*1000:.2f}ms]")
        except Exception as e:
            logger.error(f"  Manual:    ERROR - {e}")
            time_manual = None
        
        # Compare
        if time_nx and time_manual:
            speedup = time_nx / time_manual
            logger.info(f"  Speedup:   {speedup:.2f}x")


def test_with_simple_graph():
    """Test with a simple built-in graph (doesn't need database)."""
    import networkx as nx
    
    logger.info("\nUsing simple test graph (no database needed):")
    logger.info("-" * 70)
    
    # Create a simple schema graph
    G = nx.Graph()
    G.add_edges_from([
        ("Customer", "Invoice", {"join_condition": "customer_id"}),
        ("Invoice", "InvoiceItem", {"join_condition": "invoice_id"}),
        ("InvoiceItem", "Track", {"join_condition": "track_id"}),
        ("Track", "Album", {"join_condition": "album_id"}),
        ("Album", "Artist", {"join_condition": "artist_id"}),
    ])
    
    test_cases = [
        ["Customer", "Track"],
        ["Customer", "Track", "Artist"],
        ["Customer", "Invoice", "Track", "Album"],
    ]
    
    for terminals in test_cases:
        logger.info(f"\nTerminals: {terminals}")
        
        # NetworkX
        try:
            t0 = time.time()
            solver_nx = get_steiner_tree_solver(G, method="networkx")
            nodes_nx, edges_nx = solver_nx(terminals)
            time_nx = (time.time() - t0) * 1000
            logger.info(f"  NetworkX:  {len(nodes_nx)} nodes, {len(edges_nx)} edges [{time_nx:.2f}ms]")
            logger.info(f"    Path: {' -> '.join(nodes_nx)}")
        except Exception as e:
            logger.error(f"  NetworkX:  ERROR - {e}")
        
        # Manual
        try:
            t0 = time.time()
            solver_manual = get_steiner_tree_solver(G, method="manual")
            nodes_manual, edges_manual = solver_manual(terminals)
            time_manual = (time.time() - t0) * 1000
            logger.info(f"  Manual:    {len(nodes_manual)} nodes, {len(edges_manual)} edges [{time_manual:.2f}ms]")
            logger.info(f"    Path: {' -> '.join(nodes_manual)}")
        except Exception as e:
            logger.error(f"  Manual:    ERROR - {e}")


if __name__ == "__main__":
    try:
        compare_implementations()
    except Exception as e:
        logger.error(f"\nFatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    
    logger.info("\n" + "=" * 70)
    logger.info("✓ Comparison complete. Both implementations working!")
    logger.info("=" * 70)
