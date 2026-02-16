# backend/schema/extractor.py

from sqlalchemy import inspect
from backend.db.connector import DatabaseConnector

class SchemaExtractor:
    """
    Extracts complete schema metadata from any
    connected relational database at runtime.
    Supports multi-schema databases (PostgreSQL).
    """

    def __init__(self, connector: DatabaseConnector):
        self.connector = connector
        self.inspector = connector.get_inspector()

    def get_all_schemas(self) -> list:
        """Get list of all non-system schemas."""
        schemas = self.inspector.get_schema_names()
        # Filter out system schemas for PostgreSQL
        system_schemas = ['information_schema', 'pg_catalog']
        return [s for s in schemas if s not in system_schemas]

    def get_all_tables(self, schema: str = None) -> list:
        """Get list of all table names for a schema."""
        return self.inspector.get_table_names(schema=schema)

    def get_columns(self, table_name: str, schema: str = None) -> list:
        """Get column details for a specific table."""
        columns = self.inspector.get_columns(table_name, schema=schema)
        return [
            {
                "name": col["name"],
                "type": str(col["type"]),
                "nullable": col.get("nullable", True),
                "primary_key": False
            }
            for col in columns
        ]

    def get_primary_keys(self, table_name: str, schema: str = None) -> list:
        """Get primary key columns for a table."""
        pk = self.inspector.get_pk_constraint(table_name, schema=schema)
        return pk.get("constrained_columns", [])

    def get_foreign_keys(self, table_name: str, schema: str = None) -> list:
        """Get foreign key relationships."""
        fks = self.inspector.get_foreign_keys(table_name, schema=schema)
        return [
            {
                "source_schema": schema,
                "source_table": table_name,
                "source_columns": fk["constrained_columns"],
                "target_schema": fk.get("referred_schema", schema),
                "target_table": fk["referred_table"],
                "target_columns": fk["referred_columns"],
            }
            for fk in fks
        ]

    def extract_full_schema(self) -> dict:
        """
        Extract complete schema metadata across all schemas.
        """
        schema_data = {"tables": {}, "foreign_keys": []}
        schemas = self.get_all_schemas()
        
        print(f"Found schemas: {schemas}")

        for schema_name in schemas:
            tables = self.get_all_tables(schema_name)
            print(f"Schema '{schema_name}': Found {len(tables)} tables.")
            
            for table_name in tables:
                # Store table as 'schema.table' for uniqueness
                full_table_name = f"{schema_name}.{table_name}" if schema_name else table_name
                
                columns = self.get_columns(table_name, schema_name)
                pk_columns = self.get_primary_keys(table_name, schema_name)

                for col in columns:
                    if col["name"] in pk_columns:
                        col["primary_key"] = True

                schema_data["tables"][full_table_name] = {
                    "columns": columns,
                    "primary_keys": pk_columns,
                    "schema": schema_name
                }

                fks = self.get_foreign_keys(table_name, schema_name)
                # Map source/target tables to full names in FK list
                for fk in fks:
                    fk["source_table"] = f"{fk['source_schema']}.{fk['source_table']}" if fk['source_schema'] else fk['source_table']
                    fk["target_table"] = f"{fk['target_schema']}.{fk['target_table']}" if fk['target_schema'] else fk['target_table']
                    schema_data["foreign_keys"].append(fk)

        print(f"\nFinal Extraction Report:")
        print(f"Total tables extracted: {len(schema_data['tables'])}")
        print(f"Total foreign keys found: {len(schema_data['foreign_keys'])}")
        
        return schema_data
