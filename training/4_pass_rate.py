"""DAPO verisi için pass rate: SFT'li agent model, training/3_filter_dapo_data.py'nin seçtiği her soruyu harness'ta temperature 1
ile ROLLOUTS (4) kez çözmeye çalışır; kaçının doğru olduğu (cevabın sonucu gold'unkiyle aynı mı) results/<ad>.jsonl'a yazılır.
Final check'te evaluation model'e gidilmez, hatasız çalışan her cevap onaylanmış sayılır; harness'ın dosyaları değişmez.
Model sunucusunu script kendisi açar ve kapatır; sorular paralel çalışır, sunucu aynı anda gelen istekleri tek batch'te üretir.
Kullanım: python -m training.4_pass_rate [--name <ad>] [--limit n] [--model <klasör>] [--unsolved-in results/<koşu>.jsonl]
→ results/<ad>.jsonl (aynı adla kaldığı yerden sürer); denemelerin konuşmaları experience/<ad>.jsonl'a.
--model başka bir agent model'i ölçer; --unsolved-in yalnızca o koşuda hiç çözülemeyen (0 doğru) soruları alır."""

import argparse
import importlib
import json
import random
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from tqdm import tqdm
from transformers import AutoTokenizer

import config
from experiments import evaluate
from harness import agent, database
from harness.context import prepare
from harness.tools import search_values, submit
from llm import client, prompts

filter_dapo_data = importlib.import_module("training.3_filter_dapo_data")  # adı rakamla başlıyor, import satırı olmaz

MODEL = "models/Qwen3.5-0.8B-sft/merged"
PORT = 8081  # 8080'deki agent model sunucusuyla çakışmasın
ROLLOUTS = 4
TEMPERATURE = 1.0  # her adımda; RL'deki gibi top_p 1.0
TOP_P = 1.0
WORKERS = 16  # aynı anda çözülen soru, yani sunucuya aynı anda giden en fazla istek (32 Metal belleğini dolduruyor)
PROMPT_CACHE_SIZE = 4 * WORKERS  # sunucunun sakladığı konuşma; azsa her turda bütün bağlam yeniden okunur (varsayılan 10)
PROMPT_CONCURRENCY = 8  # aynı anda okunan (prefill) prompt; 16 uzun prompt Metal belleğini dolduruyor
SERVER_START_SECONDS = 300
MAX_RESTARTS = 50  # sunucu düşünce (ör. Metal "Resource limit exceeded") yeniden açılır ve koşu kaldığı yerden sürer
LLM_TIMEOUT_SECONDS = 900  # bir model isteği; WORKERS istek sırada beklerken uzun bağlamlı olan 300 sn'yi aşabiliyor
MAX_PROMPT_TOKENS = 12288  # RLVR'ın (training/rlvr.ipynb) sınırı; daha uzun bağlamlar (works_cycles 34.5K) belleği de dolduruyor
MAX_DATABASE_MB = 500  # RLVR'ın Colab paketine (dapo_data.tar.gz) giren veritabanları
AGENT_MODEL_ERROR = "the agent model gave an error"  # harness/agent.py'nin stop_reason'ı

write_experience = agent.write_experience
experience_lock = threading.Lock()
pending = threading.local()  # her thread'in o an çözdüğü sorunun, henüz yazılmamış denemeleri


def accept_without_review(sql, context):
    """Final check'in ikinci kapısı: evaluation model'e gitmeden onaylanmış sayılır; doğruluğu gold ölçer."""
    return True, ""


def keep_experience(context, result, tags):
    """Denemenin experience log kaydını bekletir: bir sorunun denemeleri soru bitince birlikte yazılır, yarıda kalan
    soru (sunucu düştü) log'da iz bırakmaz."""
    pending.records.append((context, result, tags))


def write_pending_experience():
    """Bekleyen denemeleri yazar; paralel soruların satırları birbirine karışmasın diye aynı anda tek soru."""
    with experience_lock:
        for record in pending.records:
            write_experience(*record)


def use_rollout_settings(model=MODEL):
    """Bu koşuya özgü ayarlar, yalnızca bu süreçte. Memory kapalı: rollout'lar ne benzer soru görür ne memory'ye yazılır."""
    config.AGENT_MODEL = model
    config.AGENT_MODEL_URL = f"http://127.0.0.1:{PORT}/v1"
    config.EVALUATION_MODEL = "none"  # experience log ve sonuç dosyası final check'te evaluation model olmadığını yazar
    config.MEMORY = False
    client.TEMPERATURE = TEMPERATURE
    client.TOP_P = TOP_P
    client.LLM_TIMEOUT_SECONDS = LLM_TIMEOUT_SECONDS
    agent.RETRY_TEMPERATURE = TEMPERATURE
    submit.evaluate_answer = accept_without_review
    agent.write_experience = keep_experience


def unsolved_ids(path):
    """Bir pass rate sonucunda hiçbir denemesi doğru olmayan soruların question_id'leri."""
    ids = set()
    for line in path.read_text().splitlines()[1:]:  # ilk satır koşunun başlığı
        row = json.loads(line)
        if row["correct"] == 0:
            ids.add(row["question_id"])
    return ids


def load_questions(limit, unsolved_in=None):
    """grpo.json'un DAPO'da kullanılabilecek soruları, veritabanı yollarıyla; seed'le karışık sırada (erken duran koşu da
    bütün veritabanlarından). unsolved_in verilirse yalnızca o sonuçta hiç çözülemeyenler."""
    questions = json.loads(filter_dapo_data.OUT_PATH.read_text())
    if unsolved_in:
        ids = unsolved_ids(unsolved_in)
        questions = [question for question in questions if question["question_id"] in ids]
    random.Random(evaluate.SAMPLE_SEED).shuffle(questions)
    questions = evaluate.sample(questions, limit)
    tokenizer = AutoTokenizer.from_pretrained(config.PROJECT_DIR / config.AGENT_MODEL)
    sizes = {}
    usable = []
    for question in tqdm(questions, desc="bağlam uzunlukları", unit="soru"):
        db_path = evaluate.database_path(question["db_id"], "train")
        if db_path.parent not in sizes:
            sizes[db_path.parent] = sum(file.stat().st_size for file in db_path.parent.rglob("*") if file.is_file())
        if sizes[db_path.parent] > MAX_DATABASE_MB * 1e6:
            continue
        question["db_path"] = str(db_path)
        if prompt_tokens(tokenizer, question) <= MAX_PROMPT_TOKENS:
            usable.append(question)
    print(f"{len(questions)} sorudan {len(usable)}'i DAPO'da kullanılabilir (veritabanı ≤ {MAX_DATABASE_MB} MB, "
          f"bağlam ≤ {MAX_PROMPT_TOKENS} token)")
    return usable


def prompt_tokens(tokenizer, question):
    """Agent model'in ilk gördüğü metnin (sistem prompt'u, tool tanımları, adım 1'in bağlamı) token sayısı."""
    messages = [{"role": "system", "content": prompts.AGENT},
                {"role": "user", "content": prepare.build_context(question["question"], question["evidence"],
                                                                  question["db_path"])}]
    return len(tokenizer.apply_chat_template(messages, tools=prompts.TOOLS, add_generation_prompt=True, tokenize=True,
                                             return_dict=False))


def prepare_databases(questions):
    """Column profile'ları ve değer index'i veritabanı başına bir kez, sırayla kurulur: paralel sorular aynı dosyayı
    birlikte yazmasın."""
    for db_path in tqdm(sorted({question["db_path"] for question in questions}), desc="veritabanları", unit="db"):
        prepare.load_profiles(db_path, database.schema(db_path))
        search_values.index_path(db_path)


def start_server(log_path):
    """mlx_lm.server'ı agent model'le açar ve cevap verene kadar bekler; çıktısı log_path'e gider."""
    command = [sys.executable, "-m", "mlx_lm.server", "--model", config.AGENT_MODEL, "--port", str(PORT),
               "--chat-template-args", '{"enable_thinking":false}', "--decode-concurrency", str(WORKERS),
               "--prompt-concurrency", str(PROMPT_CONCURRENCY), "--prompt-cache-size", str(PROMPT_CACHE_SIZE)]
    server = subprocess.Popen(command, stdout=open(log_path, "a"), stderr=subprocess.STDOUT, cwd=config.PROJECT_DIR)
    deadline = time.monotonic() + SERVER_START_SECONDS
    while True:
        try:
            urllib.request.urlopen(f"{config.AGENT_MODEL_URL}/models", timeout=5)
            return server
        except OSError:
            if server.poll() is not None or time.monotonic() > deadline:
                server.terminate()
                raise SystemExit(f"Model sunucusu açılamadı; çıktısı: {log_path}")
            time.sleep(2)


def solve(question, run):
    """Bir soruyu ROLLOUTS kez çözer ve her cevabı gold'a göre puanlar. Return: sonuç dosyasının bir satırı. Agent model
    cevap vermezse (sunucu düştü) hata verir: o sorunun ne satırı ne denemeleri yazılır."""
    start = time.monotonic()
    pending.records = []
    gold = evaluate.run_gold(question)

    def check(sql):
        return evaluate.is_correct(question["db_path"], sql, gold)

    rollouts = []
    for number in range(ROLLOUTS):
        tags = {"split": "train", "dataset": "bird", "question_id": question["question_id"], "gold_sql": question["SQL"],
                "run": run, "rollout": number}
        answer = agent.answer_question(question["question"], question["evidence"], question["db_path"], tags, check)
        if (answer["stop_reason"] or "").startswith(AGENT_MODEL_ERROR):
            raise RuntimeError(answer["stop_reason"])
        rollouts.append({"sql": answer["sql"], "label": answer["label"], "correct": bool(answer["correct"]),
                         "tool_calls": answer["tool_calls"], "stop_reason": answer["stop_reason"],
                         "completion_tokens": answer["completion_tokens"]})
    row = {"question_id": question["question_id"], "db_id": question["db_id"],
           "correct": sum(rollout["correct"] for rollout in rollouts), "rollouts": rollouts,
           "seconds": round(time.monotonic() - start, 2)}
    if not gold["ok"]:
        row["gold_error"] = gold["error"]
    write_pending_experience()
    return row


def save_row(row, out_path, rows):
    """Biten sorunun satırını sonuç dosyasına ve rows'a ekler."""
    with open(out_path, "a") as out:
        out.write(json.dumps(row, ensure_ascii=False) + "\n")
    rows.append(row)


def run_until_server_dies(questions, header, out_path, rows, log_path):
    """Soruları sunucuyla çözer, biten her soruyu kaydeder. Return: sunucu düştüyse hatası, yoksa None. Çıkarken (bitiş,
    sunucu düşmesi, Ctrl+C) sıradaki sorular iptal edilir, sunucu kapanır; o an çözülen sorular modele ulaşamayıp biter."""
    server = start_server(log_path)
    pool = ThreadPoolExecutor(WORKERS)
    futures = [pool.submit(solve, question, header["run"]) for question in questions]
    saved = set()
    try:
        progress = tqdm(as_completed(futures), total=len(futures), desc="sorular", unit="soru")
        for future in progress:
            save_row(future.result(), out_path, rows)
            saved.add(future)
            progress.set_postfix(doğru=f"{sum(r['correct'] for r in rows) / (ROLLOUTS * len(rows)):.0%}")
    except RuntimeError as error:
        return str(error)
    finally:
        server.terminate()
        server.wait()
        pool.shutdown(wait=True, cancel_futures=True)  # eski thread'ler yeni sunucuya istek atmasın
        for future in futures:  # sunucu düşerken bitmiş sorular da kaybolmasın
            if future not in saved and future.done() and not future.cancelled() and future.exception() is None:
                save_row(future.result(), out_path, rows)
    return None


def summary(rows):
    """ROLLOUTS denemenin kaçı doğru: her sayı için soru sayısı ve rollout'ların ortalama doğruluğu."""
    counts = [0] * (ROLLOUTS + 1)
    for row in rows:
        counts[row["correct"]] += 1
    for correct, count in enumerate(counts):
        print(f"{correct}/{ROLLOUTS} doğru: {count:5d} soru")
    average = sum(row["correct"] for row in rows) / (ROLLOUTS * len(rows))
    print(f"{len(rows)} soru; rollout doğruluğu %{100 * average:.1f}; 1–{ROLLOUTS - 1} arası: "
          f"{sum(counts[1:ROLLOUTS])} soru")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", help="verilmezse pass_rate ve başlama zamanı; aynı adla koşu kaldığı yerden sürer")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--model", default=MODEL, help="ölçülen agent model'in klasörü")
    parser.add_argument("--unsolved-in", type=Path, help="yalnızca bu pass rate sonucunda 0 doğru olan sorular")
    args = parser.parse_args()
    args.name = args.name or f"pass_rate_{time.strftime('%Y%m%d_%H%M%S')}"
    args.split = "train"
    use_rollout_settings(args.model)

    questions = load_questions(args.limit, args.unsolved_in)
    out_path = config.RESULTS_DIR / f"{args.name}.jsonl"
    header = evaluate.experiment_header(args, len(questions))
    for name in ("ROLLOUTS", "TEMPERATURE", "TOP_P", "LLM_TIMEOUT_SECONDS", "MAX_PROMPT_TOKENS",
                 "MAX_DATABASE_MB"):
        header["config"][f"training.pass_rate.{name}"] = globals()[name]
    header["config"]["training.pass_rate.MODEL"] = args.model
    if args.unsolved_in:
        header["config"]["training.pass_rate.UNSOLVED_IN"] = args.unsolved_in.name
    header.update({"system": "pass_rate", "questions": filter_dapo_data.OUT_PATH.name, "workers": WORKERS})
    # Denemeler kendi experience log'una: Nemotron'un ve diğer koşuların kayıtlarına (experience/log.jsonl) karışmaz.
    # Başlığın config'inden sonra değişir; böylece aynı adla sürdürülen koşu ayar değişikliği sayılmaz.
    config.EXPERIENCE_LOG = config.EXPERIENCE_LOG.parent / f"{args.name}.jsonl"
    header["experience_log"] = str(config.EXPERIENCE_LOG.relative_to(config.PROJECT_DIR))
    is_new = not out_path.exists()
    header, rows = evaluate.resume(out_path, header, evaluate.SETUP_KEYS)
    answered = {row["question_id"] for row in rows}
    questions = [question for question in questions if question["question_id"] not in answered]
    if not questions:
        print(f"{out_path.name}: çözülecek soru kalmadı.")
        summary(rows)
        return

    prepare_databases(questions)
    if is_new:
        out_path.write_text(json.dumps(header) + "\n")
    signal.signal(signal.SIGTERM, signal.default_int_handler)  # kill de Ctrl+C gibi temiz kapansın
    log_path = config.RESULTS_DIR / f"{args.name}.server.log"
    try:
        for restart in range(MAX_RESTARTS + 1):
            error = run_until_server_dies(questions, header, out_path, rows, log_path)
            if error is None:
                break
            answered = {row["question_id"] for row in rows}
            questions = [question for question in questions if question["question_id"] not in answered]
            print(f"Sunucu düştü ({error[:120]}); yeniden açılıyor ({restart + 1}/{MAX_RESTARTS}), "
                  f"{len(questions)} soru kaldı", flush=True)
        else:
            raise SystemExit(f"Sunucu {MAX_RESTARTS} kez düştü, koşu durdu (aynı adla sürdürülebilir).")
    except KeyboardInterrupt:
        raise SystemExit(f"Durduruldu; {len(rows)} soru {out_path.name}'da (aynı adla sürdürülebilir).")
    summary(rows)
    print(f"Sonuç: {out_path}")


if __name__ == "__main__":
    main()
