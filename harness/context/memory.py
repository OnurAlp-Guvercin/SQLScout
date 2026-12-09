"""Adım 1: memory. Sistemin kendi çözdüğü sorular (soru, evidence, SQL) embedding'leriyle config.MEMORY_DB'ye yazılır;
yeni bir soruya en benzer, doğru çözülmüş olanlar başlangıç bağlamına eklenir. Memory boş başlar."""

import functools
import json
import sqlite3

import mlx.core as mx
import numpy as np
from mlx_lm.models import qwen3
from tokenizers import Tokenizer

import config

MEMORY_MIN_SIMILARITY = 0.7  # BIRD dev soruları arasında 0.7 altı çoğunlukla alakasız, üstü aynı tabloları paylaşıyor


def similar(question, evidence, run):
    """Soruya en benzer, aday olan en fazla MEMORY_EXAMPLES soru (benzerlik en az MEMORY_MIN_SIMILARITY), en benzeri
    başta. Soru daha önce çözüldüyse kendisi de gelir; aynı soru birden çok kez çözüldüyse bir kez."""
    rows = [row for row in read_rows() if is_candidate(row, run)]
    if not rows:
        return []
    vectors = np.stack([np.frombuffer(row["vector"], dtype=np.float32) for row in rows])
    scores = vectors @ embed([text(question, evidence)])[0]  # vektörler normalize: dot product = cosine benzerliği
    found = []
    for number in np.argsort(-scores):
        if scores[number] < MEMORY_MIN_SIMILARITY or len(found) == config.MEMORY_EXAMPLES:
            break
        row = rows[number]
        if all(example["question"] != row["question"] for example in found):
            found.append({"question": row["question"], "evidence": row["evidence"], "sql": row["sql"]})
    return found


def is_candidate(row, run):
    """Train'de gold'a göre doğru olanlar, diğerlerinde evaluation model'in onayladıkları (gold'a bakmak kopya olur).
    Değerlendirmede (run verilince) yalnızca train ve bu koşunun soruları: başka koşuların cevapları sızmasın."""
    good = row["correct"] if row["split"] == "train" else row["label"] == "ok"
    return bool(good) and (run is None or row["split"] == "train" or row["run"] == run)


def add(rows):
    """Satırları ({"question", "evidence", "sql", "split", "run", "correct", "label"}) embed edip yazar."""
    vectors = embed([text(row["question"], row["evidence"]) for row in rows])
    conn = connect()
    for row, vector in zip(rows, vectors):
        conn.execute("INSERT INTO memory VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (row["question"], row["evidence"], row["sql"], row["split"], row["run"], row["correct"],
                      row["label"], vector.astype(np.float32).tobytes()))
    conn.commit()
    conn.close()


def text(question, evidence):
    """Embed edilen metin: soru ve varsa evidence."""
    return f"{question} {evidence or ''}".strip()


def read_rows():
    conn = connect()
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM memory").fetchall()
    conn.close()
    return rows


def connect():
    config.MEMORY_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.MEMORY_DB)
    conn.execute("CREATE TABLE IF NOT EXISTS memory (question TEXT, evidence TEXT, sql TEXT, split TEXT, run TEXT, "
                 "correct INTEGER, label TEXT, vector BLOB)")
    return conn


def embed(texts):
    """Metinlerin normalize embedding'leri (Qwen3-Embedding, MLX ile): metnin son token'ının vektörü."""
    vectors = []
    model, tokenizer = embedding_model()
    for sentence in texts:
        vector = model.model(mx.array([tokenizer.encode(sentence).ids]))[0, -1]
        vector = np.array(vector.astype(mx.float32))
        vectors.append(vector / np.linalg.norm(vector))
    return np.array(vectors)


@functools.lru_cache(maxsize=None)
def embedding_model():
    folder = config.PROJECT_DIR / config.EMBEDDING_MODEL
    model = qwen3.Model(qwen3.ModelArgs.from_dict(json.loads((folder / "config.json").read_text())))
    model.model.load_weights(list(mx.load(str(folder / "model.safetensors")).items()))  # ağırlıklar "model." öneksiz
    return model, Tokenizer.from_file(str(folder / "tokenizer.json"))


if __name__ == "__main__":  # memory'deki satır sayısı ve örnek bir soruya en benzer çözülmüş sorular
    question = "Please list the IDs of all the cars on train no.1 that have 2 wheels."
    evidence = "train no.1 refers to train_id = 1; 2 wheels refers to wheels = 2"
    print(f"{len(read_rows())} satır")
    for example in similar(question, evidence, None):
        print(example)
