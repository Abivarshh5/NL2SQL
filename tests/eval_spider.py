import os
import sys
import json
import time
import csv
import random
from pathlib import Path

# Add root folder to sys.path
sys.path.append(str(Path(__file__).resolve().parents[1]))

from backend.db.config import DatabaseConfig, DBType
from backend.engine.query_context import QueryContext
from backend.agents.llm_client import LLMFactory

def run_evaluation(num_questions=30, strategy="baseline"):
    # Ensure correct path to spider dev.json
    dev_json_path = Path("data/spider/dev.json")
    if not dev_json_path.exists():
        print(f"Error: {dev_json_path} not found.")
        return

    with open(dev_json_path, encoding="utf-8") as f:
        data = json.load(f)

    # Pick random questions
    random.seed(42)  # For reproducibility
    sample_data = random.sample(data, min(num_questions, len(data)))
    
    # Group by database so we don't re-initialize the QueryContext for every single question!
    # Initializing QueryContext (extracting schema + building V2 embeddings) is expensive.
    db_groups = {}
    for item in sample_data:
        db_groups.setdefault(item["db_id"], []).append(item)

    results = []
    correct = 0
    total_time = 0.0
    question_counter = 1

    print(f"🚀 Starting Spider Evaluation ({len(sample_data)} questions across {len(db_groups)} databases). Strategy: {strategy}...\n")

    for db_id, questions in db_groups.items():
        db_path = Path(f"data/spider/database/{db_id}/{db_id}.sqlite").resolve()
        
        if not db_path.exists():
            print(f"⚠️ Warning: DB not found at {db_path}. Skipping.")
            continue
            
        print(f"\n--- Initializing Database: {db_id} ---")
        
        # Initialize Context specifically for this SQLite database
        config = DatabaseConfig(
            db_type=DBType.SQLITE,
            database=str(db_path)
        )
        ctx = QueryContext(config, auto_limit=False)
        # Use llama.cpp instead of Ollama
        ctx.llm_client = LLMFactory.get_client(provider="llama_cpp")
        ctx.initialize()
        
        for item in questions:
            question = item["question"]
            gold_sql = item["query"]
            
            start = time.time()
            # Generate the SQL!
            response = ctx.answer_query(question, strategy=strategy)
            took = time.time() - start
            total_time += took

            pred_sql = response.get("sql") or ""
            pred_sql = pred_sql.strip()

            # Execution-based evaluation (Spider EX Metric)
            is_correct = False
            try:
                # 1. Get Predicted Results
                pred_res = response.get("results")
                pred_vals = []
                if pred_res:
                    pred_vals = [tuple(row.values()) for row in pred_res]

                # 2. Get Gold Results
                gold_res = ctx.connector.execute_query(gold_sql)
                gold_vals = []
                if gold_res:
                    gold_vals = [tuple(row.values()) for row in gold_res]

                # 3. Compare sets (ignoring row order for simplicity unless ORDER BY is strict, but set is safer)
                is_correct = set(pred_vals) == set(gold_vals) if (pred_vals or gold_vals) else False
                
                # If both returned [], we might assume it's correct contextually, but usually Spider gold qs return data
                if not pred_vals and not gold_vals:
                    is_correct = True
                    
            except Exception as e:
                is_correct = False

            if is_correct:
                correct += 1
                status = "✓"
            else:
                status = "✗"

            result_row = {
                "no": question_counter,
                "question": question,
                "gold_sql": gold_sql,
                "pred_sql": pred_sql,
                "correct": is_correct,
                "time_sec": round(took, 2),
                "db_id": db_id,
                "error": response.get("error", "")
            }
            results.append(result_row)

            print(f"{question_counter:2d}. {status}  {question[:65]:65}  ({took:.1f}s)")
            question_counter += 1
            
            # Save results INCERMENTALLY so we don't lose data on Ctrl+C
            Path("results").mkdir(exist_ok=True)
            out_file = f"results/spider_results_{strategy}.csv"
            file_exists = os.path.isfile(out_file)
            with open(out_file, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=result_row.keys())
                if not file_exists or question_counter == 2:  # first row of the run
                    writer.writeheader()
                writer.writerow(result_row)

    accuracy = (correct / len(results)) * 100 if results else 0
    avg_time = total_time / len(results) if results else 0

    print("\n" + "="*60)
    print(f"SPIDER EVALUATION COMPLETE [{strategy}]")
    print(f"Execution Accuracy : {accuracy:.1f}%")
    print(f"Average Time       : {avg_time:.1f} seconds")
    print(f"Results saved to   : {out_file}")
    print("="*60)

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", type=str, default="baseline", choices=["baseline", "valuerag", "graphrag"])
    parser.add_argument("--num", type=int, default=30)
    args = parser.parse_args()
    
    run_evaluation(num_questions=args.num, strategy=args.strategy)
