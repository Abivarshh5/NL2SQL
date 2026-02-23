import sqlite3
import os
from datetime import datetime

class SessionHistoryManager:
    """
    Manages persistent session-based query history using SQLite.
    Stores user queries, generated SQL, and result summaries.
    """
    def __init__(self, db_path="session_history.db"):
        self.db_path = db_path

    def _get_connection(self):
        """Creates a new database connection."""
        return sqlite3.connect(self.db_path)

    def initialize(self):
        """
        Initializes the database and creates the query_history table if it doesn't exist.
        """
        query = """
        CREATE TABLE IF NOT EXISTS query_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            user_query TEXT NOT NULL,
            generated_sql TEXT NOT NULL,
            result_summary TEXT
        );
        """
        conn = None
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(query)
            conn.commit()
        except sqlite3.Error as e:
            print(f"Error initializing database: {e}")
        finally:
            if conn:
                conn.close()

    def save_interaction(self, session_id, user_query, generated_sql, result_summary):
        """
        Saves a single interaction to the query history.
        """
        query = """
        INSERT INTO query_history (session_id, user_query, generated_sql, result_summary)
        VALUES (?, ?, ?, ?)
        """
        conn = None
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(query, (session_id, user_query, generated_sql, result_summary))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Error saving interaction: {e}")
        finally:
            if conn:
                conn.close()

    def get_recent_history(self, session_id, limit=5):
        """
        Retrieves the last N interactions for a specific session, chronologically ordered.
        Returns a list of dictionaries.
        """
        # Outer query to sort chronologically (oldest -> newest)
        query = """
        SELECT user_query, generated_sql
        FROM (
            SELECT id, user_query, generated_sql
            FROM query_history
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
        )
        ORDER BY id ASC
        """
        conn = None
        results = []
        try:
            conn = self._get_connection()
            conn.row_factory = sqlite3.Row  # To return column names
            cursor = conn.cursor()
            cursor.execute(query, (session_id, limit))
            rows = cursor.fetchall()
            for row in rows:
                results.append({
                    "user_query": row["user_query"],
                    "generated_sql": row["generated_sql"]
                })
        except sqlite3.Error as e:
            print(f"Error retrieving history: {e}")
        finally:
            if conn:
                conn.close()
        return results

    def clear_session(self, session_id):
        """
        Deletes all history records for a specific session.
        """
        query = "DELETE FROM query_history WHERE session_id = ?"
        conn = None
        try:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(query, (session_id,))
            conn.commit()
        except sqlite3.Error as e:
            print(f"Error clearing session: {e}")
        finally:
            if conn:
                conn.close()

    def build_context_prompt(self, session_id, limit=3):
        """
        Fetches recent history and formats it as structured text for LLM prompt injection.
        """
        history = self.get_recent_history(session_id, limit)
        if not history:
            return ""

        context_lines = ["Previous queries:"]
        for idx, interaction in enumerate(history, 1):
            context_lines.append(f"{idx}. {interaction['user_query']}")
            context_lines.append(f"Generated SQL: {interaction['generated_sql']}")
            context_lines.append("")  # Empty line for spacing

        return "\n".join(context_lines).strip()
