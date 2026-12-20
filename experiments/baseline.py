"""Base: tool'suz tek SQL. Model adım 1'in bağlamını görür ve tek seferde bir SQL yazar (temperature 0); agent loop,
tool ve final check yoktur. Agentic sistem bununla karşılaştırılır; sonuç dosyası evaluate.py'ninkiyle aynı
biçimdedir, report.py ikisini de okur.
Kullanım: python -m experiments.baseline [--name <deney>] [--model agent|evaluation] [--limit n] → results/test_results/<deney>.jsonl
Ad verilmezse "base_<model>" ve başlama zamanı; aynı adla yeniden başlatılan koşu kaldığı yerden sürer."""

import argparse
import json
import time

import config
from experiments import evaluate, report
from harness.agent import clean_sql
from harness.context import prepare
from llm import client, prompts

SETUP_KEYS = ("split", "limit", "model", "temperature", "prompt")  # aynı adla sürdürülen koşuda bunlar değişmemeli


def answer(question, model, url):
    """Bir soruyu tek SQL'le cevaplar ve puanlar. Return: sonuç dosyasının bir satırı."""
    start = time.monotonic()
    context = prepare.build_context(question["question"], question["evidence"], question["db_path"])
    messages = [{"role": "system", "content": prompts.WRITE_SQL}, {"role": "user", "content": context}]
    try:
        reply = client.chat(messages, model, url, temperature=0)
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
    parser.add_argument("--name", help="verilmezse base_<model> ve başlama zamanı; aynı adla koşu kaldığı yerden sürer")
    parser.add_argument("--model", choices=["agent", "evaluation"], default="agent",
                        help="agent: yerel agent model, evaluation: API'deki evaluation model")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    args.name = args.name or f"base_{args.model}_{time.strftime('%Y%m%d_%H%M%S')}"

    questions = evaluate.sample(evaluate.load_questions(), args.limit)
    if args.model == "agent":
        model, url = config.AGENT_MODEL, config.AGENT_MODEL_URL
    else:
        model, url = config.EVALUATION_MODEL, config.EVALUATION_MODEL_URL
    header = {"experiment": args.name, "dataset": "bird", "split": "dev", "limit": args.limit,
              "question_count": len(questions), "system": "baseline", "code": evaluate.code_version(), "model": model,
              "temperature": 0, "prompt": prompts.WRITE_SQL}
    results_dir = config.RESULTS_DIR / evaluate.TEST_RESULTS
    results_dir.mkdir(parents=True, exist_ok=True)
    out_path = results_dir / f"{args.name}.jsonl"
    is_new = not out_path.exists()
    header, rows = evaluate.resume(out_path, header, SETUP_KEYS)
    answered = {row["question_id"] for row in rows}
    questions = [question for question in questions if question["question_id"] not in answered]
    if not questions:
        print(f"{out_path.name}: çözülecek soru kalmadı.")
        return

    start = time.monotonic()
    with open(out_path, "a") as out:
        if is_new:
            out.write(json.dumps(header) + "\n")
        for question in questions:
            row = answer(question, model, url)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            rows.append(row)
    report.summary(rows, time.monotonic() - start)  # bütün koşu: sürdürülen koşuda önceki satırlar da
    print(f"Sonuç: {out_path}")


if __name__ == "__main__":
    main()
