"""GRPO'nun soru havuzu: temizlenmiş train'den SFT'de kullanılmayan sorular. SFT'nin soruları training/2_rejection_sampling.py'nin
çıktısındadır. Çıktı jsonl: her satır train.json'daki bir soru; training/4_pass_rate.py ve 5_pass_rate_filter.py okur.
Kullanım: python -m training.3_filter_grpo_data → data/bird/train/grpo.jsonl"""

import gzip
import importlib
import json

import config

rejection_sampling = importlib.import_module("training.2_rejection_sampling")  # adı rakamla başlıyor, import satırı olmaz

OUT_PATH = config.BIRD_TRAIN_DIR / "grpo.jsonl"


def sft_question_ids(path):
    """SFT verisindeki soruların question_id'leri (eval'e ayrılanlar dahil)."""
    ids = set()
    with gzip.open(path, "rt") as file:
        for line in file:
            ids.add(json.loads(line)["question_id"])
    return ids


def unused_questions(questions, used_ids):
    """question_id'si used_ids'te olmayan sorular, dosyadaki sırayla."""
    kept = []
    for question in questions:
        if question["question_id"] not in used_ids:
            kept.append(question)
    return kept


def main():
    questions = json.loads((config.BIRD_TRAIN_DIR / "train.json").read_text())
    used_ids = sft_question_ids(rejection_sampling.OUT_PATH)
    kept = unused_questions(questions, used_ids)
    with open(OUT_PATH, "w") as file:
        for question in kept:
            file.write(json.dumps(question, ensure_ascii=False) + "\n")
    print(f"Train: {len(questions)} soru; SFT'de kullanılan {len(questions) - len(kept)}, kalan {len(kept)}")
    print(f"Yazıldı: {OUT_PATH}")


if __name__ == "__main__":
    main()
