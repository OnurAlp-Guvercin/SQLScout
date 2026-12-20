"""BIRD dev'i (ya da eğitim verisi toplamak için train'i) çalıştırır, BIRD kuralıyla puanlar (result key) ve sonucu
results/test_results/<deney>.jsonl'a yazar (soru dosyası data/bird/train/ altındaysa eğitim verisi toplanır, sonuç
results/training/'e).
Her satır bir soru: cevap, puanı ve agent model'in gördüğü konuşmanın tamamı (experience log; eğitim verisi buradan).
Kullanım: python -m experiments.evaluate [--name <deney>] [--questions <json>] [--limit n] [--no-memory]
(--questions: soru dosyası, ör. data/bird/dev/test_220.json ya da data/bird/train/train.json; --limit n: soruların
sabit bir örneklemi; aynı n hep aynı soruları seçer). Sorular sırayla çalışır. Ad verilmezse
koşunun adı split ve başlama zamanıdır; aynı adla yeniden başlatılan koşu kaldığı yerden sürer (resume).

source .venv/bin/activate && python -m experiments.evaluate --name deneme_round2_10 --limit 10 --no-memory
"""

import argparse
import hashlib
import json
import os
import random
import subprocess
import time
from pathlib import Path

from tqdm import tqdm

import config
from experiments import report
from harness import agent, database
from harness.context import memory, prepare
from harness.tools import execute_sql, search_values
from llm import client, prompts

# ===== Değiştirilebilir =====
# Argument'sız çalışınca (ör. IDE'de Run) bunlar kullanılır; komut satırında verilen argument bunları ezer.

NAME = "slm"  # --name: koşunun adı; None: split ve başlama zamanı. Aynı adla başlatılan koşu kaldığı yerden sürer
# --questions: soru dosyası (proje köküne göre), ör. "data/bird/dev/test_220.json". data/bird/train/ altındaysa
# (ör. "data/bird/train/train.json") train koşusudur: eğitim verisi toplanır, sonuç results/training/'e gider.
#  data/bird/dev/dev.json
QUESTIONS = "data/bird/dev/test_220.json"
LIMIT = 10  # --limit: soruların sabit bir örneklemi, ör. 10; None: hepsi
MEMORY = True  # False ya da --no-memory: benzer çözülmüş sorular bağlama eklenmez (ablation)

# ===== Sabitler =====

SAMPLE_SEED = 0  # --limit n: soruların bu seed'le seçilmiş sabit bir örneklemi
TEST_RESULTS = "test_results"  # dev ve test seti koşularının sonuçları: results/test_results/
TRAINING_RESULTS = "training"  # eğitim için koşuların (train soruları, pass rate) sonuçları: results/training/
SETUP_KEYS = ("split", "questions", "limit", "config", "prompts")  # aynı adla sürdürülen koşuda bunlar değişmemeli


def split_of(questions_path):
    """Soru dosyası data/bird/train/ altındaysa "train" (eğitim verisi toplanır), değilse "dev"."""
    return "train" if config.BIRD_TRAIN_DIR.resolve() in Path(questions_path).resolve().parents else "dev"


def load_questions(split="dev", questions_file=None):
    """BIRD soruları (temizlenmiş train.json ya da dev.json; questions_file verilirse o dosya, aynı biçimde ve aynı
    split'in veritabanlarıyla); her soru kendi veritabanının yolunu (db_path) da taşır.
    Train'in question_id'lerini training/1_clean_bird.py yazar. train.json veritabanı veritabanı sıralı: train soruları
    SAMPLE_SEED ile karıştırılır, erken duran bir koşunun verisi de bütün veritabanlarından gelir."""
    with open(questions_file or bird_dir(split) / f"{split}.json") as file:
        questions = json.load(file)
    for question in questions:
        question["db_path"] = str(database_path(question["db_id"], split))
    if split == "train":
        random.Random(SAMPLE_SEED).shuffle(questions)
    return questions


def sample(questions, limit):
    """limit soruluk sabit bir örneklem (SAMPLE_SEED ile), veri setindeki sırayla. Soruların hepsi aynı veritabanından
    gelmesin diye ilk n soru değil, örneklem alınır."""
    if limit is None or limit >= len(questions):
        return questions
    chosen = random.Random(SAMPLE_SEED).sample(range(len(questions)), limit)
    return [questions[number] for number in sorted(chosen)]


def resume(path, header, keys):
    """Yarıda kalan koşu (elektrik, uyku, API hatası) aynı adla yeniden başlatılınca kaldığı yerden sürer. Return:
    (header, rows): dosya yoksa verilen header ve [], varsa dosyadaki header ve cevaplanmış satırlar. Ayarlardan biri
    (keys) değiştiyse koşu durur: bir sonuç dosyası tek bir kurulumu anlatır."""
    if not path.exists():
        return header, []
    lines = path.read_text().splitlines()
    old = json.loads(lines[0])
    changed = changed_settings(old, json.loads(json.dumps(header)), keys)
    if changed:
        raise SystemExit(f"{path.name} başka ayarlarla başlamış ({', '.join(changed)} farklı). Kaldığı yerden sürmek "
                         "için ayarları geri al ya da başka bir --name ver.")
    return old, [json.loads(line) for line in lines[1:]]


def changed_settings(old, new, keys):
    """İki header arasında farklı olan ayarların adları, ör. ["AGENT_MODEL", "limit"]."""
    changed = []
    for key in keys:
        if isinstance(old.get(key), dict) and isinstance(new.get(key), dict):
            for name in sorted(set(old[key]) | set(new[key])):
                if old[key].get(name) != new[key].get(name):
                    changed.append(name)
        elif old.get(key) != new.get(key):
            changed.append(key)
    return changed


def bird_dir(split):
    return config.BIRD_TRAIN_DIR if split == "train" else config.BIRD_DEV_DIR


def database_path(db_id, split="dev"):
    return bird_dir(split) / f"{split}_databases" / db_id / f"{db_id}.sqlite"


def run_gold(question):
    """Gold SQL'in sonucu; soru başına bir kez, ana sorgu süre sınırıyla (ANSWER_TIMEOUT_SECONDS). BIRD dev'in en yavaş
    gold'u ~153 sn sürüyor."""
    return database.execute(question["db_path"], question["SQL"], database.ANSWER_TIMEOUT_SECONDS)


def is_correct(db_path, sql, gold):
    """BIRD kuralı: cevabın result key'i gold SQL'inkiyle aynıysa doğru. Gold hata verdiyse hiçbir cevap doğru değil."""
    if not gold["ok"]:
        return False
    answer = database.execute(db_path, sql, database.ANSWER_TIMEOUT_SECONDS)
    return answer["ok"] and answer["result_key"] == gold["result_key"]


def run_one(question, run=None, split="dev"):
    """Bir soruyu cevaplar ve puanlar; sonuç dosyasının bir satırını (konuşma dahil) return eder. Gold SQL yalnızca
    puanlamada kullanılır, agent'a gitmez. run: koşunun adı ve ilk başlama zamanı (header'da; sürdürülen koşu aynısını
    kullanır); memory'de train koşularının ve bu koşunun soruları örnek olur. split: memory'ye yazılır."""
    start = time.monotonic()
    row = {"question_id": question["question_id"], "db_id": question["db_id"], "question": question["question"],
           "evidence": question["evidence"]}
    gold = run_gold(question)
    if not gold["ok"]:
        row["gold_error"] = gold["error"]
    tags = {"split": split, "run": run}

    def check(sql):
        return is_correct(question["db_path"], sql, gold)

    try:
        row.update(agent.answer_question(question["question"], question["evidence"], question["db_path"], tags, check))
        row["correct"] = bool(row["correct"])  # no_answer: None → False
        for evaluation in row["evaluations"]:  # evaluation model'in onayladığı ya da reddettiği SQL doğru muydu?
            same = evaluation["sql"] == row["sql"]  # cevapla aynıysa yeniden çalışmaz
            evaluation["correct"] = row["correct"] if same else check(evaluation["sql"])
    except Exception as error:  # ör. API birkaç denemeye rağmen cevap vermedi; koşu diğer sorularla sürer
        row["correct"] = False
        row["error"] = str(error)
    row["seconds"] = round(time.monotonic() - start, 2)
    return row


def experiment_header(args, question_count):
    """Deneyin ilk satırı. Ayarlar config.py'de ve dosyaların başında durduğu için hepsi tek tek yazılır."""
    settings = {}
    for module in [config, agent, client, database, execute_sql, search_values, prepare, memory]:
        for name, value in vars(module).items():
            if name.isupper() and isinstance(value, (int, float, str, Path)):
                settings[f"{module.__name__}.{name}"] = (os.path.relpath(value, config.PROJECT_DIR)
                                                          if isinstance(value, Path) else value)
    prompt_texts = {name: value for name, value in vars(prompts).items() if name.isupper()}
    return {"experiment": args.name, "run": f"{args.name} {time.strftime('%Y-%m-%d %H:%M:%S')}", "dataset": "bird",
            "split": args.split, "questions": args.questions,
            "limit": args.limit, "question_count": question_count, "code": code_version(), "config": settings,
            "prompts": prompt_texts, "memory_rows": memory_rows()}


def memory_rows():
    """Koşu başlarken memory'deki satır sayısı, split başına (ör. {"train": 812}). Memory koşular boyunca dolduğu için
    sonuç, koşudan önce memory'de ne olduğuna bağlıdır; tekrar üretmek için bu da yazılır."""
    counts = {}
    if config.MEMORY:
        for row in memory.read_rows():
            counts[row["split"]] = counts.get(row["split"], 0) + 1
    return counts


def code_version():
    """Deneyin çalıştığı kod: git commit'i ve commit edilmemiş değişikliklerin (yeni dosyalar dahil) hash'i; değişiklik
    yoksa None. Harness'ın notları da koddadır; aynı commit ve aynı hash aynı kod demektir."""
    def git(*command):
        return subprocess.run(["git", *command], cwd=config.PROJECT_DIR, capture_output=True, text=True).stdout
    not_results = ":(exclude)results"  # sonuç dosyaları kod değil; koşu sürdükçe değişiyorlar
    diff = git("diff", "HEAD", "--", ".", not_results)
    for name in git("ls-files", "--others", "--exclude-standard", "--", ".", not_results).splitlines():  # yeni dosyalar
        diff += name + (config.PROJECT_DIR / name).read_text(errors="replace")
    return {"commit": git("rev-parse", "HEAD").strip(),
            "uncommitted_diff_sha256": hashlib.sha256(diff.encode()).hexdigest() if diff else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", default=NAME, help="verilmezse split ve başlama zamanı; aynı adla koşu sürer")
    parser.add_argument("--questions", default=QUESTIONS, help="soru dosyası, ör. data/bird/dev/test_220.json; "
                                                               "data/bird/train/ altındaysa train koşusu")
    parser.add_argument("--limit", type=int, default=LIMIT)
    parser.add_argument("--no-memory", action="store_true", default=not MEMORY,
                        help="ablation: bağlama benzer çözülmüş sorular eklenmez")
    args = parser.parse_args()
    if args.no_memory:
        config.MEMORY = False  # başlıktaki config'e de böyle yazılır

    questions_path = config.PROJECT_DIR / args.questions
    args.split = split_of(questions_path)
    args.name = args.name or f"{args.split}_{time.strftime('%Y%m%d_%H%M%S')}"
    questions = sample(load_questions(args.split, questions_path), args.limit)
    results_dir = config.RESULTS_DIR / (TRAINING_RESULTS if args.split == "train" else TEST_RESULTS)
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"{args.name}.jsonl"
    is_new = not out_path.exists()
    header, rows = resume(out_path, experiment_header(args, len(questions)), SETUP_KEYS)
    answered = {row["question_id"] for row in rows}
    questions = [question for question in questions if question["question_id"] not in answered]
    if not questions:
        print(f"{out_path.name}: çözülecek soru kalmadı.")
        return

    start = time.monotonic()
    run = header.get("run") or f"{args.name} {time.strftime('%Y-%m-%d %H:%M:%S')}"  # memory'de koşuyu ayırt eder
    with open(out_path, "a") as out:
        if is_new:
            out.write(json.dumps(header) + "\n")
        progress = tqdm(questions, desc="sorular", unit="soru")  # terminalde (stderr) ilerleme çubuğu
        for question in progress:
            row = run_one(question, run, args.split)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            rows.append(row)
            progress.set_postfix(doğru=f"{sum(r['correct'] for r in rows) / len(rows):.0%}")
    report.summary(rows, time.monotonic() - start)  # bütün koşu: sürdürülen koşuda önceki satırlar da
    print(f"Sonuç: {out_path}")


if __name__ == "__main__":
    main()
