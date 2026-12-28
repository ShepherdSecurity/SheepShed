"""`python -m app.backup`: copy the database to backups/. The self-updater runs this before every new version."""
import os

from app.db import Database

if __name__ == "__main__":
    made = Database(os.environ.get("DATA_DIR", "data")).backup()
    print(f"backed up to {made}" if made else "no database yet, nothing to back up")
