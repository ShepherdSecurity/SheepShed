import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app.db import LOCATIONS, MIGRATIONS, SECTIONS, Database

ADD = "INSERT INTO products (name, section_id, location_id, level, created_at, updated_at) VALUES (?, 1, 1, ?, 'now', 'now')"


@pytest.fixture
def db(tmp_path):
    d = Database(tmp_path / "data")
    d.prepare()
    return d


def names(db, table):
    with db.connect() as con:
        return tuple(x["name"] for x in con.execute(f"SELECT name FROM {table} ORDER BY position"))


def test_first_start_makes_the_tables_sections_and_locations(db):
    with db.connect() as con:
        tables = {x["name"] for x in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"products", "sections", "locations", "barcodes", "purchases", "ai_usage"} <= tables
    assert names(db, "sections") == SECTIONS and names(db, "locations") == LOCATIONS


def test_restart_keeps_everything(db):
    with db.connect() as con:
        con.execute(ADD, ("Cat6 blue", "half"))
        con.execute("DELETE FROM sections WHERE name = 'Other'")
    db.prepare()
    with db.connect() as con:
        assert [tuple(x) for x in con.execute("SELECT name, level FROM products")] == [("Cat6 blue", "half")]
    assert "Other" not in names(db, "sections")  # starter sections aren't put back


def test_a_first_version_database_is_upgraded_and_keeps_its_products(tmp_path):
    d = Database(tmp_path / "data")
    d.prepare(MIGRATIONS[:1])
    with d.connect() as con:
        con.execute(ADD, ("Cat6 blue", "order"))
    d.prepare()
    with d.connect() as con:
        assert tuple(con.execute("SELECT name, level, vendor FROM products").fetchone()) == ("Cat6 blue", "order", "")
        assert con.execute("SELECT count(*) FROM photos").fetchone()[0] == 0


def test_level_is_only_full_half_or_order(db):
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect() as con:
            con.execute(ADD, ("Cat6 blue", "low"))


def test_a_failed_change_is_undone(db):
    with pytest.raises(RuntimeError):
        with db.connect() as con:
            con.execute(ADD, ("Cat6 blue", "full"))
            raise RuntimeError
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM products").fetchone()[0] == 0


def test_an_upgrade_runs_once_and_a_broken_one_changes_nothing(db):
    with db.connect() as con:
        con.execute(ADD, ("Cat6 blue", "full"))
    with pytest.raises(sqlite3.Error):
        db.prepare(MIGRATIONS + ("ALTER TABLE products ADD COLUMN a TEXT; SELECT nope;",))
    better = MIGRATIONS + ("ALTER TABLE products ADD COLUMN a TEXT;",)
    db.prepare(better)
    db.prepare(better)
    db.prepare()  # the previous version still starts on the upgraded database
    with db.connect() as con:
        assert con.execute("SELECT name, a FROM products").fetchone()["name"] == "Cat6 blue"
        assert con.execute("PRAGMA user_version").fetchone()[0] == len(better)


def test_database_changes_only_add():
    for sql in MIGRATIONS:
        assert "DROP " not in sql.upper() and "RENAME " not in sql.upper()


def test_backup_is_a_full_copy_and_the_newest_ten_are_kept(db):
    start = datetime(2026, 12, 28, tzinfo=timezone.utc)
    for n in range(12):
        with db.connect() as con:
            con.execute(ADD, (f"item {n}", "full"))
        newest = db.backup(now=start + timedelta(minutes=n))
    files = sorted((db.data_dir / "backups").iterdir())
    assert len(files) == 10 and files[-1] == newest
    con = sqlite3.connect(newest)
    assert con.execute("SELECT count(*) FROM products").fetchone()[0] == 12
    con.close()


def test_backup_with_no_database_yet(tmp_path):
    assert Database(tmp_path).backup() is None
