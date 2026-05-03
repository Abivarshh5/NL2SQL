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
        """Get list of all non-system schemas, filtered by config database."""
        try:
            raw_schemas = self.inspector.get_schema_names()
            print(f"[DEBUG] Raw schemas found in DB: {raw_schemas}")
        except Exception as e:
            print(f"[ERROR] Could not fetch schema names: {e}")
            return [None]
        
        # Determine target database name from connector config
        target_db = self.connector.config.database
        db_type = self.connector.config.db_type.value
        
        # Filter logic
        filtered = []
        system_schemas = ['information_schema', 'pg_catalog', 'performance_schema', 'mysql', 'sys']
        
        for s in raw_schemas:
            if s.lower() in system_schemas:
                continue
            
            if db_type == 'mysql' and target_db:
                # In MySQL, schemas ARE databases. Filter to the one we connected to.
                if s.lower() == target_db.lower():
                    filtered.append(s)
            elif db_type == 'postgresql':
                # In PostgreSQL, schemas are namespaces within a database.
                # We usually want 'public' and any other custom user schemas.
                # We already excluded system schemas above.
                filtered.append(s)
            else:
                # Default for SQLite (returns ['main']) or others
                filtered.append(s)
                
        # Fallback: If filtering resulted in nothing (unusual), return all non-system schemas
        if not filtered:
            filtered = [s for s in raw_schemas if s.lower() not in system_schemas]
            
        print(f"[DEBUG] Filtered schemas to process: {filtered}")
        return filtered if filtered else [None]

    def get_all_tables(self, schema: str = None) -> list:
        """Get list of all table names for a schema."""
        try:
            return self.inspector.get_table_names(schema=schema)
        except Exception as e:
            print(f"[ERROR] Could not fetch tables for schema '{schema}': {e}")
            return []

    def get_columns(self, table_name: str, schema: str = None) -> list:
        """Get column details for a specific table."""
        try:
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
        except Exception as e:
            print(f"[ERROR] Could not fetch columns for {schema}.{table_name}: {e}")
            return []

    def get_primary_keys(self, table_name: str, schema: str = None) -> list:
        """Get primary key columns for a table."""
        try:
            pk = self.inspector.get_pk_constraint(table_name, schema=schema)
            return pk.get("constrained_columns", [])
        except Exception as e:
            return []

    def get_foreign_keys(self, table_name: str, schema: str = None) -> list:
        """Get foreign key relationships."""
        try:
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
        except Exception as e:
            return []

    def get_table_samples(self, table_name: str, schema: str = None, limit: int = 3) -> list:
        """Fetch sample rows for a table. Limits columns to avoid prompt blowup."""
        try:
            # We first fetch column names to limit the SELECT
            # This is safer than SELECT * for massive tables
            full_table_path = f'"{schema}"."{table_name}"' if schema else f'"{table_name}"'
            
            # Get just the first 5 columns to keep prompt length sane
            cols = self.get_columns(table_name, schema=schema)
            if not cols:
                return []
            
            subset_cols = [f'"{c["name"]}"' for c in cols[:5]]
            col_trigger = ", ".join(subset_cols)
            
            query = f"SELECT {col_trigger} FROM {full_table_path} LIMIT {limit}"
            results = self.connector.execute_query(query)
            return results
        except Exception as e:
            print(f"[ERROR] Could not fetch samples for {table_name}: {e}")
            return []

    def get_table_samples_v2(self, table_name: str, columns: list, schema: str = None, limit: int = 3) -> list:
        """Fetch sample rows for specific columns only. Much faster and smaller."""
        try:
            full_table_path = f'"{schema}"."{table_name}"' if schema else f'"{table_name}"'
            col_string = ", ".join([f'"{c}"' for c in columns])
            
            query = f"SELECT {col_string} FROM {full_table_path} LIMIT {limit}"
            return self.connector.execute_query(query)
        except Exception as e:
            print(f"[ERROR] Could not fetch v2 samples for {table_name}: {e}")
            return []

    def extract_full_schema(self) -> dict:
        """
        Extract complete schema metadata across all schemas.
        """
        schema_data = {"tables": {}, "foreign_keys": []}
        schemas = self.get_all_schemas()
        
        print(f"Extraction starting for schemas: {schemas}")

        for schema_name in schemas:
            tables = self.get_all_tables(schema_name)
            print(f"Schema '{schema_name}': Found {len(tables)} tables.")
            
            for table_name in tables:
                # Store table names intelligently based on database type:
                # - SQLite: Strip 'main' prefix (internal detail, not needed in queries)
                # - MySQL: No prefix needed (already connected to specific database)
                # - PostgreSQL: Keep schema prefix for clarity (e.g., 'public.tablename')
                
                db_type = self.connector.config.db_type.value
                if db_type == 'sqlite' and schema_name == 'main':
                    # SQLite: 'main' is internal, just use table name
                    full_table_name = table_name
                elif db_type == 'mysql':
                    # MySQL: No schema prefix needed (already in the database)
                    full_table_name = table_name
                else:
                    # PostgreSQL or others: Keep schema prefix for disambiguation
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
                # Map source/target tables to full names in FK list using same logic as above
                db_type = self.connector.config.db_type.value
                for fk in fks:
                    # Apply same database-aware naming as main table storage
                    if db_type == 'sqlite' and fk['source_schema'] == 'main':
                        fk["source_table"] = fk['source_table']
                    elif db_type == 'mysql':
                        fk["source_table"] = fk['source_table']
                    else:
                        fk["source_table"] = f"{fk['source_schema']}.{fk['source_table']}" if fk['source_schema'] else fk['source_table']
                    
                    if db_type == 'sqlite' and fk['target_schema'] == 'main':
                        fk["target_table"] = fk['target_table']
                    elif db_type == 'mysql':
                        fk["target_table"] = fk['target_table']
                    else:
                        fk["target_table"] = f"{fk['target_schema']}.{fk['target_table']}" if fk['target_schema'] else fk['target_table']
                    schema_data["foreign_keys"].append(fk)

        print(f"\nFinal Extraction Report:")
        print(f"Total tables extracted: {len(schema_data['tables'])}")
        print(f"Total foreign keys found: {len(schema_data['foreign_keys'])}")
        
        # Optional virtual FK merge (legacy DBs without native constraints)
        try:
            from backend.schema.virtual_fks import get_virtual_fks
            db_name = self.connector.config.database or ""
            virtual_fks = get_virtual_fks(db_name)
            if virtual_fks:
                schema_data["foreign_keys"].extend(virtual_fks)
                print(f"Virtual foreign keys merged: {len(virtual_fks)}")
        except Exception:
            pass

        return schema_data
