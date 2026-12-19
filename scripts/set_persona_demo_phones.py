"""Set demo Iranian-format phone numbers on the three local persona accounts.

Run from the project root:
    python scripts/set_persona_demo_phones.py

The numbers are placeholders for local UI testing only. They are not verified
and must not be used for SMS/OTP delivery.
"""
import sqlite3
from pathlib import Path

DATABASE = Path(__file__).resolve().parents[1] / "data" / "mirass.sqlite3"

PERSONAS = {
    "arman_rezaei": "09000000001",
    "kamran_naderi": "09000000002",
    "negar_ahmadi": "09000000003",
}


def main():
    if not DATABASE.is_file():
        raise SystemExit(f"Database not found: {DATABASE}")

    connection = sqlite3.connect(DATABASE, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version != 2:
            raise RuntimeError(f"Expected database version 2; found {version}.")

        columns = {row["name"] for row in connection.execute("PRAGMA table_info(users)")}
        required = {"username", "phone", "verified_phone"}
        if not required.issubset(columns):
            raise RuntimeError("The users table is missing required columns.")

        connection.execute("BEGIN IMMEDIATE")
        usernames = tuple(PERSONAS)
        placeholders = ",".join("?" for _ in usernames)
        found = {
            row["username"]: row
            for row in connection.execute(
                f"SELECT username, phone FROM users WHERE username IN ({placeholders})",
                usernames,
            )
        }
        missing = sorted(set(PERSONAS) - set(found))
        if missing:
            raise RuntimeError("Missing persona account(s): " + ", ".join(missing))

        for username, phone in PERSONAS.items():
            conflict = connection.execute(
                "SELECT username FROM users WHERE phone=? AND username<>? LIMIT 1",
                (phone, username),
            ).fetchone()
            if conflict:
                raise RuntimeError(
                    f"Phone number for {username} is already assigned to {conflict['username']}."
                )

        for username, phone in PERSONAS.items():
            connection.execute(
                "UPDATE users SET phone=?, verified_phone=NULL WHERE username=?",
                (phone, username),
            )

        connection.commit()
        print("Demo phone numbers saved successfully:")
        for username, phone in PERSONAS.items():
            print(f"- {username}: {phone} (unverified)")
        print("No SMS or OTP messages were sent.")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    main()
