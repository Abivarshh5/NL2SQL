#!/usr/bin/env python3
"""
Quick integration test: Verify that knowledge_graph.py uses manual Steiner tree.
"""

import sys
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

logging.basicConfig(
    level=logging.INFO,
    format='%(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Test 1: Verify the manual implementation is imported
try:
    from schema.steiner_tree_switch import get_steiner_tree_solver
    logger.info("✓ steiner_tree_switch module imported successfully")
except ImportError as e:
    logger.error(f"✗ Failed to import steiner_tree_switch: {e}")
    sys.exit(1)

# Test 2: Verify the manual implementation exists
try:
    from schema.steiner_tree_manual import SteinerTreeSolver
    logger.info("✓ SteinerTreeSolver class imported successfully")
except ImportError as e:
    logger.error(f"✗ Failed to import SteinerTreeSolver: {e}")
    sys.exit(1)

# Test 3: Check that knowledge_graph.py has the correct code
try:
    with open("backend/schema/knowledge_graph.py") as f:
        kg_code = f.read()
    
    if "get_steiner_tree_solver" in kg_code:
        logger.info("✓ knowledge_graph.py uses get_steiner_tree_solver")
    else:
        logger.error("✗ knowledge_graph.py doesn't use get_steiner_tree_solver")
        sys.exit(1)
    
    if "method=\"manual\"" in kg_code:
        logger.info("✓ knowledge_graph.py configured to use manual method")
    else:
        logger.error("✗ knowledge_graph.py not configured for manual method")
        sys.exit(1)
    
    if "nx.approximation.steiner_tree" in kg_code:
        logger.warning("⚠ Warning: Old nx.approximation.steiner_tree() still in code (might be elsewhere)")
    else:
        logger.info("✓ Old NetworkX steiner_tree removed from main code path")

except Exception as e:
    logger.error(f"✗ Failed to check knowledge_graph.py: {e}")
    sys.exit(1)

# Test 4: Quick functional test
try:
    import networkx as nx
    
    # Create a simple test graph
    G = nx.Graph()
    G.add_edges_from([
        ("A", "B"), ("B", "C"), ("C", "D"),
        ("B", "E"), ("E", "F")
    ])
    
    solver = get_steiner_tree_solver(G, method="manual")
    nodes, edges = solver(["A", "D", "F"])
    
    if nodes and edges:
        logger.info(f"✓ Manual solver works: {len(nodes)} nodes, {len(edges)} edges")
    else:
        logger.error("✗ Manual solver returned empty result")
        sys.exit(1)

except Exception as e:
    logger.error(f"✗ Functional test failed: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

logger.info("\n" + "="*60)
logger.info("✅ Integration test PASSED!")
logger.info("="*60)
logger.info("\nManual Steiner tree implementation is correctly integrated into the pipeline.")
logger.info("The knowledge_graph.py will now use the manual MST-based solver instead of NetworkX.")
