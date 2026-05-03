#!/usr/bin/env python3
"""
Debug script to diagnose schema hallucination.
Shows exactly what SQL the LLM generates and why it fails.
"""

import sys
import os
import json

# Suppress warnings
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
import warnings
warnings.filterwarnings('ignore')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import text
from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph
from backend.schema.sampler import DataSampler
from backend.agents.table_selector import TableSelector
from backend.agents.llm_client import LLMFactory
from backend.value_indexer import ValueIndexer
from backend.engine.query_context import QueryContext

def debug_query(question: str, strategy: str = "baseline"):
    """Debug a problematic query to see schema, table selection, and generated SQL."""
    
    print(f"\n{'='*80}")
    print(f"DEBUGGING QUERY: {question}")
    print(f"STRATEGY: {strategy}")
    print(f"{'='*80}\n")
    
    # 1. Connect to database
    print("1. Connecting to database...")
    # Use SQLite Chinook database
    sqlite_path = os.path.join(os.path.dirname(__file__), "data", "chinook", "Chinook_Sqlite.sqlite")
    if not os.path.exists(sqlite_path):
        print(f"   ERROR - Database file not found at {sqlite_path}")
        return
    
    config = DatabaseConfig(
        db_type=DBType.SQLITE,
        database=sqlite_path
    )
    connector = DatabaseConnector(config)
    if not connector.connect():
        print("   ERROR - Failed to connect to database")
        return
    print("   OK - Connected to Chinook SQLite database\n")
    
    # 2. Extract schema
    print("2. Extracting schema...")
    extractor = SchemaExtractor(connector)
    schema = extractor.extract_full_schema()
    print(f"   OK - Found {len(schema['tables'])} tables")
    print(f"   Tables: {list(schema['tables'].keys())}\n")
    
    # 3. Initialize KG
    print("3. Building knowledge graph...")
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema)
    print("   OK - Knowledge graph built\n")
    
    # 4. Initialize components
    print("4. Initializing components...")
    table_selector = TableSelector(schema, mode="v1", kg=kg)
    sampler = DataSampler(connector.engine, schema)
    sampler.build_cache()
    value_indexer = ValueIndexer()
    value_indexer.index_database(connector, schema)
    llm_client = LLMFactory.get_client()
    print("   OK - All components initialized\n")
    
    # 5. Initialize QueryContext
    print("5. Setting up QueryContext...")
    context = QueryContext(
        schema=schema,
        connector=connector,
        table_selector=table_selector,
        kg=kg,
        sampler=sampler,
        value_indexer=value_indexer,
        llm_client=llm_client
    )
    context.initialize()
    print("   OK - QueryContext ready\n")
    
    # 6. SELECT TABLES
    print("6. Table Selection Phase...")
    selected_tables = table_selector.select_tables(question)
    print(f"   Selected tables: {selected_tables}")
    print(f"   Schema for selected tables:")
    for table_name in selected_tables:
        table_info = schema['tables'].get(table_name, {})
        columns = table_info.get('columns', [])
        col_names = [c['name'] for c in columns]
        print(f"     • {table_name}: {col_names}")
    
    # 7. EXPAND TABLES
    print("\n7. Table Expansion Phase (FK-based)...")
    expanded_tables = context._expand_tables_with_fk_targets(selected_tables, question)
    print(f"   Expanded tables: {expanded_tables}")
    print(f"   Schema for expanded tables:")
    for table_name in expanded_tables:
        table_info = schema['tables'].get(table_name, {})
        columns = table_info.get('columns', [])
        col_names = [c['name'] for c in columns]
        print(f"     • {table_name}: {col_names}")
    
    # 8. GET JOIN PATHS
    print("\n8. Join Path Retrieval...")
    if len(expanded_tables) > 1:
        join_clauses = context.get_join_paths(set(expanded_tables))
    else:
        join_clauses = []
    print(f"   Join clauses: {join_clauses}\n")
    
    # 9. BUILD PROMPT
    print("9. Building Prompt...")
    primary_tables = list(expanded_tables)
    bridge_tables = []
    formatted_joins = []
    for jc in join_clauses:
        if isinstance(jc, dict):
            formatted_joins.append(f"JOIN {jc.get('to_table')} ON {jc.get('join_condition')}")
            bridge_tables.append(jc.get('to_table'))
        else:
            formatted_joins.append(str(jc))
    
    prompt = context._build_prompt(question, primary_tables, bridge_tables, formatted_joins, strategy=strategy)
    
    # Show prompt sections
    print("   PROMPT SECTIONS:")
    print("   " + "="*76)
    lines = prompt.split('\n')
    for i, line in enumerate(lines):
        if i < 60:  # Show first 60 lines
            print(f"   {line}")
    if len(lines) > 60:
        print(f"   ... ({len(lines) - 60} more lines)")
    print("   " + "="*76 + "\n")
    
    # 10. GENERATE SQL
    print("10. Generating SQL from LLM...")
    generated_sql = llm_client.generate(prompt)
    print(f"   Generated SQL:")
    print("   " + "="*76)
    for line in generated_sql.split('\n'):
        print(f"   {line}")
    print("   " + "="*76 + "\n")
    
    # 11. VALIDATE SQL
    print("11. Validating SQL...")
    
    # Check for schema validation
    errors = []
    all_tables = list(schema['tables'].keys())
    
    # Extract table names from SQL
    import re
    from_match = re.search(r'FROM\s+(\w+)', generated_sql, re.IGNORECASE)
    join_matches = re.findall(r'JOIN\s+(\w+)', generated_sql, re.IGNORECASE)
    
    referenced_tables = []
    if from_match:
        referenced_tables.append(from_match.group(1))
    referenced_tables.extend(join_matches)
    
    print(f"   Tables referenced in SQL: {referenced_tables}")
    print(f"   Valid tables in schema: {all_tables}")
    
    for table in referenced_tables:
        if table not in all_tables:
            errors.append(f"   ERROR HALLUCINATION: Table '{table}' not in schema!")
    
    if errors:
        print("\n   ERRORS FOUND:")
        for error in errors:
            print(error)
    else:
        print("   OK - No table names hallucinated")
    
    # Check for column hallucination
    print("\n   Column Validation:")
    for table in referenced_tables:
        if table in schema['tables']:
            table_info = schema['tables'][table]
            valid_cols = set(col['name'].lower() for col in table_info.get('columns', []))
            
            # Extract columns referenced
            col_pattern = rf"{table}\\.(\w+)"
            col_matches = re.findall(col_pattern, generated_sql, re.IGNORECASE)
            
            for col in col_matches:
                if col.lower() not in valid_cols:
                    errors.append(f"   ERROR HALLUCINATION: Column '{col}' not in {table}")
            
            if col_matches:
                print(f"     + {table}: columns {col_matches} OK")
    
    if errors:
        print("\n   HALLUCINATION SUMMARY:")
        for error in errors:
            print(error)
    else:
        print("   OK - No invalid columns detected")
    
    # 12. TRY TO EXECUTE
    print("\n12. Attempting SQL Execution...")
    try:
        with connector.engine.connect() as conn:
            result = conn.execute(text(generated_sql))
            rows = result.fetchall()
        print(f"   OK - Query executed successfully! ({len(rows)} rows returned)")
        if rows:
            print(f"   First row: {rows[0]}")
    except Exception as e:
        print(f"   ERROR - Execution failed: {e}")
    
    print(f"\n{'='*80}")

if __name__ == "__main__":
    # Test with the three queries user reported
    queries = [
        "list top ten artists",
        "list songs by playlist 'Lost'",
        "list songs by artist 'lost'",
    ]
    
    # Get query from command line if provided
    if len(sys.argv) > 1:
        queries = [" ".join(sys.argv[1:])]
    
    for q in queries:
        try:
            debug_query(q)
        except Exception as e:
            print(f"\nERROR: {e}")
            import traceback
            traceback.print_exc()
