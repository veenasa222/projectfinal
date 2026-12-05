"""MySQL connection helper (PyMySQL). Change the settings with environment variables or a .env file."""
import os
from contextlib import contextmanager
import pymysql
from pymysql.cursors import DictCursor

DB_CONFIG = dict(
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "3306")),
    user=os.getenv("DB_USER", "root"),
    password=os.getenv("DB_PASSWORD", ""),
    database=os.getenv("DB_NAME", "cropguard"),
    cursorclass=DictCursor,
    autocommit=False,
)


@contextmanager
def get_conn():
    conn = pymysql.connect(**DB_CONFIG)
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
