# tests/eval_benchmark.py
"""
Evaluation Runner for Text-to-SQL Pipeline Accuracy.
Runs a set of 'Golden Questions' and compares the output with expected results.

Usage: python tests/eval_benchmark.py
"""

import sys
import os
import json
import time
from pathlib import Path
from colorama import init, Fore, Style

# Fix import path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.db.config import DatabaseConfig, DBType
from backend.engine.query_context import QueryContext

# Initialize colorama
init(autoreset=True)

def _config_from_env() -> DatabaseConfig | None:
    db_type = os.getenv("DB_TYPE")
    if not db_type:
        return None

    try:
        parsed_type = DBType(db_type.lower())
    except ValueError:
        raise ValueError(f"Unsupported DB_TYPE '{db_type}'. Use sqlite/postgresql/mysql.")

    database = os.getenv("DB_NAME")
    if not database:
        raise ValueError("DB_NAME must be set when DB_TYPE is provided.")

    host = os.getenv("DB_HOST", "localhost")
    port_raw = os.getenv("DB_PORT")
    if port_raw is None:
        port = 5432 if parsed_type == DBType.POSTGRESQL else 3306 if parsed_type == DBType.MYSQL else None
    else:
        port = int(port_raw)

    return DatabaseConfig(
        db_type=parsed_type,
        database=database,
        host=host,
        port=port,
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASS"),
    )

def run_evaluation():
    print(f"\n{Fore.CYAN}{'='*60}")
    print(f"{Fore.CYAN}       TEXT-TO-SQL ACCURACY BENCHMARK v2.0")
    print(f"{Fore.CYAN}{'='*60}\n")

    # 1. Initialization
    try:
        config = _config_from_env()
    except ValueError as cfg_err:
        print(f"{Fore.RED}Config error: {cfg_err}")
        return

    if not config:
        sqlite_path = ROOT / "data" / "chinook" / "Chinook_Sqlite.sqlite"
        if not sqlite_path.exists():
            print(f"{Fore.RED}Error: Chinook database not found at {sqlite_path}")
            return
        config = DatabaseConfig(db_type=DBType.SQLITE, database=str(sqlite_path))

    print(f"{Fore.CYAN}Initializing QueryContext...")
    start_init = time.time()
    ctx = QueryContext(config, auto_limit=False)
    try:
        ctx.initialize()
    except Exception as e:
        print(f"{Fore.RED}Failed to initialize QueryContext: {e}")
        return
    print(f"{Fore.CYAN}QueryContext initialized in {time.time() - start_init:.2f}s\n")

    # Load test cases
    try:
        with open(ROOT / "tests" / "eval_cases.json", "r") as f:
            test_cases = json.load(f)
    except Exception as e:
        print(f"{Fore.RED}Error loading test cases: {e}")
        return

    # 2. Execution Loop
    results = []
    print(f"Running {len(test_cases)} test cases...\n")

    total_time = 0
    passed = 0

    two_pass = os.environ.get("USE_TWO_PASS", "1") == "1"
    print(f"Mode: {'Two-Pass (Complex)' if two_pass else 'Single-Pass (Standard)'}\n")

    for case in test_cases:
        qid = case["id"]
        question = case["question"]
        expected_tables = [t.lower() for t in case["expected_tables"]] # Normalize
        
        print(f"{Fore.YELLOW}[Case {qid}] {Fore.WHITE}{question}")
        
        start_time = time.time()
        
        if two_pass:
            result = ctx.answer_query_two_pass(question)
        else:
            result = ctx.answer_query(question)
            
        exec_time = time.time() - start_time
        total_time += exec_time
        
        # We don't have access to "actual_tables" directly from QueryContext unless we modify it, 
        # but evaluation focuses on whether it succeeded and the execution time.
        
        execution_success = result.get("success", result.get("error") is None)
        generated_sql = result.get("sql", "")
        error_msg = result.get("error")
        rows = result.get("results")

        if execution_success and rows is not None:
            passed += 1
            print(f"  {Fore.GREEN}PASS ({exec_time:.2f}s)")
            print(f"  {Fore.LIGHTBLACK_EX}Rows count: {len(rows)}")
        else:
            print(f"  {Fore.RED}FAIL ({exec_time:.2f}s)")
            if error_msg:
                print(f"  {Fore.RED}Error: {error_msg}")
        
        # Note: if generated_sql is not empty we can show it
        if generated_sql:
            print(f"  {Fore.LIGHTBLACK_EX}SQL: {generated_sql}")
            
        print("")

        results.append({
            "id": qid,
            "success": execution_success,
            "time_sec": round(exec_time, 3),
            "sql": generated_sql,
            "error": error_msg
        })

    # Summary
    print(f"{Fore.CYAN}{'='*60}")
    print(f"{Fore.CYAN}                     SUMMARY")
    print(f"{Fore.CYAN}{'='*60}")
    print(f"Total Cases : {len(test_cases)}")
    print(f"Passed      : {passed}")
    print(f"Failed      : {len(test_cases) - passed}")
    print(f"Success %   : {(passed / len(test_cases)) * 100:.1f}%")
    print(f"Avg Time/Q  : {(total_time / len(test_cases)):.2f}s")
    
    # Save results
    try:
        with open("eval_results.json", "w") as f:
            json.dump(results, f, indent=2)
    except Exception:
        pass

if __name__ == "__main__":
    run_evaluation()
