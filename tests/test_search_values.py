"""harness/tools/search_values.py testleri (adım 3)."""

import sqlite3

import config
from harness.agent import Context
from harness.tools import search_values


def test_misspelled_value_is_found(db):
    assert search_values.find_values(db, "Los Angles")[0] == ("items", "city", "Los Angeles")
    assert (config.PREPARED_DIR / "shop" / "values.sqlite").exists()  # index bir kez kurulup saklandı


def test_part_of_a_value_is_found(db):
    assert search_values.find_values(db, "angeles") == [("items", "city", "Los Angeles")]


def test_nothing_found(db):
    assert search_values.show_values("Paris", search_values.find_values(db, "Paris")) == \
        "No values similar to 'Paris' were found."
    assert search_values.find_values(db, "ab") == []


def test_value_with_quote_is_written_as_sql():
    assert search_values.show_values("brien", [("people", "name", "O'Brien")]) == \
        "Values similar to 'brien':\n- people.name = 'O''Brien'"


def test_short_value_is_found_exactly(db):
    """Trigram index 3 harften kısa metni arayamaz; kısa metin büyük/küçük harf farkı gözetmeden tam eşleşmeyle aranır."""
    assert search_values.find_values(db, "OK") == [("items", "status", "ok")]


def test_words_are_searched_separately_when_the_whole_text_is_not_found(db):
    context = Context("q", "", db)
    text = search_values.run("Boston Chicago", context)
    assert text == ("No values similar to 'Boston Chicago' were found. Each word separately:\n"
                    "Values similar to 'Boston':\n- items.city = 'Boston'\n"
                    "Values similar to 'Chicago':\n- items.city = 'Chicago'")


def test_exact_spelling_comes_first(tmp_path):
    path = tmp_path / "f1.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE drivers (driverRef TEXT, surname TEXT)")
    conn.execute("INSERT INTO drivers VALUES ('hamilton', 'Hamilton')")
    conn.commit()
    conn.close()
    assert search_values.find_values(str(path), "Hamilton")[0] == ("drivers", "surname", "Hamilton")
