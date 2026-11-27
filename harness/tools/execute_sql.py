"""Adım 4–6: execute_sql tool'u. SQL önce ucuz kontrollerden geçer (pre-check), sonra çalıştırılır ya da cache'ten
gelir; sonuç agent'ın okuyacağı metne çevrilir. Final check de SQL'i run_sql ile çalıştırır."""

import re
import sys

import config
from harness import database
from harness.state import Context

SHOWN_ROWS = 20  # agent'ın gördüğü en fazla satır
SHOWN_CELL_CHARS = 100  # agent'ın gördüğü hücre başına en fazla karakter

EMPTY_HINT = "If the query filters on a text value, check how that value is written with search_values."
TRIMMED_HINT = ("You do not need to see every row: if this query answers the question, submit it as it is; the answer "
                "keeps all rows.")
TIMEOUT_HINT = (f"Exploration queries may run {database.EXPLORE_TIMEOUT_SECONDS} seconds. If this query answers the "
                f"question, you can submit it: a submitted query may run {database.ANSWER_TIMEOUT_SECONDS} seconds.")


def run(sql, context):
    """Agent execute_sql(sql) çağırınca. Return: agent'a gidecek metin, ör. "Columns: id\n358 rows (first 20 shown):
    ..." ya da pre-check notu."""
    note = check(context.db_path, sql)  # adım 5
    if note:
        return note
    result = run_sql(sql, context)  # adım 6
    text = format_result(result)
    if result["timed_out"] and sql_key(sql) not in context.cache:  # submit edilirse daha uzun çalışabilir
        text += " " + TIMEOUT_HINT
    return text


def check(db_path, sql):
    """Pre-check: sorun yoksa None, varsa agent'a dönecek not. Salt okuma mı, EXPLAIN geçiyor mu?"""
    if not database.is_read_only(sql):
        return "Rejected: only read-only queries that start with SELECT or WITH can be run."
    plan = database.explain(db_path, sql)
    if not plan["ok"]:
        return f"Rejected before running: {plan['error']}" + column_hint(db_path, sql, plan["error"])
    return None


def column_hint(db_path, sql, error):
    """Olmayan sütun hatasına düzeltmek için gereken bilgi: o adda sütunu olan tablolar ve sorgudaki tabloların gerçek
    sütunları. Ör. "no such column: T1.town" → ". Tables in your query and their columns: items: id, city, price"."""
    if not error.startswith("no such column:"):
        return ""
    name = error.split(":", 1)[1].split(" - should this be")[0].strip()
    column = name.rpartition(".")[2].strip("`\"[]").lower()
    tables = database.schema(db_path)
    having, used = [], []
    words = set(re.findall(r"\w+", sql.lower()))
    for table in tables:
        if any(info["name"].lower() == column for info in table["columns"]):
            having.append(database.show_name(table["name"]))
        if table["name"].lower() in words or database.show_name(table["name"]).lower() in sql.lower():
            columns = ", ".join(database.show_name(info["name"]) for info in table["columns"])
            used.append(f"{database.show_name(table['name'])}: {columns}")
    hint = f". A column with this name exists in: {', '.join(having)}" if having else ""
    if not used:
        return hint + ". Table and column names are listed in the schema at the start."
    return hint + ". Tables in your query and their columns: " + "; ".join(used) + "."


def run_sql(sql, context, answer=False):
    """Gerçek sonuç: aynı SQL bu soruda daha önce çalıştıysa cache'ten. Keşif sorguları EXPLORE_TIMEOUT_SECONDS, submit
    edilen sorgu (answer) ANSWER_TIMEOUT_SECONDS çalışabilir; keşifte zaman aşımına uğrayan sorgu cache'e girmez."""
    key = sql_key(sql)
    if key in context.cache:
        return context.cache[key]
    timeout = database.ANSWER_TIMEOUT_SECONDS if answer else database.EXPLORE_TIMEOUT_SECONDS
    result = database.execute(context.db_path, sql, timeout)
    context.stats["executions"] += 1
    if answer or not result["timed_out"]:
        context.cache[key] = result
    return result


def sql_key(sql):
    """Cache'in ve tekrar kuralının key'i: boşlukları sadeleştirilmiş, sondaki ';' atılmış SQL. Metin değerlerinin
    ('A  B') içindeki boşluklar olduğu gibi kalır: orada boşluk sonucu değiştirir."""
    parts = re.split(r"('(?:[^']|'')*')", sql.strip().rstrip(";"))
    for number in range(0, len(parts), 2):  # çift sıradakiler metin değeri değil
        parts[number] = " ".join(parts[number].split())
    return "".join(parts).strip()


def has_rows(result):
    """Sonuç gerçekten dolu mu? Tek satırı yalnızca 0 ya da NULL olan sonuç (ör. yanlış yazılmış bir değerle COUNT(*))
    boş sayılır."""
    if not result["ok"] or result["row_count"] == 0:
        return False
    if result["row_count"] == 1:
        return any(value is not None and value != 0 for value in result["rows"][0])
    return True


def format_result(result, hint=True):
    """Sonucu metne çevirir: sütunlar, satır sayısı ve en fazla SHOWN_ROWS satır ya da hata. hint: agent'a notlar (boş
    sonuçta search_values, kırpılmış sonuçta "hepsini görmeden submit edebilirsin"); evaluation model notsuz görür."""
    if not result["ok"]:
        return f"Error: {result['error']}"
    lines = [f"Columns: {', '.join(result['columns'])}"]
    if result["row_count"] == 0:
        lines.append("No rows: the result is empty." + (" " + EMPTY_HINT if hint else ""))
        return "\n".join(lines)
    rows = result["rows"][:SHOWN_ROWS]
    shown = f" (first {len(rows)} shown)" if len(rows) < result["row_count"] else ""
    lines.append(f"{result['row_count']} rows{shown}:")
    for row in rows:
        lines.append(" | ".join(cell_text(value) for value in row))
    if hint and shown:
        lines.append(TRIMMED_HINT)
    if hint and not has_rows(result):
        lines.append("The result is only 0 or NULL. " + EMPTY_HINT)
    return "\n".join(lines)


def cell_text(value):
    """Hücre metni; SHOWN_CELL_CHARS'tan uzunsa kesilir."""
    text = "NULL" if value is None else str(value)
    return text[:SHOWN_CELL_CHARS] + "..." if len(text) > SHOWN_CELL_CHARS else text


if __name__ == "__main__":  # python harness/tools/execute_sql.py ["SQL"]: agent'ın göreceği metin, örnek bir veritabanında
    db_path = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
    sql = sys.argv[1] if len(sys.argv) > 1 else "SELECT id FROM cars WHERE train_id = 1 AND wheels = 2"
    print(run(sql, Context("", "", str(db_path))))
