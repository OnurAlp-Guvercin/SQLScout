"""BIRD dev'i (ya da eğitim verisi toplamak için train'i) çalıştırır, BIRD kuralıyla puanlar (result key) ve sonucu
results/<deney>.jsonl'a yazar. Experience log'u harness/agent.py yazar; buradan split, question_id ve cevabın doğru olup
olmadığı eklenir.
Kullanım: python -m experiments.evaluate --name <deney> [--split train] [--limit n] [--no-memory]
(--limit n: soruların sabit bir örneklemi; aynı n hep aynı soruları seçer). Sorular sırayla çalışır."""

import argparse
import hashlib
import json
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

SAMPLE_SEED = 0  # --limit n: soruların bu seed'le seçilmiş sabit bir örneklemi


def load_questions(split="dev"):
    """BIRD soruları (temizlenmiş train.json ya da dev.json); her soru kendi veritabanının yolunu (db_path) da taşır.
    Train'in question_id'lerini training/clean_bird.py yazar. train.json veritabanı veritabanı sıralı: train soruları
    SAMPLE_SEED ile karıştırılır, erken duran bir koşunun verisi de bütün veritabanlarından gelir."""
    with open(bird_dir(split) / f"{split}.json") as file:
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


def already_answered(split, name):
    """Experience log'da bu split'te, bu deney adıyla (--name) cevabı yazılmış soruların question_id'leri. Yarıda kalan
    koşu (elektrik, uyku, API hatası) aynı adla yeniden başlatılınca kaldığı yerden sürer; başka adlı bir koşu (ör.
    başka bir modelle) soruları yeniden çözer. Kayıttaki run "<ad> <tarih> <saat>"tir."""
    answered = set()
    if config.EXPERIENCE_LOG.exists():
        for line in config.EXPERIENCE_LOG.read_text().splitlines():
            record = json.loads(line)
            if record.get("split") == split and (record.get("run") or "").rsplit(" ", 2)[0] == name:
                answered.add(record["question_id"])
    return answered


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
    """Bir soruyu cevaplar ve puanlar; sonuç dosyasının bir satırını return eder. Gold SQL yalnızca puanlamada
    kullanılır: agent'a gitmez, experience log'a not olarak yazılır. run: koşunun adı (--name) ve başlama zamanı;
    memory'de train koşularının ve bu koşunun soruları örnek olur. split: experience log'a yazılır; eğitime yalnızca
    train girer."""
    start = time.monotonic()
    row = {"question_id": question["question_id"], "db_id": question["db_id"]}
    gold = run_gold(question)
    if not gold["ok"]:
        row["gold_error"] = gold["error"]
    tags = {"split": split, "dataset": "bird", "question_id": question["question_id"], "gold_sql": question["SQL"],
            "run": run}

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
                settings[f"{module.__name__}.{name}"] = str(value) if isinstance(value, Path) else value
    prompt_texts = {name: value for name, value in vars(prompts).items() if name.isupper()}
    return {"experiment": args.name, "dataset": "bird", "split": args.split,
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
    diff = git("diff", "HEAD")
    for name in git("ls-files", "--others", "--exclude-standard").split():  # henüz git'e eklenmemiş dosyalar
        diff += name + (config.PROJECT_DIR / name).read_text(errors="replace")
    return {"commit": git("rev-parse", "HEAD").strip(),
            "uncommitted_diff_sha256": hashlib.sha256(diff.encode()).hexdigest() if diff else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--split", choices=["dev", "train"], default="dev",
                        help="train: eğitim verisi toplamak için (experience log'a split = train yazılır)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--no-memory", action="store_true", help="ablation: bağlama benzer çözülmüş sorular eklenmez")
    args = parser.parse_args()
    if args.no_memory:
        config.MEMORY = False  # başlıktaki config'e de böyle yazılır

    questions = sample(load_questions(args.split), args.limit)
    if args.split == "train":  # eğitim verisi: bu koşunun experience log'da olan soruları yeniden çözülmez
        answered = already_answered("train", args.name)
        questions = [question for question in questions if question["question_id"] not in answered]
    if not questions:
        print("Çözülecek soru kalmadı.")
        return
    config.RESULTS_DIR.mkdir(exist_ok=True)
    out_path = config.RESULTS_DIR / f"{args.name}.jsonl"

    start = time.monotonic()
    run = f"{args.name} {time.strftime('%Y-%m-%d %H:%M:%S')}"  # aynı adla tekrar koşu öncekinin cevaplarını görmesin
    rows = []
    resume = args.split == "train" and out_path.exists()  # yarıda kalan train koşusu: önceki satırlar silinmez
    with open(out_path, "a" if resume else "w") as out:
        if not resume:
            out.write(json.dumps(experiment_header(args, len(questions))) + "\n")
        progress = tqdm(questions, desc="sorular", unit="soru")  # terminalde (stderr) ilerleme çubuğu
        for question in progress:
            row = run_one(question, run, args.split)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            rows.append(row)
            progress.set_postfix(doğru=f"{sum(r['correct'] for r in rows) / len(rows):.0%}")
    report.summary(rows, time.monotonic() - start)
    print(f"Sonuç: {out_path}")


if __name__ == "__main__":
    main()
