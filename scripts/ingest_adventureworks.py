import os
import re
import pandas as pd
from sqlalchemy import create_engine, text
from pathlib import Path

# AdventureWorks CSVs are tab-separated and have no headers.
# We parse the column names from instawdb.sql.

def parse_schema(sql_file):
    with open(sql_file, 'r', encoding='utf-8-sig', errors='ignore') as f:
        content = f.read()

    # Regex to find CREATE TABLE [schema].[table] ( ... )
    table_pattern = re.compile(r'CREATE TABLE \[(\w+)\]\.\[(\w+)\]\s*\((.*?)\)\s*ON', re.DOTALL | re.IGNORECASE)
    
    # Also handle [dbo] or no schema if any
    table_pattern_dbo = re.compile(r'CREATE TABLE \[dbo\]\.\[(\w+)\]\s*\((.*?)\)\s*ON', re.DOTALL | re.IGNORECASE)

    tables = {}

    for match in table_pattern.finditer(content):
        schema, table_name, body = match.groups()
        # Find columns: [ColName] [Type] ...
        col_pattern = re.compile(r'^\s*\[([\w\s]+)\]', re.MULTILINE)
        columns = col_pattern.findall(body)
        tables[table_name] = [c.strip() for c in columns if c.lower() not in ('constraint', 'foreign', 'primary', 'check')]

    for match in table_pattern_dbo.finditer(content):
        table_name, body = match.groups()
        col_pattern = re.compile(r'^\s*\[([\w\s]+)\]', re.MULTILINE)
        columns = col_pattern.findall(body)
        tables[table_name] = [c.strip() for c in columns if c.lower() not in ('constraint', 'foreign', 'primary', 'check')]

    return tables

def ingest(db_url, data_dir, schema_dict):
    engine = create_engine(db_url)
    data_path = Path(data_dir)
    
    processed_count = 0
    for table_name, columns in schema_dict.items():
        csv_file = data_path / f"{table_name}.csv"
        if not csv_file.exists():
            print(f"Skipping {table_name}: {csv_file} not found")
            continue

        print(f"Ingesting {table_name}...")
        try:
            # Note: Tab separated, no header, use names from schema
            # Some files might have more/fewer columns if regex missed something or if data differs.
            # We'll try to match them.
            df = pd.read_csv(csv_file, sep='\t', header=None, names=columns, encoding='utf-8', on_bad_lines='skip', low_memory=False)
            
            # Write to 'public' schema, replace if exists
            df.to_sql(table_name.lower(), engine, if_exists='replace', index=False)
            processed_count += 1
        except Exception as e:
            print(f"Failed to ingest {table_name}: {e}")

    print(f"Total tables ingested: {processed_count}")

if __name__ == "__main__":
    # Prompt for connection details
    print("Welcome to AdventureWorks PostgreSQL Ingestor")
    db_name = input("Database name: ").strip()
    user = input("Username: ").strip()
    password = input("Password: ").strip()
    host = input("Host (default: localhost): ").strip() or "localhost"
    port = input("Port (default: 5432): ").strip() or "5432"

    db_url = f"postgresql://{user}:{password}@{host}:{port}/{db_name}"
    
    data_dir = r"data/adventureworks"
    sql_file = os.path.join(data_dir, "instawdb.sql")

    print("Parsing schema...")
    tables_metadata = parse_schema(sql_file)
    print(f"Found {len(tables_metadata)} table definitions in SQL script.")

    print("Starting ingestion...")
    ingest(db_url, data_dir, tables_metadata)
    print("Done!")
