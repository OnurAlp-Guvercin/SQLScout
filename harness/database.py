"""SQLite veritabanı: sorgu çalıştırma (adım 6), EXPLAIN (adım 5), şema, column profile ve sütun açıklamaları (adım 1).
Veritabanı hep salt okunur açılır."""

import csv
import hashlib
import io
import sqlite3
import time
from pathlib import Path

import config

EXPLORE_TIMEOUT_SECONDS = 50  # execute_sql: keşif ve deneme sorguları
ANSWER_TIMEOUT_SECONDS = 200  # ana sorgular: submit edilen SQL (final check) ve puanlamadaki gold ile cevap
MAX_RESULT_ROWS = 100
MAX_TOTAL_ROWS = 1_000_000  # bundan çok satır dönen sorgu hata sayılır (belleği korur); BIRD dev'in en büyük gold'u ~278 bin
PROFILE_TOP_VALUES = 10  # metin sütunlarında en sık 10 değer (en fazla 10 farklı değer varsa hepsi); diğerlerini agent search_values ile bulur

# Tırnaksız yazılınca tablo adı ya da alias olamayan SQL kelimeleri (ör. financial'daki order tablosu).
SQL_WORDS = {"select", "from", "where", "join", "inner", "left", "right", "full", "outer", "cross", "natural", "on",
             "using", "group", "order", "by", "having", "limit", "offset", "union", "except", "intersect", "and", "or",
             "not", "in", "is", "as", "case", "when", "then", "else", "end", "distinct", "between", "like", "null",
             "window", "values", "table", "index", "key", "check", "default", "references", "primary"}


def connect(db_path):
    return sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def show_name(name):
    """Adı SQL'de yazılacağı gibi gösterir: boşluklu, özel karakterli ya da SQL kelimesi olan adlar backtick içinde."""
    if name.isidentifier() and name.lower() not in SQL_WORDS:
        return name
    return f"`{name}`"


def is_read_only(sql):
    return sql.lstrip().upper().startswith(("SELECT", "WITH"))


def error_result(message, timed_out=False):
    return {"ok": False, "error": message, "timed_out": timed_out, "columns": [], "rows": [], "row_count": 0,
            "result_key": None}


def execute(db_path, sql, timeout_seconds):
    """Sorguyu en fazla timeout_seconds çalıştırır. Return: ilk MAX_RESULT_ROWS satır, gerçek satır sayısı ve bütün
    satırlardan hesaplanan result_key. MAX_TOTAL_ROWS'tan çok farklı satır (ör. unutulmuş JOIN koşulu) hata sayılır."""
    if not is_read_only(sql):
        return error_result("Only queries that start with SELECT or WITH can be run.")
    conn = connect(db_path)
    deadline = time.monotonic() + timeout_seconds
    conn.set_progress_handler(lambda: time.monotonic() > deadline, 10000)
    try:
        cursor = conn.execute(sql)
        columns = [description[0] for description in cursor.description]
        rows, all_rows, row_count = [], set(), 0
        for row in cursor:
            row_count += 1
            if len(rows) < MAX_RESULT_ROWS:
                rows.append(row)
            all_rows.add(normalize(row))
            if len(all_rows) > MAX_TOTAL_ROWS:
                return error_result(f"Too many rows: the result has more than {MAX_TOTAL_ROWS} different rows. "
                                    "Add a join condition or a filter.")
    except (sqlite3.Error, ValueError) as error:  # ValueError: SQL metninde kodlanamayan bir karakter
        if time.monotonic() > deadline:
            return error_result(f"Timeout: the query did not finish in {timeout_seconds} seconds.", timed_out=True)
        return error_result(str(error))
    finally:
        conn.close()
    return {"ok": True, "error": None, "timed_out": False, "columns": columns, "rows": rows,
            "row_count": row_count, "result_key": result_key(all_rows)}


def normalize(row):
    """BIRD satırları set ile karşılaştırır ve orada 1 == 1.0'dır; hash'te de aynı çıksınlar diye 1.0 → 1."""
    values = []
    for value in row:
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        values.append(value)
    return tuple(values)


def result_key(rows):
    """Satır kümesinin hash'i: satır sırası ve tekrarlar önemsiz, sütun sırası önemli (BIRD kuralı)."""
    return hashlib.sha256(repr(sorted(rows, key=repr)).encode()).hexdigest()[:16]


def explain(db_path, sql):
    """Sorguyu çalıştırmadan sözdizimini, tabloları ve sütunları kontrol eder. Bulunamayan "çift tırnaklı" ad metin
    sayılmaz, hata verir (SQLite normalde onu sessizce metin yapar)."""
    conn = connect(db_path)
    conn.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
    try:
        plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
    except sqlite3.Error as error:
        return {"ok": False, "error": str(error), "plan": []}
    finally:
        conn.close()
    return {"ok": True, "error": None, "plan": plan}


def schema(db_path):
    """Tablolar: [{"name", "columns": [{"name", "type", "primary_key"}], "foreign_keys": [{"column", "ref_table",
    "ref_column"}]}]."""
    conn = connect(db_path)
    try:
        names = [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        tables = []
        for name in names:
            columns = []
            for info in conn.execute(f"PRAGMA table_info({quote(name)})"):
                columns.append({"name": info[1], "type": info[2], "primary_key": info[5] > 0})
            foreign_keys = []
            for fk in conn.execute(f"PRAGMA foreign_key_list({quote(name)})").fetchall():
                foreign_key = {"column": fk[3], "ref_table": fk[2], "ref_column": fk[4] or primary_key_of(conn, fk[2])}
                if foreign_key not in foreign_keys:  # bazı veritabanlarında aynı bağlantı iki kez tanımlı
                    foreign_keys.append(foreign_key)
            tables.append({"name": name, "columns": columns, "foreign_keys": foreign_keys})
    finally:
        conn.close()
    return tables


def primary_key_of(conn, table):
    for info in conn.execute(f"PRAGMA table_info({quote(table)})"):
        if info[5] == 1:
            return info[1]
    return None


def profile(db_path, table):
    """Tablonun satır sayısı ve her sütunun özeti: NULL oranı, farklı değer sayısı, en sık PROFILE_TOP_VALUES değer,
    sayısalsa min ve max."""
    conn = connect(db_path)
    try:
        name = quote(table)
        total = conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        columns = []
        for info in conn.execute(f"PRAGMA table_info({name})").fetchall():
            col = quote(info[1])
            non_null, distinct = conn.execute(f"SELECT COUNT({col}), COUNT(DISTINCT {col}) FROM {name}").fetchone()
            top_values = conn.execute(f"SELECT {col}, COUNT(*) AS n FROM {name} WHERE {col} IS NOT NULL "
                                      f"GROUP BY {col} ORDER BY n DESC, {col} LIMIT ?",
                                      (PROFILE_TOP_VALUES,)).fetchall()
            low, high = conn.execute(f"SELECT MIN({col}), MAX({col}) FROM {name} "
                                     f"WHERE typeof({col}) IN ('integer', 'real')").fetchone()
            columns.append({"name": info[1], "type": info[2], "null_ratio": (total - non_null) / total if total else None,
                            "distinct": distinct, "all_values_shown": distinct <= PROFILE_TOP_VALUES,
                            "top_values": [[value, count] for value, count in top_values], "min": low, "max": high})
    finally:
        conn.close()
    return {"table": table, "row_count": total, "columns": columns}


def descriptions(db_path):
    """Sütun açıklamaları, BIRD'ün database_description/<tablo>.csv dosyalarından: {tablo: {sütun: açıklama}}, küçük
    harfle."""
    found = {}
    for csv_path in sorted((Path(db_path).parent / "database_description").glob("*.csv")):
        raw = csv_path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252")  # BIRD'deki birkaç CSV Windows kodlamasıyla kaydedilmiş
        columns = {}
        for row in csv.DictReader(io.StringIO(text)):
            name = clean(row.get("original_column_name")).lower()
            if name:
                columns[name] = describe(row)
        found[csv_path.stem.lower()] = columns
    return found


def describe(row):
    """Açıklama satırı: tam ad, anlamı ve değer açıklaması; birbirini tekrar edenler yazılmaz."""
    original = clean(row.get("original_column_name"))
    full_name = clean(row.get("column_name"))
    meaning = clean(row.get("column_description"))
    values = clean(row.get("value_description"))
    parts = []
    if full_name and full_name.lower() != original.lower():
        parts.append(full_name)
    if meaning and meaning.lower() not in (original.lower(), full_name.lower()):
        parts.append(meaning)
    if values and values.lower().rstrip(".") not in meaning.lower():
        parts.append(f"value description: {values}")
    return ". ".join(part.rstrip(".") for part in parts)


def clean(text):
    return " ".join((text or "").split())


if __name__ == "__main__":  # örnek bir veritabanında tablolar, EXPLAIN ve bir SQL'in sonucu
    db_path = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
    print([table["name"] for table in schema(db_path)])
    print(explain(db_path, "SELECT id FROM cars WHERE train_id = 1 AND wheels = 2"))
    print(execute(db_path, "SELECT id FROM cars WHERE train_id = 1 AND wheels = 2", EXPLORE_TIMEOUT_SECONDS))
