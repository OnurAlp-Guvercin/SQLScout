"""Tek bir soruyu baştan sona çalıştırır: agent'ın her adımını olduğu anda (terminalde renkli), cevabı ve cevabın
gerçek sonucunu yazar. Kullanım: python run.py --db <sqlite yolu> "soru" [--evidence "..."]. Soru verilmezse
aşağıdaki örnek soru çalışır."""

import argparse
import json
import sys

import config
from harness import agent, database

# Terminal renkleri (ANSI). Çıktı bir dosyaya yönlendirilince renk kodu yazılmaz, düz metin kalır.
BLUE, GREEN, YELLOW, RED, GRAY, BOLD = "34", "32", "33", "31", "90", "1"
STOP_WORDS = ("Rejected", "Final check failed", "Not run again", "A reviewer judged", "Stopped:")
EXAMPLE_DB = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
EXAMPLE_QUESTION = "Please list the IDs of all the cars on train no.1 that have 2 wheels."
EXAMPLE_EVIDENCE = "train no.1 refers to train_id = 1; 2 wheels refers to wheels = 2"


def paint(text, code):
    return f"\033[{code}m{text}\033[0m" if sys.stdout.isatty() else text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db")
    parser.add_argument("question", nargs="?")
    parser.add_argument("--evidence", default="")
    args = parser.parse_args()
    if args.question is None:  # örnek soru, veritabanı ve evidence'ıyla
        args.db, args.question, args.evidence = str(EXAMPLE_DB), EXAMPLE_QUESTION, EXAMPLE_EVIDENCE
    if args.db is None:
        parser.error("--db gerekli")

    print(paint("Çalışıyor; her adım olduğu anda yazılır.\n", GRAY), flush=True)
    answer = agent.answer_question(args.question, args.evidence, args.db, show_step=show_step)
    if answer["memory_examples"]:
        print(paint("\nBağlama eklenen benzer sorular (memory):", BOLD))
        for question in answer["memory_examples"]:
            print(paint(f"  - {question}", GRAY))
    label_color = {"ok": GREEN, "fallback": YELLOW}.get(answer["label"], RED)
    print("\n" + paint(f"Label: {answer['label']}", label_color + ";" + BOLD) + f" | tool call: {answer['tool_calls']}"
          f" | gerçek çalıştırma: {answer['executions']}"
          f" | {answer['prompt_tokens']} + {answer['completion_tokens']} token")
    if answer["stop_reason"]:
        print(paint(f"Durma nedeni: {answer['stop_reason']}", YELLOW))
    if answer["evaluation_error"]:
        print(paint(f"Evaluation model kullanılamadı: {answer['evaluation_error']}", RED))
    if answer["sql"] is None:
        print(paint(answer["error_message"], RED))
        return
    print(paint("SQL: ", BOLD) + answer["sql"])
    result = database.execute(args.db, answer["sql"], database.ANSWER_TIMEOUT_SECONDS)
    if not result["ok"]:
        print(paint(f"Hata: {result['error']}", RED))
        return
    print(paint(f"Sonuç ({result['row_count']} satır): ", BOLD) + str(result["columns"]))
    for row in result["rows"][:10]:
        print(f"  {row}")


def show_step(number, step):
    """Bir adımı (tool call ve sonucu) okunur biçimde, olduğu anda yazar. Agent mavi; sonuç gri, ret ve hata kırmızı,
    kabul yeşil."""
    who = paint("agent", BLUE)
    if step["tool"]:
        call = paint(step["tool"], BOLD) + "(" + json.dumps(step["args"], ensure_ascii=False) + ")"
    else:
        call = paint("(tool call yok) ", RED) + repr(step["text"][:200])
    result = step["result"]
    result_color = RED if result.startswith(STOP_WORDS) else GREEN if result == "Accepted." else GRAY
    print(f"[{number}] {who} → {call}")
    print(paint("    " + result.replace("\n", "\n    "), result_color) + "\n", flush=True)


if __name__ == "__main__":
    main()
