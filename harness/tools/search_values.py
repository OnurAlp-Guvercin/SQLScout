"""Adım 3: search_values tool'u. Bir değerin veritabanında nasıl yazıldığını bulur. Metin değerleri her veritabanı için
bir kez kurulan trigram'lı bir SQLite FTS5 index'inde aranır (data/prepared/<db_id>/values.sqlite); adaylar difflib ile
yazım benzerliğine göre sıralanır."""

import difflib
import sqlite3
import sys
from pathlib import Path

import config
from harness import database
from harness.database import show_name
from harness.state import Context

SEARCH_RESULTS = 5
SEARCH_SIMILARITY = 0.8  # difflib benzerliği
SEARCH_CANDIDATES = 200  # FTS5 index'ten benzerlik sıralamasına giden en fazla değer
INDEX_VALUE_MAX_CHARS = 100  # bundan uzun metinler (ör. yorum gövdeleri) değer index'ine girmez


def run(query, context):
    """Ör. "Los Angles" → "Values similar to 'Los Angles':\n- items.city = 'Los Angeles'". Birden çok kelimeli metin
    bulunamazsa kelimeler tek tek aranır ("Lewis Hamilton"da ad ve soyad ayrı sütunlarda)."""
    matches = find_values(context.db_path, query)
    text = show_values(query, matches)
    if matches or len(query.split()) == 1:
        return text
    by_word = []
    for word in query.split():
        found = find_values(context.db_path, word) if len(word) >= 3 else []  # "of", "de" gibi kelimeler aranmaz
        if found:
            by_word.append(show_values(word, found))
    if by_word:
        return text + " Each word separately:\n" + "\n".join(by_word)
    return text


def find_values(db_path, text):
    """Metni içeren ya da ona yazılışça benzeyen (difflib ≥ SEARCH_SIMILARITY) en fazla SEARCH_RESULTS değer:
    [(tablo, sütun, değer)], en benzeri başta; eşit benzerlikte harfleri birebir tutan önce. Trigram 3 harften kısa
    metni arayamaz: kısa metin (ör. "UK") büyük/küçük harf farkı gözetmeden tam eşleşmeyle aranır."""
    lowered = text.lower()
    index = sqlite3.connect(index_path(db_path))
    try:
        if len(lowered) < 3:
            rows = index.execute("SELECT tbl, col, value FROM value_index WHERE lower(value) = ? LIMIT ?",
                                 (lowered, SEARCH_CANDIDATES)).fetchall()
        else:
            rows = index.execute("SELECT tbl, col, value FROM value_index WHERE value_index MATCH ? ORDER BY rank "
                                 "LIMIT ?", (trigram_query(lowered), SEARCH_CANDIDATES)).fetchall()
    finally:
        index.close()
    scored = []
    for table, column, value in rows:
        score = 1.0 if lowered in value.lower() else difflib.SequenceMatcher(None, lowered, value.lower()).ratio()
        if score >= SEARCH_SIMILARITY:
            scored.append((-score, value != text, len(value), table, column, value))
    scored.sort()
    return [(table, column, value) for _, _, _, table, column, value in scored[:SEARCH_RESULTS]]


def trigram_query(text):
    """Metnin 3 harflik parçalarından biri geçen değerler, ör. "gold" → '"gol" OR "old"'."""
    trigrams = []
    for start in range(len(text) - 2):
        if text[start:start + 3] not in trigrams:
            trigrams.append(text[start:start + 3])
    return " OR ".join('"' + trigram.replace('"', '""') + '"' for trigram in trigrams)


def index_path(db_path):
    """Değer index'inin yolu; yoksa önce kurulur (veritabanı başına bir kez)."""
    path = config.PREPARED_DIR / Path(db_path).stem / "values.sqlite"
    if not path.exists():
        build_index(db_path, path)
    return path


def build_index(db_path, path):
    """Her sütunun farklı metin değerlerini (INDEX_VALUE_MAX_CHARS'a kadar) FTS5 index'ine yazar; yarım kalan index
    kullanılmasın diye önce geçici dosyaya."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    index = sqlite3.connect(temporary)
    index.execute("CREATE VIRTUAL TABLE value_index USING fts5(value, tbl UNINDEXED, col UNINDEXED, tokenize='trigram')")
    conn = database.connect(db_path)
    try:
        for table in database.schema(db_path):
            for column in table["columns"]:
                col = database.quote(column["name"])
                values = conn.execute(f"SELECT DISTINCT {col} FROM {database.quote(table['name'])} "
                                      f"WHERE typeof({col}) = 'text' AND length({col}) <= ?",
                                      (INDEX_VALUE_MAX_CHARS,))
                for (value,) in values:
                    index.execute("INSERT INTO value_index VALUES (?, ?, ?)", (value, table["name"], column["name"]))
        index.commit()
    finally:
        conn.close()
        index.close()
    temporary.rename(path)


def show_values(query, matches):
    """Bulunan değerler SQL'e olduğu gibi yazılabilecek biçimde: - tablo.sütun = 'O''Brien'."""
    if not matches:
        return f"No values similar to '{query}' were found."
    lines = [f"Values similar to '{query}':"]
    for table, column, value in matches:
        lines.append(f"- {show_name(table)}.{show_name(column)} = '" + value.replace("'", "''") + "'")
    return "\n".join(lines)


if __name__ == "__main__":  # python harness/tools/search_values.py ["aranan metin"]: örnek bir veritabanında arar
    db_path = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
    query = sys.argv[1] if len(sys.argv) > 1 else "rectangl"
    print(run(query, Context("", "", str(db_path))))
