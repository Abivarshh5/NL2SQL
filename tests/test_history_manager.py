import sys
import os
import shutil

# Add backend directory to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from backend.session_history import SessionHistoryManager

def test_history_manager():
    db_path = "test_session_history.db"
    
    # Clean up from previous runs if any
    if os.path.exists(db_path):
        os.remove(db_path)
    
    manager = SessionHistoryManager(db_path=db_path)
    
    # 1. Initialize
    print("Testing initialization...")
    manager.initialize()
    if os.path.exists(db_path):
        print("✓ Database file created.")
    else:
        print("✗ Database file NOT created.")
        return

    # 2. Save interactions
    print("\nTesting save_interaction...")
    session_id = "test_user_123"
    interactions = [
        ("Show total sales by year", "SELECT SUM(TotalDue), YEAR(OrderDate) FROM Sales.SalesOrderHeader GROUP BY YEAR(OrderDate)", "5 rows returned"),
        ("Filter for 2011", "SELECT SUM(TotalDue) FROM Sales.SalesOrderHeader WHERE YEAR(OrderDate) = 2011", "1 row returned"),
        ("Get top 5 customers", "SELECT TOP 5 CustomerID FROM Sales.Customer", "5 rows returned")
    ]
    
    for query, sql, summary in interactions:
        manager.save_interaction(session_id, query, sql, summary)
    print("✓ Saved 3 interactions.")

    # 3. Retrieve recent history
    print("\nTesting get_recent_history (limit 2)...")
    history = manager.get_recent_history(session_id, limit=2)
    if len(history) == 2:
        print(f"✓ Retrieved {len(history)} records.")
        # Check order: oldest first in the return list (chronological)
        # Expected: "Filter for 2011" then "Get top 5 customers"
        if history[0]["user_query"] == "Filter for 2011" and history[1]["user_query"] == "Get top 5 customers":
            print("✓ Chronological order verified.")
        else:
            print(f"✗ Unexpected order: {[h['user_query'] for h in history]}")
    else:
        print(f"✗ Expected 2 records, got {len(history)}.")

    # 4. Build context prompt
    print("\nTesting build_context_prompt...")
    prompt = manager.build_context_prompt(session_id, limit=2)
    print("Generated Prompt:\n---")
    print(prompt)
    print("---\n")
    if "Previous queries:" in prompt and "Filter for 2011" in prompt:
        print("✓ Prompt content verified.")
    else:
        print("✗ Prompt content missing expected text.")

    # 5. Clear session
    print("\nTesting clear_session...")
    manager.clear_session(session_id)
    history_after_clear = manager.get_recent_history(session_id)
    if len(history_after_clear) == 0:
        print("✓ Session cleared successfully.")
    else:
        print(f"✗ Session NOT cleared (count: {len(history_after_clear)}).")

    # Final cleanup
    if os.path.exists(db_path):
        os.remove(db_path)
    print("\nTests completed.")

if __name__ == "__main__":
    test_history_manager()
