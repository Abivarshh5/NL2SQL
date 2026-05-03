# backend/schema/knowledge_graph.py

import networkx as nx
from typing import List, Dict, Set, Tuple, Optional


class SchemaKnowledgeGraph:
    """
    Builds a graph representation of database schema where:
    - Nodes = tables (with column metadata as attributes)
    - Edges = foreign key relationships (with join columns as attributes)

    This enables:
    1. Finding valid join paths between any two tables
    2. Retrieving relevant tables for a given query
    3. Providing deterministic join conditions to the LLM
    """

    def __init__(self):
        self.graph = nx.Graph()  # undirected — joins work both ways
        self.schema_data = None

    def build_from_schema(self, schema: dict):
        """
        Build the knowledge graph from extracted schema metadata.

        Args:
            schema: output of SchemaExtractor.extract_full_schema()
        """
        self.schema_data = schema
        self.graph.clear()

        # STEP 1: Add table nodes
        for table_name, table_info in schema["tables"].items():
            column_names = [col["name"] for col in table_info["columns"]]
            pk_columns = table_info["primary_keys"]

            self.graph.add_node(
                table_name,
                node_type="table",
                columns=column_names,
                primary_keys=pk_columns,
                column_details=table_info["columns"]
            )

            # STEP 2: Add foreign key edges
        for fk in schema["foreign_keys"]:
            source = fk["source_table"]
            target = fk["target_table"]

            # Check if edge already exists to handle multiple FKs
            if self.graph.has_edge(source, target):
                # Append to existing edge metadata or keep track of multiple?
                # NetworkX Graph doesn't support multiple edges between same nodes
                # but we can store them in a list within the edge attributes.
                existing_data = self.graph.get_edge_data(source, target)
                if "extra_fk_conditions" not in existing_data:
                    existing_data["extra_fk_conditions"] = []
                
                existing_data["extra_fk_conditions"].append({
                    "source_columns": fk["source_columns"],
                    "target_columns": fk["target_columns"],
                    "join_condition": self._format_join_condition(fk)
                })
            else:
                self.graph.add_edge(
                    source,
                    target,
                    relationship_type="foreign_key",
                    source_columns=fk["source_columns"],
                    target_columns=fk["target_columns"],
                    join_condition=self._format_join_condition(fk)
                )

        # STEP 3: Cycle Detection (on a directed version of the graph)
        self._check_for_cycles()

    def _check_for_cycles(self):
        """Check for cycles in the schema logic using a directed graph."""
        dg = nx.DiGraph()
        for fk in self.schema_data["foreign_keys"]:
            dg.add_edge(fk["source_table"], fk["target_table"])
        
        try:
            cycle = nx.find_cycle(dg, orientation="original")
            print(f"WARNING: Circular reference detected in schema: {cycle}")
        except nx.NetworkXNoCycle:
            pass

    def _format_join_condition(self, fk: dict) -> str:
        """Create a SQL-ready join condition string."""
        conditions = []
        for src_col, tgt_col in zip(fk["source_columns"],
                                     fk["target_columns"]):
            conditions.append(
                f"{fk['source_table']}.{src_col} = "
                f"{fk['target_table']}.{tgt_col}"
            )
        return " AND ".join(conditions)

    def _resolve_table_name(self, name: str) -> Optional[str]:
        """
        Resolve a table name case-insensitively.
        Supports both 'table' and 'schema.table' formats.
        """
        if name in self.graph:
            return name
        
        name_lower = name.lower()
        
        # 1. Direct case-insensitive match
        for node in self.graph.nodes():
            if node.lower() == name_lower:
                return node
        
        # 2. Match without schema prefix (e.g., if user inputs 'Product' and node is 'Production.Product')
        # We only return if it's unambiguous
        matches = []
        for node in self.graph.nodes():
            parts = node.split('.')
            if len(parts) > 1 and parts[-1].lower() == name_lower:
                matches.append(node)
        
        if len(matches) == 1:
            return matches[0]
        elif len(matches) > 1:
            print(f"Ambiguous table name '{name}': found {matches}")
            
        return None

    # ===== CORE INNOVATION: JOIN PATH COMPUTATION =====

    def find_join_path(
        self,
        table_a: str,
        table_b: str
    ) -> Optional[List[dict]]:
        """
        Find the shortest valid join path between two tables.
        Returns ordered list of joins needed.

        This is what prevents hallucinated joins — the LLM
        never has to guess how tables connect.
        """
        if table_a not in self.graph or table_b not in self.graph:
            # try case-insensitive resolution
            table_a = self._resolve_table_name(table_a) or table_a
            table_b = self._resolve_table_name(table_b) or table_b
            if table_a not in self.graph or table_b not in self.graph:
                return None

        try:
            # BFS shortest path — guaranteed valid joins only
            path = nx.shortest_path(self.graph, table_a, table_b)
        except nx.NetworkXNoPath:
            return None

        # convert path to join instructions
        joins = []
        for i in range(len(path) - 1):
            edge_data = self.graph.edges[path[i], path[i + 1]]
            joins.append({
                "from_table": path[i],
                "to_table": path[i + 1],
                "join_condition": edge_data["join_condition"],
                "source_columns": edge_data["source_columns"],
                "target_columns": edge_data["target_columns"]
            })

        return joins

    def find_multi_table_join_path(
        self,
        tables: List[str]
    ) -> List[dict]:
        """
        Find join path connecting ALL specified tables.
        Uses manual Steiner tree implementation (no NetworkX dependency).

        This handles queries like:
        "Show students with their department names and course grades"
        -> needs: students, departments, grades, courses

        Always returns a list of join-dicts (possibly empty).
        """
        # filter to tables that actually exist in the graph
        # (with case-insensitive resolution for MySQL compatibility)
        valid_tables = []
        for t in tables:
            resolved = self._resolve_table_name(t)
            if resolved:
                valid_tables.append(resolved)
        if len(valid_tables) < 2:
            return []

        # compute steiner tree using manual implementation
        from backend.schema.steiner_tree_switch import get_steiner_tree_solver
        
        try:
            solver = get_steiner_tree_solver(self.graph, method="manual")
            steiner_nodes, steiner_edges = solver(valid_tables)
            
            if not steiner_edges:
                # fallback: pairwise shortest paths
                return self._fallback_pairwise_paths(valid_tables)
        except Exception as e:
            logger.warning(f"Manual Steiner tree failed: {e}. Using fallback.")
            # fallback: pairwise shortest paths
            return self._fallback_pairwise_paths(valid_tables)

        # extract ordered joins from the steiner tree edges
        joins = []
        for edge in steiner_edges:
            try:
                edge_data = self.graph.edges[edge[0], edge[1]]
                joins.append({
                    "from_table": edge[0],
                    "to_table": edge[1],
                    "join_condition": edge_data["join_condition"]
                })
            except KeyError:
                # skip edges that don't have join metadata (e.g. self-loops)
                continue

        return joins

    def _fallback_pairwise_paths(
        self, tables: List[str]
    ) -> List[dict]:
        """Fallback: connect tables pairwise via shortest paths."""
        all_joins = []
        visited_edges = set()
        for i in range(len(tables) - 1):
            path_joins = self.find_join_path(tables[i], tables[i + 1])
            if path_joins:
                for join in path_joins:
                    edge_key = (join["from_table"], join["to_table"])
                    if edge_key not in visited_edges:
                        all_joins.append(join)
                        visited_edges.add(edge_key)
        return all_joins

    # ===== SCHEMA RETRIEVAL =====

    def retrieve_schema(
        self,
        relevant_tables: List[str]
    ) -> dict:
        """
        Given a list of query-relevant tables, return ONLY
        those tables + any intermediate tables needed for joins,
        along with their columns and join paths.

        This is what gets sent to the LLM instead of the full schema.
        """
        # resolve table names case-insensitively
        resolved_tables = []
        for t in relevant_tables:
            resolved = self._resolve_table_name(t)
            if resolved:
                resolved_tables.append(resolved)

        # find all tables needed (including intermediates for joins)
        all_needed_tables = set(resolved_tables)

        # add intermediate tables from join paths
        joins = self.find_multi_table_join_path(resolved_tables)
        if not isinstance(joins, list):
            joins = []  # safety net for unexpected return types

        for join in joins:
            if isinstance(join, dict):
                all_needed_tables.add(join["from_table"])
                all_needed_tables.add(join["to_table"])

        # build retrieved schema
        retrieved = {
            "tables": {},
            "joins": joins,
            "join_sql_hints": []
        }

        for table in all_needed_tables:
            if table in self.schema_data["tables"]:
                retrieved["tables"][table] = self.schema_data["tables"][table]

        # generate SQL-ready join hints
        for join in joins:
            if isinstance(join, dict):
                retrieved["join_sql_hints"].append(
                    f"JOIN {join['to_table']} ON {join['join_condition']}"
                )

        return retrieved

    # ===== DEBUG / VISUALIZATION =====

    def get_graph_summary(self) -> dict:
        """Get summary stats for debugging."""
        return {
            "total_tables": self.graph.number_of_nodes(),
            "total_relationships": self.graph.number_of_edges(),
            "tables": list(self.graph.nodes()),
            "relationships": [
                {
                    "from": e[0],
                    "to": e[1],
                    "join": self.graph.edges[e[0], e[1]]["join_condition"],
                    "extra_joins": len(self.graph.edges[e[0], e[1]].get("extra_fk_conditions", []))
                }
                for e in self.graph.edges()
            ]
        }

    def get_table_info(self, table_name: str) -> Optional[dict]:
        """
        Get detailed debug info for a specific table in the graph.
        """
        resolved = self._resolve_table_name(table_name)
        if not resolved:
            return None
        
        node_data = self.graph.nodes[resolved]
        relationships = []
        for neighbor in self.graph.neighbors(resolved):
            edge_data = self.graph.get_edge_data(resolved, neighbor)
            relationships.append({
                "connected_to": neighbor,
                "join_condition": edge_data["join_condition"],
                "has_multiple_paths": "extra_fk_conditions" in edge_data
            })
            
        return {
            "table_name": resolved,
            "columns": node_data.get("columns", []),
            "primary_keys": node_data.get("primary_keys", []),
            "relationships": relationships
        }

    def save_to_json(self, output_path: str):
        """Save the graph structure to a JSON file."""
        import json
        data = self.export_to_json()
        with open(output_path, 'w') as f:
            json.dump(data, f, indent=4)
        print(f"Graph JSON saved to {output_path}")

    def save_outputs(self, base_dir: str, name: str = "schema_graph"):
        """Save both PNG and JSON outputs to a directory."""
        import os
        os.makedirs(base_dir, exist_ok=True)
        img_path = os.path.join(base_dir, f"{name}.png")
        json_path = os.path.join(base_dir, f"{name}.json")
        
        self.visualize(img_path)
        self.save_to_json(json_path)

    def visualize(self, output_path: str = "schema_graph.png"):
        """
        Save a clean Knowledge Graph visualization matching the reference aesthetic.
        - Light theme (white background).
        - Uniform light blue circular nodes.
        - Straight grey edges with full join condition labels.
        """
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            import networkx as nx
        except ImportError:
            print("Install matplotlib and networkx for visualization.")
            return

        n = self.graph.number_of_nodes()
        if n == 0:
            print("No tables to visualize.")
            return

        # --- 1. Layout Calculation ---
        # spring_layout with large k for spread-out nodes like the reference
        pos = nx.spring_layout(self.graph, k=2.5, iterations=50, seed=42)

        # Scale figure size
        fig_size = max(20, n * 1.5)
        fig, ax = plt.subplots(figsize=(fig_size, fig_size * 0.7))
        ax.set_facecolor("white")
        fig.patch.set_facecolor("white")
        
        # --- 2. Colors & Style ---
        color_node = "#add8e6"  # Light Blue
        color_edge = "#888888"  # Grey
        color_text = "black"
        
        # --- 3. Draw Edges (Straight Lines) ---
        nx.draw_networkx_edges(
            self.graph, pos,
            ax=ax,
            edge_color=color_edge,
            width=1.0,
            alpha=0.7,
            arrows=False  # Reference doesn't show arrows
        )

        # --- 4. Edge Labels (Join Conditions) ---
        edge_labels = {}
        for u, v, data in self.graph.edges(data=True):
            cond = data.get("join_condition", "")
            # Strip schema prefix for visualization (e.g., main.Table.Col -> Table.Col)
            clean_cond = " AND ".join([
                "=".join([p.split(".")[-2] + "." + p.split(".")[-1] if len(p.split(".")) > 2 else p for p in part.split("=")])
                for part in cond.split(" AND ")
            ])
            edge_labels[(u, v)] = clean_cond

        nx.draw_networkx_edge_labels(
            self.graph, pos,
            edge_labels=edge_labels,
            font_size=8,
            font_color=color_text,
            alpha=0.8,
            label_pos=0.5,
            rotate=True,  # Align with edge orientation
            ax=ax,
            clip_on=True
        )

        # --- 5. Draw Nodes ---
        nx.draw_networkx_nodes(
            self.graph, pos,
            node_size=3500,
            node_color=color_node,
            ax=ax
        )

        # Labels (Table Names - Lowercase)
        labels = {node: (node.split(".")[-1] if "." in node else node).lower() for node in self.graph.nodes()}
        nx.draw_networkx_labels(
            self.graph, pos,
            labels=labels,
            font_size=11,
            font_weight="bold",
            font_color=color_text,
            ax=ax
        )

        # --- Title ---
        plt.title(
            "Schema Knowledge Graph",
            color=color_text, fontsize=20, pad=20
        )

        ax.axis("off")
        plt.tight_layout()
        plt.savefig(output_path, dpi=150, bbox_inches="tight", facecolor="white")
        plt.close()
        print(f"Knowledge Graph saved to {output_path} (Reference Match)")



    def export_to_json(self) -> dict:
        """Export graph structure to JSON-serializable format."""
        data = {
            "nodes": [],
            "links": []
        }
        for node, attrs in self.graph.nodes(data=True):
            data["nodes"].append({
                "id": node,
                **{k: v for k, v in attrs.items() if k != "column_details"}
            })
        for u, v, attrs in self.graph.edges(data=True):
            data["links"].append({
                "source": u,
                "target": v,
                **attrs
            })
        return data

    def export_to_graphml(self, path: str):
        """Export graph to GraphML format."""
        # Convert dictionary attributes to strings for GraphML compatibility
        import networkx as nx
        temp_graph = self.graph.copy()
        for node in temp_graph.nodes:
            for attr in ['columns', 'primary_keys', 'column_details']:
                if attr in temp_graph.nodes[node]:
                    temp_graph.nodes[node][attr] = str(temp_graph.nodes[node][attr])
        
        for u, v in temp_graph.edges:
            # Handle extra_fk_conditions which might be present
            for attr in ['source_columns', 'target_columns', 'extra_fk_conditions']:
                if attr in temp_graph.edges[u, v]:
                    temp_graph.edges[u, v][attr] = str(temp_graph.edges[u, v][attr])
                    
        nx.write_graphml(temp_graph, path)
        print(f"Graph exported to {path}")
