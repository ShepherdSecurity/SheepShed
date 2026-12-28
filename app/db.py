"""The SQLite database: opening it, creating it, upgrading it and backing it up.

Upgrades only ever ADD (new tables, new columns). Nothing here may drop or rename: the self-updater can
put the previous version back, and that version has to keep working on the same database.
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_NAME = "sheepshed.db"
KEEP_BACKUPS = 10

SECTIONS = ("Cable", "Connectors & Jacks", "J-hooks & Support", "Screws & Anchors", "Boxes & Plates", "Tools & Consumables", "Other")
LOCATIONS = ("Truck", "Shop")

# One entry per upgrade, run once each, in order. Add to the end; never edit an entry that has shipped.
MIGRATIONS = (
    """
    CREATE TABLE sections (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        position INTEGER NOT NULL
    );
    CREATE TABLE locations (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        position INTEGER NOT NULL
    );
    CREATE TABLE products (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        brand TEXT NOT NULL DEFAULT '',
        part_number TEXT NOT NULL DEFAULT '',
        section_id INTEGER NOT NULL REFERENCES sections(id),
        location_id INTEGER NOT NULL REFERENCES locations(id),
        level TEXT NOT NULL DEFAULT 'full' CHECK (level IN ('full', 'half', 'order')),
        order_quantity TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX products_by_section ON products(section_id);
    CREATE TABLE barcodes (
        code TEXT PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE
    );
    CREATE TABLE purchases (
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        vendor TEXT NOT NULL DEFAULT '',
        bought_on TEXT NOT NULL DEFAULT '',
        quantity TEXT NOT NULL DEFAULT '',
        unit_price_cents INTEGER,
        order_number TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    );
    CREATE INDEX purchases_by_product ON purchases(product_id, bought_on);
    CREATE TABLE ai_usage (
        id INTEGER PRIMARY KEY,
        feature TEXT NOT NULL,
        model TEXT NOT NULL DEFAULT '',
        cost_usd REAL NOT NULL,
        created_at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE photos (
        id INTEGER PRIMARY KEY,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        file TEXT NOT NULL UNIQUE,
        position INTEGER NOT NULL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX photos_by_product ON photos(product_id, position);
    ALTER TABLE products ADD COLUMN vendor TEXT NOT NULL DEFAULT '';
    """,
    """
    CREATE TABLE receipt_lines (
        vendor TEXT NOT NULL,
        line TEXT NOT NULL,
        product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        PRIMARY KEY (vendor, line)
    );
    """,
)


def _open(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


class Database:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.path = self.data_dir / DB_NAME

    @contextmanager
    def connect(self):
        """A short-lived connection: saved if the block finishes, undone if it raises."""
        con = _open(self.path)
        try:
            with con:
                yield con
        finally:
            con.close()

    def prepare(self, migrations=MIGRATIONS) -> None:
        """Create the database on first start, or bring an older one up to date. Safe to run every start."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        con = _open(self.path)
        try:
            done = con.execute("PRAGMA user_version").fetchone()[0]
            for n, sql in enumerate(migrations[done:], start=done + 1):
                fill = _starter_rows() if n == 1 else ""
                try:
                    con.executescript(f"BEGIN;\n{sql}\n{fill}\nPRAGMA user_version = {n};\nCOMMIT;")
                except sqlite3.Error:
                    con.rollback()  # all of an upgrade or none of it
                    raise
        finally:
            con.close()

    def backup(self, now=None, keep=KEEP_BACKUPS):
        """Copy the live database to backups/ and keep the newest `keep`. Returns the new file, or None if there's nothing yet."""
        if not self.path.exists():
            return None
        folder = self.data_dir / "backups"
        folder.mkdir(exist_ok=True)
        now = now or datetime.now(timezone.utc)
        target = folder / f"sheepshed-{now:%Y%m%d-%H%M%S-%f}.db"
        partial = target.with_suffix(".partial")
        src, dst = sqlite3.connect(self.path), sqlite3.connect(partial)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        partial.replace(target)
        for old in sorted(folder.glob("sheepshed-*.db"))[:-keep]:
            old.unlink()
        return target


def _starter_rows() -> str:
    def rows(table, names):
        values = ", ".join("('{}', {})".format(n.replace("'", "''"), i) for i, n in enumerate(names))
        return f"INSERT INTO {table} (name, position) VALUES {values};"
    return rows("sections", SECTIONS) + "\n" + rows("locations", LOCATIONS)
