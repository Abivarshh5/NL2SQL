#!/usr/bin/env python3
"""Test the table expansion fix for preventing schema hallucination."""

import sys
import json
import logging
from pathlib import Path

# Setup paths
sys.path.insert(0, str(Path(__file__).parent / "backend"))

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

from engine.query_context import QueryContext
from db.config import DatabaseConfig, DBType

def test_table_expansion():
    """Test that city table is auto-expanded when 'New York' is in question."""
    
    # Initialize database config for Sakila
    logger.info("=" * 60)
    logger.info("Testing Table Expansion with Sakila Database")
    logger.info("=" * 60)
    
    # Create config for Sakila (MySQL)
    config = DatabaseConfig(
        db_type=DBType.MYSQL,
        database="sakila",
        host="localhost",
        port=3306,
        username="root",
        password="root"
    )
    
    # Create QueryContext
    logger.info("\n1. Initializing QueryContext for Sakila...")
    ctx = QueryContext(config)
    try:
        ctx.initialize()
        logger.info("✓ QueryContext initialized")
    except Exception as e:
        logger.error(f"Failed to initialize: {e}")
        logger.info("Make sure MySQL with Sakila database is running.")
        return False
    
    # Test query that should trigger table expansion
    question = "Show me films rented by customers from New York"
    logger.info(f"\n2. Testing question: '{question}'")
    
    # Step 1: Table selection (what tables does TableSelector pick?)
    logger.info("\n3. Running table selection...")
    selected_tables = ctx.table_selector.select_tables(question)
    logger.info(f"   TableSelector picked: {selected_tables}")
    
    # Step 2: Table expansion (does it add city table?)
    logger.info("\n4. Running table expansion...")
    expanded_tables = ctx._expand_tables_with_fk_targets(selected_tables, question)
    logger.info(f"   After expansion: {expanded_tables}")
    
    # Check if city was added
    if "city" in [t.lower() for t in expanded_tables]:
        logger.info("   ✓ SUCCESS: city table was auto-expanded!")
    else:
        logger.warning("   ✗ FAIL: city table was NOT added. Check FK detection.")
        return False
    
    # Step 3: Check the prompt (does it show city join hints?)
    logger.info("\n5. Checking prompt generation...")
    prompt = ctx._build_prompt(question, expanded_tables, "baseline")
    
    # Look for city relation in prompt
    if "city" in prompt.lower() and "join" in prompt.lower():
        logger.info("   ✓ SUCCESS: Prompt includes city table and join hints!")
        # Show the relevant join section
        if "Join hints" in prompt:
            join_section = prompt.split("Join hints")[1].split("Data samples")[0]
            logger.info(f"   Join section preview:\n{join_section[:200]}...")
    else:
        logger.warning("   ✗ FAIL: Prompt does not show city table joins clearly")
        return False
    
    # Step 4: Generate SQL (does LLM respect the FK hints?)
    logger.info("\n6. Generating SQL query...")
    logger.info("   (This uses the LLM, so inference takes 10-45 seconds...)")
    
    result = ctx.answer_query(question, strategy="baseline")
    
    if result.get("error"):
        logger.error(f"   ✗ Query execution failed: {result['error']}")
        return False
    
    sql = result.get("query", "")
    logger.info(f"\n7. Generated SQL:\n{sql}\n")
    
    # Check if SQL has proper city join (not hallucinated address.city)
    if "address.city" in sql.lower():
        logger.error("   ✗ FAIL: LLM still hallucinating address.city column!")
        return False
    
    if "join city" in sql.lower() or "join `city`" in sql.lower() or "join `sakila`.`city`" in sql.lower():
        logger.info("   ✓ SUCCESS: SQL correctly joins city table!")
    else:
        logger.warning("   ! WARNING: SQL may not have city join - verify manually")
    
    # Step 5: Execute SQL and check results
    logger.info("\n8. Executing SQL query...")
    if result.get("results"):
        logger.info(f"   ✓ Query executed successfully!")
        logger.info(f"   Rows returned: {len(result['results'])}")
        if result['results']:
            logger.info(f"   Sample result: {result['results'][0]}")
    else:
        logger.warning("   ! No results returned (may be expected)")
    
    logger.info("\n" + "=" * 60)
    logger.info("Testing Complete!")
    logger.info("=" * 60)
    return True

if __name__ == "__main__":
    success = test_table_expansion()
    sys.exit(0 if success else 1)
