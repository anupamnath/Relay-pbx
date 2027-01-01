"""Offline administrator reset for an explicitly selected, stopped Relay installation."""
import getpass
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from store import password

if __name__ == "__main__":
    os.umask(0o077)
    path = Path(os.environ.get("RELAY_DATA", ""))
    if not path.is_absolute() or not (path / "relay.db").is_file():
        sys.exit("Set RELAY_DATA to the absolute path of your existing data folder.")
    new = getpass.getpass("New administrator password: ")
    if not 12 <= len(new) <= 256 or new != getpass.getpass("Repeat password: "):
        sys.exit("Use matching passwords of 12–256 characters.")
    db = sqlite3.connect(path / "relay.db")
    with db:
        if db.execute("UPDATE auth SET hash=? WHERE id='admin'", (password(new),)).rowcount != 1:
            sys.exit("No admin record found.")
    db.close()
    print("Administrator password reset. Start the server again.")
