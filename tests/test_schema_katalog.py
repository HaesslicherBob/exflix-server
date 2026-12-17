"""T02: das Katalogschema lädt, die Indizes greifen, FTS5 findet Präfixe und Umlaute."""
import sqlite3
from pathlib import Path

SQL = (Path(__file__).resolve().parent.parent / "docs" / "abloesung" / "schema-katalog.sql").read_text("utf-8")


def make():
    db = sqlite3.connect(":memory:")
    db.executescript(SQL)
    return db


def test_schema_loads_twice():
    db = make()
    db.executescript(SQL)  # idempotent
    assert {"titel", "fassung", "spur", "suche"} <= {r[0] for r in db.execute("SELECT name FROM sqlite_master")}


def test_search_and_indexes():
    db = make()
    db.execute("INSERT INTO titel(id,art,name,jahr,tmdb) VALUES('a','film','Die Känguru-Chroniken',2020,1)")
    db.execute("INSERT INTO suche(rowid,name,original,personen) VALUES(1,'Die Känguru-Chroniken','','Dimitrij Schaad')")
    assert db.execute("SELECT rowid FROM suche WHERE suche MATCH 'kangu*'").fetchall() == [(1,)]
    assert db.execute("SELECT rowid FROM suche WHERE suche MATCH 'schaad'").fetchall() == [(1,)]
    plan = " ".join(r[3] for r in db.execute("EXPLAIN QUERY PLAN SELECT id FROM titel WHERE art='film' ORDER BY hinzugefuegt DESC LIMIT 60"))
    assert "t_art_neu" in plan
    db.execute("INSERT INTO titel(id,art,name,tmdb) VALUES('f1','folge','E1',1)")
    db.execute("INSERT INTO titel(id,art,name,tmdb) VALUES('f2','folge','E2',1)")  # Folgen dürfen dieselbe TMDB-ID haben
    try:
        db.execute("INSERT INTO titel(id,art,name,tmdb) VALUES('b','film','Doppelt',1)")
        raise AssertionError("Doppelter Film ohne Fehler")
    except sqlite3.IntegrityError:
        pass
