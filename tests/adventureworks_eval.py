# tests/adventureworks_eval.py
"""
Interactive AdventureWorks Evaluation Runner.
Prompts for credentials and runs hard-mode test cases.
"""

import sys
import os
import json
import time
import re
from pathlib import Path
from colorama import init, Fore, Style

# Fix import path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.connector import DatabaseConnector
from backend.db.config import DatabaseConfig, DBType
from backend.schema.extractor import SchemaExtractor
from backend.schema.knowledge_graph import SchemaKnowledgeGraph
from backend.agents.table_selector import TableSelector
from backend.agents.llm_client import LLMFactory
from backend.engine.executor import SQLExecutor

init(autoreset=True)

def run_eval():
    print(f"\n{Fore.CYAN}{'='*60}")
    print(f"{Fore.CYAN}       ADVENTUREWORKS ADVANCED BENCHMARK")
    print(f"{Fore.CYAN}{'='*60}\n")

    # 1. Credentials Collection
    if len(sys.argv) > 1:
        # Format: python script.py <type> <host> <port> <db> <user> <pass>
        db_type_in = sys.argv[1]
        host = sys.argv[2]
        port = int(sys.argv[3])
        database = sys.argv[4]
        username = sys.argv[5]
        password = sys.argv[6]
        db_type = DBType.POSTGRESQL if "post" in db_type_in.lower() else DBType.MYSQL
    else:
        print(f"{Fore.YELLOW}Provide your AdventureWorks connection details:")
        db_type_in = input("DB Type (postgresql/mysql): ").strip().lower()
        db_type = DBType.POSTGRESQL if "post" in db_type_in else DBType.MYSQL
        
        host = input("Host [localhost]: ").strip() or "localhost"
        port = input(f"Port [{'5432' if db_type == DBType.POSTGRESQL else '3306'}]: ").strip()
        port = int(port) if port else (5432 if db_type == DBType.POSTGRESQL else 3306)
        
        database = input("Database Name: ").strip()
        username = input("Username: ").strip()
        password = input("Password: ").strip()

    config = DatabaseConfig(
        db_type=db_type,
        host=host,
        port=port,
        database=database,
        username=username,
        password=password
    )
    
    connector = DatabaseConnector(config)
    print(f"\n{Fore.WHITE}Connecting...")
    if not connector.connect():
        print(f"{Fore.RED}Failed to connect.")
        return

    # 2. Setup Pipeline
    print(f"{Fore.WHITE}Initializing Agents...")
    print(f"{Fore.WHITE}[1/4] Extracting Full Schema (can take 1-2 mins for AdventureWorks)...")
    extractor = SchemaExtractor(connector)
    schema_full = extractor.extract_full_schema()
    
    print(f"\n{Fore.WHITE}[2/4] Building Knowledge Graph...")
    kg = SchemaKnowledgeGraph()
    kg.build_from_schema(schema_full)
    
    print(f"{Fore.WHITE}[3/4] Initializing TableSelector (Generating Embeddings for {len(schema_full['tables'])} tables)...")
    selector = TableSelector(schema_full, mode="v2", kg=kg)
    
    print(f"{Fore.WHITE}[4/4] Connecting to LLM and Executor...")
    llm_client = LLMFactory.get_client(provider="ollama", model="gemma3:latest")
    executor = SQLExecutor(connector)

    # 3. Test Cases (Hard Mode)
    test_cases = [
        {
            "id": 1,
            "question": "Find all products in the 'Road Bikes' subcategory and their list prices.",
            "expected": ["production.product", "production.productsubcategory"]
        },
        {
            "id": 2,
            "question": "List top 5 customers from the 'Northwest' territory who have placed the most orders.",
            "expected": ["sales.customer", "sales.salesorderheader", "sales.salesterritory"]
        },
        {
            "id": 3,
            "question": "Show total sales amount and tax for each month in 2013.",
            "expected": ["sales.salesorderheader"]
        },
        {
            "id": 4,
            "question": "Which employees in the 'Research and Development' department have the 'Senior' job title?",
            "expected": ["humanresources.employee", "humanresources.department", "humanresources.employeedepartmenthistory"]
        },
        {
            "id": 5,
            "question": "List vendors from whom we have purchased products priced higher than 1000.",
            "expected": ["purchasing.vendor", "purchasing.purchaseorderdetail", "production.product"]
        },
        {
            "id": 6,
            "question": "Find the average list price of products that have 'Red' in their name.",
            "expected": ["production.product"]
        }
    ]

    print(f"\n{Fore.GREEN}Ready! Running {len(test_cases)} complex scenarios...\n")
    
    dialect = db_type.value
    for case in test_cases:
        qid = case["id"]
        question = case["question"]
        print(f"{Fore.YELLOW}[Case {qid}] {Fore.WHITE}{question}")
        
        start_time = time.time()
        try:
            # RETRIEVAL
            print(f"  {Fore.WHITE}Selecting tables...")
            selected = selector.select_tables(question, top_k=6)
            print(f"  {Fore.WHITE}Selected: {selected}")
            
            print(f"  {Fore.WHITE}Retrieving Steiner-Tree schema and paths...")
            retrieved = selector.get_retrieved_schema(question, top_k=6)
            schema_tables = retrieved.get("tables", {})
            print(f"  {Fore.WHITE}Total tables for prompt: {list(schema_tables.keys())}")
            
            # PROMPT BUILDING
            print(f"  {Fore.WHITE}Fetching smart context for tables...")
            table_defs = []
            
            # Junk columns to skip in samples to save space
            JUNK_COLS = {'rowguid', 'modifieddate', 'thumbnailphotofilename', 'thumbnailphoto'}

            for t_name, t_info in schema_tables.items():
                cols = [f"{c['name']} ({c['type']})" for c in t_info.get("columns", [])]
                
                # SMART SAMPLING: Only fetch data for tables the user actually mentioned
                # Intermediate tables (Steiner bridges) don't need data samples
                is_primary = any(t_name.lower().endswith(sel.lower().split('.')[-1]) for sel in selected)
                
                parts = t_name.split(".")
                sc = parts[0] if len(parts) > 1 else None
                tbl = parts[-1]
                
                sample_str = ""
                # Only sample if it's a primary table OR it's a small junction table
                if is_primary:
                    # Fetch columns but skip junk
                    all_cols = [c['name'] for c in t_info.get("columns", [])]
                    clean_cols = [c for c in all_cols if c.lower() not in JUNK_COLS]
                    
                    # Limit to top 8 meaningful columns if table is huge
                    sample_cols = clean_cols[:8]
                    
                    samples = extractor.get_table_samples_v2(tbl, sample_cols, schema=sc, limit=3)
                    if samples:
                        rows = [str(list(s.values())) for s in samples[:3]]
                        sample_str = "\n  Sample Data (First 3 rows):\n    " + "\n    ".join(rows)

                table_defs.append(f"Table: {t_name}\n  Columns: {', '.join(cols)}{sample_str}")

            schema_str = "\n\n".join(table_defs)
            join_hints = ""
            if retrieved.get("join_sql_hints"):
                join_hints = "\nJoin Path (Use these relationships!):\n" + "\n".join(retrieved["join_sql_hints"])

            print(f"  {Fore.WHITE}Building prompt context...")
            system_msg = (
                f"You are an expert {dialect} SQL architect. Output ONLY the raw SQL query. "
                "No explanations. No markdown formatting. Use the provided schema names exactly.\n\n"
                "CRITICAL RULES:\n"
                "1. Only use tables and columns defined in the provided schema.\n"
                f"2. Ensure the syntax is compatible with {dialect}.\n"
                "3. USE THE PROVIDED JOIN PATHS. Do not invent junction tables.\n"
                "4. If a question involves multiple schemas (Sales, Production), join them via the correct shared keys (like ProductID)."
            )
            user_prompt = f"### Schema:\n{schema_str}\n\n### Join instructions (Use these for relationships):\n{join_hints if join_hints else 'None provided.'}\n\n### Question:\n{question}\n\n### SQL Query:"
            
            # GENERATION
            print(f"  {Fore.WHITE}Calling LLM (Ollama gemma3)...")
            raw_sql = llm_client.generate(user_prompt, system_prompt=system_msg)
            print(f"  {Fore.WHITE}Received raw SQL (length: {len(raw_sql)})")
            
            # Basic clean
            sql = raw_sql.replace("```sql", "").replace("```", "").strip()
            sql = re.sub(r"^(ite|sql|query)[:\s\n]*", "", sql, flags=re.IGNORECASE).strip()

            print(f"  {Fore.WHITE}Executing SQL...")
            res = executor.execute(sql)
            
            elapsed = time.time() - start_time
            if res["success"]:
                print(f"  {Fore.GREEN}PASS {Fore.WHITE}({elapsed:.2f}s)")
                print(f"  Rows count: {len(res['data'])}")
            else:
                print(f"  {Fore.RED}FAIL {Fore.WHITE}({elapsed:.2f}s)")
                print(f"  Error: {res['error']}")
                print(f"  Generated SQL:\n  {sql.replace('\n', '\n  ')}")

        except Exception as e:
            print(f"  {Fore.RED}System Error: {e}")
        
        print("-" * 40)

if __name__ == "__main__":
    run_eval()
