import uuid
from .database import get_db_conn

def generate_api_key():
    """
    Generates a new UUID key prefixed with doc_ and stores it in SQLite.
    """
    key = "doc_" + str(uuid.uuid4())
    conn = get_db_conn()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO api_keys (key) VALUES (?)",
            (key,)
        )
        conn.commit()
    finally:
        conn.close()
    return key

def validate_key(api_key: str):
    """
    Validates a key exists in SQLite. If valid, increments request count.
    """
    if not api_key:
        return None
    conn = get_db_conn()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT * FROM api_keys WHERE key=?",
            (api_key,)
        )
        row = cursor.fetchone()
        
        # Increment requests count if key is valid
        if row:
            cursor.execute(
                "UPDATE api_keys SET requests = requests + 1 WHERE key=?",
                (api_key,)
            )
            conn.commit()
        return row
    finally:
        conn.close()

def list_keys_db():
    """
    Lists all API keys from SQLite (helper for dashboard).
    """
    conn = get_db_conn()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id, key, requests, \"limit\" FROM api_keys")
        return cursor.fetchall()
    finally:
        conn.close()

def revoke_key_db(key_id: int):
    """
    Deletes an API key from SQLite.
    """
    conn = get_db_conn()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM api_keys WHERE id=?", (key_id,))
        conn.commit()
    finally:
        conn.close()
