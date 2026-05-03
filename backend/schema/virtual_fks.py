"""Virtual foreign key definitions for legacy databases without native FKs."""

from typing import List, Dict


def get_virtual_fks(db_name: str) -> List[Dict]:
    """Return additional FK relationships for a given database.

    Args:
        db_name: Database name or identifier

    Returns:
        List of FK dicts matching SchemaExtractor.get_foreign_keys format
    """
    if not db_name:
        return []

    # Stripe uses native FK constraints; no virtual FKs needed.
    if "stripe" in db_name.lower():
        return []

    return []
