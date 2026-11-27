"""Base: tool'suz tek SQL. Model adım 1'in bağlamını görür ve tek seferde bir SQL yazar (temperature 0); agent loop,
tool ve final check yoktur. Agentic sistem bununla karşılaştırılır; sonuç dosyası evaluate.py'ninkiyle aynı
biçimdedir, report.py ikisini de okur.
Kullanım: python -m experiments.baseline --name <deney> [--model <model>] [--limit n] → results/<deney>.jsonl"""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor

import config
from experiments import evaluate, report
from harness.agent import clean_sql
from harness.context import prepare
from llm import client, prompts


def answer(question, model):
    """Bir soruyu tek SQL'le cevaplar ve puanlar. Return: sonuç dosyasının bir satırı."""
    start = time.monotonic()
    context = prepare.build_context(question["question"], question["evidence"], question["db_path"])
    messages = [{"role": "system", "content": prompts.WRITE_SQL}, {"role": "user", "content": context}]
    try:
        reply = client.chat(messages, temperature=0, model=model)
        sql = extract_sql(reply["text"])
        gold = evaluate.run_gold(question)
        correct = evaluate.is_correct(question["db_path"], sql, gold)
    except Exception as error:  # ör. API birkaç denemeye rağmen cevap vermedi: soru yanlış sayılır, koşu sürer
        return {"question_id": question["question_id"], "db_id": question["db_id"], "sql": None, "correct": False,
                "error": str(error), "seconds": round(time.monotonic() - start, 2)}
    row = {"question_id": question["question_id"], "db_id": question["db_id"], "sql": sql,
           "correct": correct,
           "prompt_tokens": reply["prompt_tokens"], "completion_tokens": reply["completion_tokens"],
           "retries": reply.get("retries") or 0, "seconds": round(time.monotonic() - start, 2)}
    if not gold["ok"]:
        row["gold_error"] = gold["error"]
    return row


def extract_sql(text):
    """Modelin cevabındaki ilk ``` bloğunun içi (kapanmamışsa metnin sonuna kadar); blok yoksa cevabın tamamı."""
    start = text.find("```")
    return clean_sql(text[start:] if start >= 0 else text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--model", choices=config.MODELS, default=config.AGENT_MODEL)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    questions = evaluate.sample(evaluate.load_questions(), args.limit)
    start = time.monotonic()
    with ThreadPoolExecutor(config.EVAL_WORKERS) as pool:
        rows = list(pool.map(lambda question: answer(question, args.model), questions))
    header = {"experiment": args.name, "dataset": "bird", "split": "dev", "limit": args.limit,
              "question_count": len(rows), "system": "baseline", "code": evaluate.code_version(), "model": args.model, "temperature": 0,
              "prompt": prompts.WRITE_SQL}
    config.RESULTS_DIR.mkdir(exist_ok=True)
    out_path = config.RESULTS_DIR / f"{args.name}.jsonl"
    with open(out_path, "w") as out:
        out.write(json.dumps(header) + "\n")
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    report.summary(rows, time.monotonic() - start)
    print(f"Sonuç: {out_path}")


if __name__ == "__main__":
    main()
