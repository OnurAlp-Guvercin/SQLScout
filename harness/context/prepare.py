"""Adım 1: başlangıç bağlamı. Şemayı, sütun açıklamalarını, foreign key'leri, column profile'ları, varsa memory'den
benzer soruları, evidence'ı ve soruyu tek metinde birleştirir.
Denemek için: python harness/context/prepare.py [<sqlite yolu> "soru" ["evidence"]] (verilmezse örnek soru)"""

import json
import sys
from pathlib import Path

import config
from harness import database
from harness.database import show_name
from llm import prompts

PROFILE_VALUE_MAX_CHARS = 40
PROFILE_UNIQUE_RATIO = 0.9  # farklı değer sayısı dolu satırların en az bu oranıysa sütun neredeyse tekil (ID, isim)
PROFILE_UNIQUE_VALUES = 3  # neredeyse tekil metin sütunlarında gösterilen örnek değer sayısı (token tasarrufu)


def build_context(question, evidence, db_path, examples=()):
    """Agent'ın ilk göreceği metin: tablolar, foreign key'ler, benzer sorular (examples), evidence, soru (en sonda)."""
    tables = database.schema(db_path)
    profiles = load_profiles(db_path, tables)
    descriptions = database.descriptions(db_path)
    lines = ["Database schema (SQLite):", ""]
    foreign_keys = []
    for table in tables:
        lines += table_lines(table, profiles[table["name"]], descriptions.get(table["name"].lower(), {})) + [""]
        for fk in table["foreign_keys"]:
            foreign_keys.append(f"- {show_name(table['name'])}.{show_name(fk['column'])} = "
                                f"{show_name(fk['ref_table'])}.{show_name(fk['ref_column'])}")
    if foreign_keys:
        lines += ["Foreign keys:"] + foreign_keys + [""]
    if examples:
        lines += [prompts.MEMORY_NOTE, ""]
        for number, example in enumerate(examples, start=1):
            lines.append(f"{number}. Question: {example['question']}")
            if example["evidence"]:
                lines.append(f"   Evidence: {example['evidence']}")
            lines += [f"   SQL: {example['sql']}", ""]
    if evidence:
        lines.append(f"Evidence: {evidence}")
    lines.append(f"Question: {question}")
    return "\n".join(lines)


def table_lines(table, profile, descriptions):
    """"Table gender (3 rows)" başlığı ve her sütun için bir satır."""
    primary_keys = [column["name"] for column in table["columns"] if column["primary_key"]]
    lines = [f"Table {show_name(table['name'])} ({profile['row_count']} rows)"]
    for column in profile["columns"]:
        description = descriptions.get(column["name"].strip().lower(), "")
        lines.append(column_line(column, column["name"] in primary_keys, description, profile["row_count"]))
    return lines


def column_line(column, is_primary_key, description, row_count):
    """Ör. "- gender TEXT; the gender of the superhero; all values: 'Female', 'Male', 'N/A'". Sayısal sütunlarda aralık,
    metin sütunlarında değerler: neredeyse her satırı farklı olanlarda (isimler) yalnızca birkaçı, çoğu uzun serbest
    metin olanlarda (yorumlar) hiçbiri."""
    parts = [f"- {show_name(column['name'])} {column['type']}" + (", primary key" if is_primary_key else "")]
    if description:
        parts.append(description)
    if column["min"] is not None:
        parts.append(f"range: {column['min']} to {column['max']}")
    elif column["top_values"] and not is_long_text(column):
        values = column["top_values"]
        if not column["all_values_shown"] and is_near_unique(column, row_count):
            values = values[:PROFILE_UNIQUE_VALUES]
        label = "all values: " if column["all_values_shown"] else "e.g. "
        parts.append(label + ", ".join(show_value(value) for value, _ in values))
    return "; ".join(parts)


def is_long_text(column):
    """Değerlerinin çoğu PROFILE_VALUE_MAX_CHARS'tan uzun mu?"""
    long_values = [value for value, _ in column["top_values"]
                   if isinstance(value, str) and len(value) > PROFILE_VALUE_MAX_CHARS]
    return len(long_values) > len(column["top_values"]) / 2


def is_near_unique(column, row_count):
    """Farklı değer sayısı dolu satırların en az PROFILE_UNIQUE_RATIO'su mu (ör. isimler, kodlar)?"""
    filled = row_count * (1 - (column["null_ratio"] or 0))
    return filled > 0 and column["distinct"] >= PROFILE_UNIQUE_RATIO * filled


def show_value(value):
    """Metinler tırnak içinde ve PROFILE_VALUE_MAX_CHARS'ta kırpılmış, sayılar olduğu gibi."""
    if not isinstance(value, str):
        return str(value)
    if len(value) > PROFILE_VALUE_MAX_CHARS:
        value = value[:PROFILE_VALUE_MAX_CHARS] + "..."
    return "'" + value.replace("\n", "\\n") + "'"


def load_profiles(db_path, tables):
    """Column profile'lar her veritabanı için bir kez hesaplanır, data/prepared/<db_id>/profiles.json'da saklanır."""
    path = config.PREPARED_DIR / Path(db_path).stem / "profiles.json"
    if not path.exists():
        profiles = {table["name"]: database.profile(db_path, table["name"]) for table in tables}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(profiles, ensure_ascii=False, default=lambda blob: f"<{len(blob)} byte blob>"))
    return json.loads(path.read_text())


if __name__ == "__main__":  # argument verilmezse örnek bir train sorusu
    db_path = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
    question = "Please list the IDs of all the cars on train no.1 that have 2 wheels."
    evidence = "train no.1 refers to train_id = 1; 2 wheels refers to wheels = 2"
    if len(sys.argv) > 2:
        db_path, question = sys.argv[1], sys.argv[2]
        evidence = sys.argv[3] if len(sys.argv) > 3 else ""
    print(build_context(question, evidence, db_path))
