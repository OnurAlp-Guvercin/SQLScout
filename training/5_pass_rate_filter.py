"""GRPO verisi: pass rate filtresi. training/4_pass_rate.py'nin sonucundan SFT'li modelin bazen çözdüğü (N rollout'un 1..N-1'i
doğru) sorular, kolaydan zora (çok doğrudan az doğruya) sıralı. Her satır train.json'daki bir soru, pass_rate eklenmiş.
Kullanım: python -m training.5_pass_rate_filter [results/training/<koşu>.jsonl] [--out <dosya>]
→ data/bird/train/grpo_pass_rate_filtered.jsonl.gz; dosya varsa üzerine yazılmaz, sonuna _2, _3... eklenir."""

import argparse
import gzip
import json
from pathlib import Path

import config

RESULT_PATH = config.RESULTS_DIR / "training" / "pass_rate_sft.jsonl"
QUESTIONS_PATH = config.BIRD_TRAIN_DIR / "grpo.jsonl"
OUT_PATH = config.BIRD_TRAIN_DIR / "grpo_pass_rate_filtered.jsonl.gz"


def read_result(path):
    """Sonuç dosyasının rollout sayısı ve soru satırları."""
    lines = path.read_text().splitlines()
    header = json.loads(lines[0])
    rollouts = header["config"]["training.pass_rate.ROLLOUTS"]
    rows = []
    for line in lines[1:]:
        rows.append(json.loads(line))
    return rollouts, rows


def learnable_questions(questions, rows, rollouts):
    """1..rollouts-1 kez çözülen sorular, kolaydan zora; eşitlikte grpo.jsonl'daki sıra."""
    correct_by_id = {}
    for row in rows:
        correct_by_id[row["question_id"]] = row["correct"]
    by_id = {}
    for question in questions:
        by_id[question["question_id"]] = question
    missing = set(correct_by_id) - set(by_id)
    if missing:
        raise SystemExit(f"Sonuçtaki {len(missing)} soru {QUESTIONS_PATH.name}'da yok (ör. {sorted(missing)[:5]})")

    kept = []
    for question in questions:
        correct = correct_by_id.get(question["question_id"])
        if correct is not None and 0 < correct < rollouts:
            kept.append({**question, "pass_rate": correct / rollouts})
    kept.sort(key=lambda question: -question["pass_rate"])  # sort sırayı korur: eşitlikte dosya sırası kalır
    return kept


def free_path(path):
    """path yoksa kendisi; varsa adının sonuna _2, _3... eklenmiş ilk boş dosya (veri dosyasının üzerine yazılmaz)."""
    stem = path.name.removesuffix(".jsonl.gz")
    number = 2
    while path.exists():
        path = path.with_name(f"{stem}_{number}.jsonl.gz")
        number += 1
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("result", nargs="?", type=Path, default=RESULT_PATH)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()
    args.out = free_path(args.out)

    rollouts, rows = read_result(args.result)
    questions = []
    with open(QUESTIONS_PATH) as file:
        for line in file:
            questions.append(json.loads(line))
    kept = learnable_questions(questions, rows, rollouts)
    with gzip.open(args.out, "wt") as file:
        for question in kept:
            file.write(json.dumps(question, ensure_ascii=False) + "\n")

    print(f"{len(rows)} soru ölçüldü, {rollouts} rollout; 1–{rollouts - 1} doğru olan {len(kept)} soru kaldı")
    for correct in range(rollouts - 1, 0, -1):
        count = sum(1 for question in kept if question["pass_rate"] == correct / rollouts)
        print(f"  {correct}/{rollouts} doğru: {count:5d} soru")
    print(f"Yazıldı: {args.out}")


if __name__ == "__main__":
    main()
