"""DAPO'nun soru havuzu: temizlenmiş train'den SFT'de kullanılmayan sorular. SFT'nin soruları training/2_rejection_sampling.py'nin
çıktısındadır. Çıktı train.json'la aynı biçimdedir; training/4_pass_rate.py okur.
Kullanım: python -m training.3_filter_dapo_data → data/bird/train/dapo.json"""

import gzip
import importlib
import json

import config

rejection_sampling = importlib.import_module("training.2_rejection_sampling")  # adı rakamla başlıyor, import satırı olmaz

OUT_PATH = config.BIRD_TRAIN_DIR / "dapo.json"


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
    OUT_PATH.write_text(json.dumps(kept, indent=4, ensure_ascii=False))
    print(f"Train: {len(questions)} soru; SFT'de kullanılan {len(questions) - len(kept)}, kalan {len(kept)}")
    print(f"Yazıldı: {OUT_PATH}")


if __name__ == "__main__":
    main()
