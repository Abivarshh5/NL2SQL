"""FK validation utilities for schema sanity checks."""

from typing import List


def validate_foreign_keys(schema_data: dict) -> List[str]:
    """Validate FK relationships and return a list of issues (if any)."""
    issues = []
    tables = schema_data.get("tables", {})
    for fk in schema_data.get("foreign_keys", []):
        src = fk.get("source_table")
        tgt = fk.get("target_table")
        if src not in tables:
            issues.append(f"FK source table missing: {src}")
        if tgt not in tables:
            issues.append(f"FK target table missing: {tgt}")
    return issues
