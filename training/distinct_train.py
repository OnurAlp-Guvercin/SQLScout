"""Eğitim verisi toplamadan önce, bir kez: temizlenmiş train'den (clean_bird) birbirine en az benzeyen soruları seçip ayrı
bir dosyaya yazar (config.TRAIN_QUESTIONS); train.json olduğu gibi kalır. Her veritabanından sorularının
TRAIN_DISTINCT_RATIO'su seçilir: ilk soru alınır, sonra her adımda seçilmişlere en az benzeyen soru eklenir (farthest
point sampling). Benzerlik, memory'nin embedding modeliyle soru + evidence metninden ölçülür.
Kullanım: python -m training.distinct_train"""

import json
import math

import numpy as np

import config
from harness.context import memory

TRAIN_DISTINCT_RATIO = 0.25  # her veritabanından birbirine en az benzeyen soruların bu oranı seçilir


def pick_distinct(vectors, count):
    """Birbirine en az benzeyen count satırın sırası. vectors normalize: dot product = cosine benzerliği.
    closest: her sorunun seçilmiş sorulara en yüksek benzerliği; seçilmiş sorunun kendisine benzerliği 1 olduğu için
    tekrar seçilmez. Ör. üç neredeyse aynı soru ve bir farklı soru, count = 2 → ilki ve farklı olan."""
    chosen = [0]
    closest = vectors @ vectors[0]
    while len(chosen) < count:
        number = int(np.argmin(closest))
        chosen.append(number)
        closest = np.maximum(closest, vectors @ vectors[number])
    return sorted(chosen)


def mean_closest(vectors):
    """Her sorunun kendisi dışındaki en benzer soruya benzerliğinin ortalaması: ne kadar düşükse sorular o kadar farklı."""
    if len(vectors) < 2:
        return None
    similarities = vectors @ vectors.T
    np.fill_diagonal(similarities, -1)
    return float(similarities.max(axis=1).mean())


def main():
    questions = json.loads((config.BIRD_TRAIN_DIR / "train.json").read_text())
    by_database = {}
    for question in questions:
        by_database.setdefault(question["db_id"], []).append(question)
    kept, before, after = [], [], []
    for group in by_database.values():
        vectors = memory.embed([memory.text(question["question"], question["evidence"]) for question in group])
        chosen = pick_distinct(vectors, math.ceil(len(group) * TRAIN_DISTINCT_RATIO))
        for number in chosen:
            kept.append(group[number])
        before.append(mean_closest(vectors))
        after.append(mean_closest(vectors[chosen]))
    kept.sort(key=lambda question: question["question_id"])
    config.TRAIN_QUESTIONS.write_text(json.dumps(kept, indent=4, ensure_ascii=False))
    print(f"train: {len(questions)} soru → {len(kept)} seçildi ({len(by_database)} veritabanı)")
    print(f"en benzer soruya ortalama benzerlik: hepsi {np.mean([v for v in before if v]):.3f}, "
          f"seçilenler {np.mean([v for v in after if v]):.3f}")


if __name__ == "__main__":
    main()
