# backend/schema/extractor.py

from sqlalchemy import inspect
from backend.db.connector import DatabaseConnector

class SchemaExtractor:
    """
    Extracts complete schema metadata from any
    connected relational database at runtime.
    """

    def __init__(self, connector: DatabaseConnector):
        self.connector = connector
        self.inspector = connector.get_inspector()

    def get_all_tables(self) -> list:
        """Get list of all table names."""
        return self.inspector.get_table_names()

    def get_columns(self, table_name: str) -> list:
        """Get column details for a specific table."""
        columns = self.inspector.get_columns(table_name)
        return [
            {
                "name": col["name"],
                "type": str(col["type"]),
                "nullable": col.get("nullable", True),
                "primary_key": False  # will be updated below
            }
            for col in columns
        ]

    def get_primary_keys(self, table_name: str) -> list:
        """Get primary key columns for a table."""
        pk = self.inspector.get_pk_constraint(table_name)
        return pk.get("constrained_columns", [])

    def get_foreign_keys(self, table_name: str) -> list:
        """
        Get foreign key relationships.
        THIS IS THE CRITICAL DATA FOR YOUR KNOWLEDGE GRAPH.
        """
        fks = self.inspector.get_foreign_keys(table_name)
        return [
            {
                "source_table": table_name,
                "source_columns": fk["constrained_columns"],
                "target_table": fk["referred_table"],
                "target_columns": fk["referred_columns"],
            }
            for fk in fks
        ]

    def extract_full_schema(self) -> dict:
        """
        Extract complete schema metadata as a structured dict.
        This is the INPUT to your Knowledge Graph builder.
        """
        schema = {"tables": {}, "foreign_keys": []}

        for table_name in self.get_all_tables():
            columns = self.get_columns(table_name)
            pk_columns = self.get_primary_keys(table_name)

            # mark primary keys
            for col in columns:
                if col["name"] in pk_columns:
                    col["primary_key"] = True

            schema["tables"][table_name] = {
                "columns": columns,
                "primary_keys": pk_columns
            }

            # collect all foreign keys
            fks = self.get_foreign_keys(table_name)
            schema["foreign_keys"].extend(fks)

        return schema