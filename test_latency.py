#!/usr/bin/env python3
"""Test latency improvements with system prompt caching."""

import time
import sys
sys.path.insert(0, "backend")

from agents.llm_client import LLMFactory

# Your system prompt
SYSTEM_PROMPT = """You are an expert SQL generator. Your only task is to write the simplest possible correct SELECT query.

Core rules you MUST strictly follow:
1. Use ONLY the tables and columns explicitly provided in the schema.
2. ONLY include tables in FROM/JOIN that are STRICTLY NECESSARY.
3. Prefer minimal queries - avoid unnecessary JOINs, subqueries, CTEs, window functions.
4. Use exact table/column names as given in schema (case-sensitive)."""

TEST_QUERIES = [
    "SELECT count(*) FROM customers",
    "SELECT id, name FROM users WHERE active = true",
    "SELECT * FROM orders ORDER BY created_at DESC LIMIT 10",
]

def test_without_warmup():
    """Baseline: system prompt sent every request."""
    print("\n=== WITHOUT INIT OPTIMIZATION ===")
    client = LLMFactory.get_client(
        provider="llama_cpp",
        enable_warmup=False,
        # Don't set system_prompt in __init__
    )
    
    times = []
    for i, query in enumerate(TEST_QUERIES):
        t0 = time.time()
        try:
            response = client.generate(query, system_prompt=SYSTEM_PROMPT)
            elapsed = time.time() - t0
            times.append(elapsed)
            print(f"Query {i+1}: {elapsed:.3f}s")
        except Exception as e:
            print(f"Query {i+1}: Error - {e}")
    
    if times:
        print(f"Avg time: {sum(times)/len(times):.3f}s")
    return times

def test_with_init_caching():
    """Optimized: system prompt loaded during init."""
    print("\n=== WITH INIT OPTIMIZATION ===")
    client = LLMFactory.get_client(
        provider="llama_cpp",
        system_prompt=SYSTEM_PROMPT,
        enable_warmup=True,  # Warm-up first inference
    )
    
    times = []
    for i, query in enumerate(TEST_QUERIES):
        t0 = time.time()
        try:
            response = client.generate(query)  # No system_prompt needed!
            elapsed = time.time() - t0
            times.append(elapsed)
            print(f"Query {i+1}: {elapsed:.3f}s")
        except Exception as e:
            print(f"Query {i+1}: Error - {e}")
    
    if times:
        print(f"Avg time: {sum(times)/len(times):.3f}s")
    return times

if __name__ == "__main__":
    print("Latency Test: System Prompt Caching")
    print(f"Test queries: {len(TEST_QUERIES)}")
    
    # Uncomment to test:
    # times1 = test_without_warmup()
    times2 = test_with_init_caching()
    
    # If you run both, compare:
    # if times1 and times2:
    #     improvement = (sum(times1) - sum(times2)) / sum(times1) * 100
    #     print(f"\n=== COMPARISON ===")
    #     print(f"Improvement: {improvement:.1f}%")
