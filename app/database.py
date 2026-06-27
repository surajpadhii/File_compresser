import sqlite3

DB_PATH = "app.db"

def get_db_conn():
    """
    Returns a new SQLite connection.
    """
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    return conn

def init_db():
    conn = get_db_conn()
    cursor = conn.cursor()
    
    # API Keys Table
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS api_keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT UNIQUE,
        requests INTEGER DEFAULT 0,
        "limit" INTEGER DEFAULT 1000
    )
    """)
    
    # Conversions Cache Table for Determinism
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS conversions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_hash TEXT UNIQUE,
        markdown TEXT,
        filename TEXT,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)
    
    conn.commit()
    conn.close()

# Initialize on import
init_db()
