import os
from pathlib import Path
import mysql.connector
from dotenv import load_dotenv

_BACKEND_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_BACKEND_ENV if _BACKEND_ENV.exists() else None)


def get_connection(database: str | None = None):
    """Create a MySQL connection using environment variables.

    If DB_NAME is configured (common for single-database managed MySQL hosts),
    all tables live inside that single database; otherwise the named schema is used.
    """
    target_db = os.getenv("DB_NAME") or database
    kwargs = {
        "host": os.getenv("DB_HOST", "localhost"),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "port": int(os.getenv("DB_PORT") or 3306),
        "connection_timeout": int(os.getenv("DB_TIMEOUT") or 10),
    }
    if target_db:
        kwargs["database"] = target_db

    ssl_ca = os.getenv("DB_SSL_CA")
    if ssl_ca:
        kwargs["ssl_ca"] = ssl_ca

    return mysql.connector.connect(**kwargs)