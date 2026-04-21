import sqlite3
import re

db_path = r'c:\Users\avant\Desktop\text-to-sql\data\stripe\stripe.sqlite'
db_good_path = r'c:\Users\avant\Desktop\text-to-sql\data\stripe\stripe_good.sqlite'

def sanitize_db(path):
    print(f"Sanitizing {path}...")
    conn = sqlite3.connect(path)
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [r[0] for r in cursor.fetchall()]

    renamed_count = 0
    for table in tables:
        cursor.execute(f"PRAGMA table_info('{table}')")
        columns = cursor.fetchall()
        for col in columns:
            old_col = col[1]
            
            # Replace spaces and special chars (excluding underscores)
            new_col = re.sub(r'[^a-zA-Z0-9_]', '_', old_col)
            # remove trailing/leading underscores and collapse multiple
            new_col = re.sub(r'_+', '_', new_col).strip('_')
            
            if old_col != new_col:
                print(f"Renaming '{table}'.'{old_col}' -> '{new_col}'")
                try:
                    cursor.execute(f'ALTER TABLE "{table}" RENAME COLUMN "{old_col}" TO "{new_col}"')
                    renamed_count += 1
                except Exception as e:
                    print('Error:', e)
                    
    conn.commit()
    conn.close()
    print(f'Renamed {renamed_count} columns in {path}.')

try:
    sanitize_db(db_path)
except Exception as e:
    print(e)
    
try:
    sanitize_db(db_good_path)
except Exception as e:
    print(e)
