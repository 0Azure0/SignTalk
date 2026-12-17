import getpass
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from werkzeug.security import generate_password_hash


BASE_DIR = Path(__file__).resolve().parents[1]
if os.environ.get("VERCEL"):
    DEFAULT_DATABASE_PATH = Path("/tmp") / "signtalk-users.sqlite3"
else:
    DEFAULT_DATABASE_PATH = BASE_DIR / "data" / "users.sqlite3"
DATABASE_PATH = Path(
    os.environ.get("SIGNTALK_DATABASE_PATH", str(DEFAULT_DATABASE_PATH))
).expanduser()


@contextmanager
def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def ensure_admin_schema():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_db_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user'
                    CHECK (role IN ('user', 'admin')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = {
            column["name"]
            for column in connection.execute("PRAGMA table_info(users)")
        }
        if "role" not in columns:
            connection.execute(
                "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user' "
                "CHECK (role IN ('user', 'admin'))"
            )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS one_admin_account "
            "ON users(role) WHERE role = 'admin'"
        )


def read_password():
    password = getpass.getpass("Nhap mat khau admin moi (8-128 ky tu): ")
    if not 8 <= len(password) <= 128:
        raise ValueError("Mat khau can dai tu 8 den 128 ky tu.")
    confirmation = getpass.getpass("Nhap lai mat khau admin: ")
    if password != confirmation:
        raise ValueError("Hai mat khau khong khop.")
    return password


def create_admin():
    username = input("Nhap username admin (3-32 ky tu): ").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
        raise ValueError(
            "Username chi duoc gom 3-32 ky tu chu, so, dau cham, gach ngang "
            "hoac gach duoi."
        )
    password = read_password()
    with get_db_connection() as connection:
        connection.execute(
            "INSERT INTO users (username, display_name, password_hash, role) "
            "VALUES (?, ?, ?, 'admin') "
            "ON CONFLICT(username) DO UPDATE SET "
            "password_hash = excluded.password_hash, role = 'admin'",
            (username, "Quản trị viên", generate_password_hash(password)),
        )
    print("Da tao tai khoan admin.")


def change_admin_password(admin):
    print(
        "Tai khoan admin da duoc khoi tao. "
        "Nhap mat khau moi de doi, hoac nhan Enter de bo qua."
    )
    password = getpass.getpass("Mat khau moi (Enter de bo qua): ")
    if not password:
        print("Bo qua khoi tao admin.")
        return
    if not 8 <= len(password) <= 128:
        raise ValueError("Mat khau can dai tu 8 den 128 ky tu.")
    confirmation = getpass.getpass("Nhap lai mat khau admin: ")
    if password != confirmation:
        raise ValueError("Hai mat khau khong khop.")
    with get_db_connection() as connection:
        connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(password), admin["id"]),
        )
    print("Da doi mat khau admin.")


def main():
    ensure_admin_schema()
    with get_db_connection() as connection:
        admin = connection.execute(
            "SELECT id, username FROM users WHERE role = 'admin'"
        ).fetchone()

    try:
        if admin is None:
            create_admin()
        else:
            change_admin_password(admin)
    except ValueError as error:
        print(f"[LOI] {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
