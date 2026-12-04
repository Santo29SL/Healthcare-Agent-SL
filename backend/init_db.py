import os
from pathlib import Path
import mysql.connector
from dotenv import load_dotenv

_BACKEND_ENV = Path(__file__).resolve().parent / ".env"
load_dotenv(_BACKEND_ENV if _BACKEND_ENV.exists() else None)

SAMPLE_DOCTORS = [
    ("Rahul Sharma", "Cardiologist", "9876543210", 12.9716, 77.5946),
    ("Anita Verma", "Dermatologist", "9123456780", 12.9721, 77.5933),
    ("Vikram Rao", "General Physician", "9988776655", 12.9750, 77.5900),
    ("Sneha Reddy", "Pediatrician", "9880123456", 12.9300, 77.6200),
    ("Rohan Das", "Orthopedician", "9770987654", 12.9500, 77.6000),
    ("Priya Patel", "Gynecologist", "9660112233", 13.0000, 77.5800),
]


def _connect(database: str | None = None):
    kwargs = {
        "host": os.getenv("DB_HOST", "localhost"),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "port": int(os.getenv("DB_PORT") or 3306),
        "connection_timeout": int(os.getenv("DB_TIMEOUT") or 10),
    }
    if database:
        kwargs["database"] = database
    ssl_ca = os.getenv("DB_SSL_CA")
    if ssl_ca:
        kwargs["ssl_ca"] = ssl_ca
    return mysql.connector.connect(**kwargs)


def init_db() -> bool:
    """Initialize required schemas, tables, and seed doctors data idempotently."""
    db_host = os.getenv("DB_HOST", "localhost")
    db_user = os.getenv("DB_USER", "root")
    db_port = int(os.getenv("DB_PORT") or 3306)
    single_db = os.getenv("DB_NAME")

    print(f"Connecting to MySQL at {db_host}:{db_port} as {db_user}...")
    conn = None
    cursor = None
    try:
        conn = _connect(single_db if single_db else None)
        cursor = conn.cursor()
        print("Connected to MySQL server.")

        if single_db:
            cursor.execute(f"USE `{single_db}`")
            users_ref = "users(id)"
        else:
            cursor.execute("CREATE DATABASE IF NOT EXISTS `user`")
            cursor.execute("USE `user`")
            users_ref = "`user`.users(id)"

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                full_name VARCHAR(255) NOT NULL,
                email VARCHAR(255) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL
            )
        """)

        if not single_db:
            cursor.execute("CREATE DATABASE IF NOT EXISTS medical_profiles")
            cursor.execute("USE medical_profiles")

        cursor.execute(f"""
            CREATE TABLE IF NOT EXISTS medical_profiles (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                blood_group VARCHAR(10),
                allergies TEXT,
                FOREIGN KEY (user_id) REFERENCES {users_ref}
            )
        """)

        if not single_db:
            cursor.execute("CREATE DATABASE IF NOT EXISTS conversation")
            cursor.execute("USE conversation")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                role VARCHAR(20) NOT NULL,
                message TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        if not single_db:
            cursor.execute("CREATE DATABASE IF NOT EXISTS DoctorDB")
            cursor.execute("USE DoctorDB")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS doctors (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                specialty VARCHAR(255) NOT NULL,
                phone_number VARCHAR(50) NOT NULL,
                latitude DOUBLE NOT NULL,
                longitude DOUBLE NOT NULL
            )
        """)

        cursor.execute("SELECT COUNT(*) FROM doctors")
        count = cursor.fetchone()[0]
        if count == 0:
            cursor.executemany("""
                INSERT INTO doctors (name, specialty, phone_number, latitude, longitude)
                VALUES (%s, %s, %s, %s, %s)
            """, SAMPLE_DOCTORS)

        conn.commit()
        print("Database initialization completed successfully.")
        return True
    except mysql.connector.Error as err:
        print(f"Database initialization MySQL error: {err}")
        return False
    except Exception as e:
        print(f"Database initialization unexpected error: {e}")
        return False
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None and conn.is_connected():
            conn.close()


if __name__ == "__main__":
    init_db()
