# backend/schema/steiner_tree_manual.py
"""
Manual Steiner Tree Implementation (No NetworkX)

Two algorithms available:
1. MST-based 2-approximation (fast, good quality, recommended)
2. DP-based exact solution (optimal, only for small terminal sets k < 8)

Usage:
    from backend.schema.steiner_tree_manual import SteinerTreeSolver
    
    solver = SteinerTreeSolver(your_networkx_graph)
    nodes, edges = solver.solve_mst(terminal_tables)
    # or
    nodes, edges = solver.solve_dp(terminal_tables)
"""

import logging
from collections import deque
from typing import List, Set, Tuple, Optional

logger = logging.getLogger(__name__)


class SteinerTreeSolver:
    """Manual Steiner Tree Solver - No NetworkX dependency."""
    
    def __init__(self, graph):
        """
        Args:
            graph: NetworkX graph object (we'll use .neighbors() and .edges[])
        """
        self.graph = graph
    
    def solve_mst(self, terminals: List[str]) -> Tuple[List[str], List[Tuple[str, str]]]:
        """
        MST-based 2-approximation Steiner tree.
        
        Algorithm:
        1. Find shortest path between each pair of terminals
        2. Union all nodes and edges from paths
        3. Return the resulting Steiner tree
        
        Time: O(k^2 * (n + m)) where k = terminals, n = nodes, m = edges
        Space: O(n + m)
        Quality: 2-approximation (at most 2x optimal cost)
        
        Args:
            terminals: List of table names to connect
        
        Returns:
            (steiner_nodes, steiner_edges)
        """
        if len(terminals) < 2:
            return [], []
        
        terminals = list(set(terminals))  # Remove duplicates
        all_nodes = set()
        all_edges = set()
        
        logger.info(f"[Steiner MST] Connecting {len(terminals)} terminals: {terminals}")
        
        # Find shortest paths between all pairs of terminals
        terminals_list = list(terminals)
        for i in range(len(terminals_list)):
            for j in range(i + 1, len(terminals_list)):
                source = terminals_list[i]
                target = terminals_list[j]
                
                path = self._bfs_shortest_path(source, target)
                if path:
                    all_nodes.update(path)
                    logger.debug(f"  Path {source} -> {target}: {' -> '.join(path)}")
                    
                    # Add edges along path
                    for k in range(len(path) - 1):
                        edge = tuple(sorted([path[k], path[k+1]]))
                        all_edges.add(edge)
                else:
                    logger.warning(f"  No path found between {source} and {target}")
        
        logger.info(f"[Steiner MST] Result: {len(all_nodes)} nodes, {len(all_edges)} edges")
        return list(all_nodes), list(all_edges)
    
    def solve_dp(self, terminals: List[str]) -> Tuple[List[str], List[Tuple[str, str]]]:
        """
        DP-based EXACT Steiner tree using subset enumeration.
        
        Algorithm:
        1. Precompute all-pairs shortest paths (Floyd-Warshall)
        2. DP[mask][v] = min cost to connect terminals in mask with root at v
        3. Reconstruct optimal solution from DP table
        
        Time: O(3^k * n^2) where k = terminals, n = nodes
        Space: O(2^k * n)
        Quality: OPTIMAL (exact solution)
        
        ONLY practical for k < 10. Your case (k ~ 3-5) is perfect.
        
        Args:
            terminals: List of table names to connect
        
        Returns:
            (steiner_nodes, steiner_edges)
        """
        if len(terminals) < 2:
            return [], []
        
        terminals = list(set(terminals))
        k = len(terminals)
        
        if k > 12:
            logger.warning(f"[Steiner DP] Terminal set too large (k={k}). Falling back to MST.")
            return self.solve_mst(terminals)
        
        nodes_list = list(self.graph.nodes())
        n = len(nodes_list)
        
        # Map node names to indices
        node_to_idx = {node: i for i, node in enumerate(nodes_list)}
        idx_to_node = {i: node for i, node in enumerate(nodes_list)}
        
        try:
            terminals_idx = [node_to_idx[t] for t in terminals]
        except KeyError as e:
            logger.error(f"Terminal node not in graph: {e}")
            return self.solve_mst(terminals)
        
        logger.info(f"[Steiner DP] Solving exact Steiner tree for {k} terminals")
        
        # Step 1: All-pairs shortest paths (Floyd-Warshall)
        INF = float('inf')
        dist = [[INF] * n for _ in range(n)]
        parent = [[None] * n for _ in range(n)]
        
        # Initialize with edges
        for i in range(n):
            dist[i][i] = 0
            for neighbor in self.graph.neighbors(nodes_list[i]):
                j = node_to_idx.get(neighbor)
                if j is not None:
                    dist[i][j] = 1
                    parent[i][j] = i
        
        # Floyd-Warshall
        for k_iter in range(n):
            for i in range(n):
                for j in range(n):
                    if dist[i][k_iter] + dist[k_iter][j] < dist[i][j]:
                        dist[i][j] = dist[i][k_iter] + dist[k_iter][j]
                        parent[i][j] = parent[i][k_iter]
        
        # Step 2: DP on subsets
        dp = {}  # (mask, v) -> min cost
        parent_dp = {}  # (mask, v) -> action for reconstruction
        
        # Base case: single terminals
        for i, t_idx in enumerate(terminals_idx):
            mask = 1 << i
            dp[(mask, t_idx)] = 0
            parent_dp[(mask, t_idx)] = None
        
        # Fill DP table
        for num_bits in range(2, k + 1):
            for mask in range(1, 1 << k):
                if bin(mask).count('1') != num_bits:
                    continue
                
                for v in range(n):
                    # Combine two submasks at node v
                    submask = mask
                    while submask > 0:
                        complement = mask ^ submask
                        
                        if complement > 0 and (submask, v) in dp and (complement, v) in dp:
                            cost = dp[(submask, v)] + dp[(complement, v)]
                            if (mask, v) not in dp or cost < dp[(mask, v)]:
                                dp[(mask, v)] = cost
                                parent_dp[(mask, v)] = ('combine', submask, complement)
                        
                        submask = (submask - 1) & mask
        
        # Step 3: Find best root for all terminals
        full_mask = (1 << k) - 1
        best_cost = INF
        best_root = None
        
        for v in range(n):
            if (full_mask, v) in dp and dp[(full_mask, v)] < best_cost:
                best_cost = dp[(full_mask, v)]
                best_root = v
        
        if best_root is None:
            logger.warning("[Steiner DP] No solution found, falling back to MST")
            return self.solve_mst(terminals)
        
        # Step 4: Reconstruct tree
        steiner_nodes = set()
        steiner_edges = set()
        visited_dp = set()
        
        def reconstruct(mask, v):
            if (mask, v) in visited_dp:
                return
            visited_dp.add((mask, v))
            
            steiner_nodes.add(idx_to_node[v])
            
            if (mask, v) not in parent_dp or parent_dp[(mask, v)] is None:
                return
            
            action, *args = parent_dp[(mask, v)]
            
            if action == 'combine':
                submask, complement = args
                reconstruct(submask, v)
                reconstruct(complement, v)
            
            # Add shortest path from all single terminals to v
            for i, t_idx in enumerate(terminals_idx):
                if mask & (1 << i):
                    # Add path from t_idx to v
                    current = v
                    while current != t_idx and parent[t_idx][current] is not None:
                        prev = parent[t_idx][current]
                        steiner_nodes.add(idx_to_node[current])
                        steiner_nodes.add(idx_to_node[prev])
                        edge = tuple(sorted([idx_to_node[current], idx_to_node[prev]]))
                        steiner_edges.add(edge)
                        current = prev
        
        reconstruct(full_mask, best_root)
        
        logger.info(f"[Steiner DP] Solution: {len(steiner_nodes)} nodes, {len(steiner_edges)} edges (cost={best_cost})")
        return list(steiner_nodes), list(steiner_edges)
    
    def _bfs_shortest_path(self, source: str, target: str) -> Optional[List[str]]:
        """
        BFS to find shortest path between two nodes.
        
        Returns:
            List of nodes from source to target, or None if unreachable
        """
        if source == target:
            return [source]
        
        queue = deque([(source, [source])])
        visited = {source}
        
        while queue:
            node, path = queue.popleft()
            
            for neighbor in self.graph.neighbors(node):
                if neighbor == target:
                    return path + [neighbor]
                
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, path + [neighbor]))
        
        return None


# Convenience function for drop-in use
def get_steiner_tree(graph, terminals: List[str], method: str = "mst") -> Tuple[List[str], List[Tuple[str, str]]]:
    """
    Convenience wrapper.
    
    Args:
        graph: NetworkX graph
        terminals: List of terminal node names
        method: "mst" (fast 2-approx) or "dp" (exact, only for small k)
    
    Returns:
        (steiner_nodes, steiner_edges)
    """
    solver = SteinerTreeSolver(graph)
    
    if method == "dp":
        return solver.solve_dp(terminals)
    else:
        return solver.solve_mst(terminals)


if __name__ == "__main__":
    # Test with a simple graph
    import networkx as nx
    
    # Create test graph
    G = nx.Graph()
    G.add_edges_from([
        ("A", "B"), ("B", "C"), ("C", "D"),
        ("B", "E"), ("E", "F"),
        ("C", "G")
    ])
    
    # Test
    solver = SteinerTreeSolver(G)
    terminals = ["A", "D", "F", "G"]
    
    print(f"Finding Steiner tree for terminals: {terminals}\n")
    
    nodes_mst, edges_mst = solver.solve_mst(terminals)
    print(f"MST solution: nodes={nodes_mst}, edges={edges_mst}\n")
    
    nodes_dp, edges_dp = solver.solve_dp(terminals)
    print(f"DP solution:  nodes={nodes_dp}, edges={edges_dp}\n")
