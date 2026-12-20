"""Tek bir soruyu baştan sona çalıştırır: agent'ın her adımını olduğu anda (terminalde renkli), cevabı ve cevabın
gerçek sonucunu yazar. Kullanım: python run.py --db <sqlite yolu> "soru" [--evidence "..."] [--log <ad>]. Soru
verilmezse aşağıdaki örnek soru çalışır. Experience log experience/experience/<ad>.jsonl'a yazılır (ad: --log ya da
LOG_NAME)."""

import argparse
import json
import sys
import time
from pathlib import Path

import config
from harness import agent, database
from llm import prompts

# ===== Değiştirilebilir =====

# Experience log'un adı: experience/experience/<ad>.jsonl. None: log.jsonl. --log da verir. None da olabilir
LOG_NAME = "experience/adnan.jsonl"

# Çalışacak soru (komut satırında soru verilmezse). Başka bir soru için aşağıdaki örneklerden birinin satırlarını
# yorumdan çıkar; bu sorunun yerine o çalışır. Başlıktaki sayı BIRD dev'deki soru numarası (question_id), yanındaki
# not en iyi modelin test setindeki sonucu. Altında gold SQL ve doğru sonuç: agent'ın cevabıyla karşılaştır.
# EXAMPLE_DB = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
# EXAMPLE_QUESTION = "Please list the IDs of all the cars on train no.1 that have 2 wheels."
# EXAMPLE_EVIDENCE = "train no.1 refers to train_id = 1; 2 wheels refers to wheels = 2"
# Gold: SELECT id FROM cars WHERE train_id = 1 AND wheels = 2
# Doğru sonuç: 1, 3, 4 (3 satır)

# 355, doğru
EXAMPLE_DB = config.BIRD_DEV_DIR / "dev_databases" / "card_games" / "card_games.sqlite"
EXAMPLE_QUESTION = "What is the keyword found on card 'Angel of Mercy'?"
EXAMPLE_EVIDENCE = "Angel of Mercy' is the name of card;"
# Gold: SELECT DISTINCT keywords FROM cards WHERE name = 'Angel of Mercy'
# Doğru sonuç: Flying (1 satır; tekrar eden satırlar sayılmaz, 15 kez 'Flying' de doğru)

# 723, doğru
# EXAMPLE_DB = config.BIRD_DEV_DIR / "dev_databases" / "superhero" / "superhero.sqlite"
# EXAMPLE_QUESTION = "Among the superheroes with blue eyes, how many of them have the super power of \"Agility\"?"
# EXAMPLE_EVIDENCE = ("blue eyes refers to colour = 'Blue' and eye_colour_id = colour.id; super power of \"Agility\" "
#                     "refers to power_name = 'Agility'")
# Gold: SELECT COUNT(T1.id) FROM superhero AS T1 INNER JOIN hero_power AS T2 ON T1.id = T2.hero_id
#       INNER JOIN superpower AS T3 ON T2.power_id = T3.id INNER JOIN colour AS T4 ON T1.eye_colour_id = T4.id
#       WHERE T3.power_name = 'Agility' AND T4.colour = 'Blue'
# Doğru sonuç: 83

# 862, doğru
# EXAMPLE_DB = config.BIRD_DEV_DIR / "dev_databases" / "formula_1" / "formula_1.sqlite"
# EXAMPLE_QUESTION = "For the Bahrain Grand Prix in 2007, how many drivers not finished the game?"
# EXAMPLE_EVIDENCE = ("Bahrain Grand Prix refers to races.name = 'Bahrain Grand Prix'; drivers who finished the race "
#                     "refers to time is not empty (i.e. time IS NOT NULL);")
# Gold: SELECT COUNT(T3.driverId) FROM races AS T1 INNER JOIN results AS T2 ON T2.raceId = T1.raceId
#       INNER JOIN drivers AS T3 ON T3.driverId = T2.driverId
#       WHERE T1.year = 2007 AND T1.name = 'Bahrain Grand Prix' AND T2.time IS NULL
# Doğru sonuç: 12

# 213, yanlış
# EXAMPLE_DB = config.BIRD_DEV_DIR / "dev_databases" / "toxicology" / "toxicology.sqlite"
# EXAMPLE_QUESTION = "What type of bond is there between the atoms TR004_8 and TR004_20?"
# EXAMPLE_EVIDENCE = ("type of bond refers to bond_type; between the atoms TR004_8 and TR004_20 refers to "
#                     "atom_id = 'TR004_8' AND atom_id2 = 'TR004_20' OR another way around")
# Gold: SELECT T1.bond_type FROM bond AS T1 INNER JOIN connected AS T2 ON T1.bond_id = T2.bond_id
#       WHERE T2.atom_id = 'TR004_8' AND T2.atom_id2 = 'TR004_20' OR T2.atom_id2 = 'TR004_8' AND T2.atom_id = 'TR004_20'
# Doğru sonuç: - (2 satır, ikisi de '-': tek bağ)

# ===== Sabitler =====

# Terminal renkleri (ANSI). Çıktı bir dosyaya yönlendirilince renk kodu yazılmaz.
BLUE, GREEN, YELLOW, RED, GRAY = "34", "32", "33", "31", "90"
# Bu sözlerle başlayan sonuçlar kırmızı yazılır.
FAILED = ("Rejected", "Final check failed", "Not run again", "A reviewer judged", "Stopped:")


def paint(text, color):
    return f"\033[{color}m{text}\033[0m" if sys.stdout.isatty() else text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="?")
    parser.add_argument("--db")
    parser.add_argument("--evidence", default="")
    parser.add_argument("--log", default=LOG_NAME, help="experience log'un adı: experience/experience/<ad>.jsonl")
    args = parser.parse_args()
    if args.question is None:  # örnek soru, veritabanı ve evidence'ıyla
        args.db, args.question, args.evidence = str(EXAMPLE_DB), EXAMPLE_QUESTION, EXAMPLE_EVIDENCE
    if args.db is None:
        parser.error("--db gerekli")
    if args.log:  # yalnızca dosya adı alınır: "adnan", "adnan.jsonl", "experience/adnan.jsonl" → adnan.jsonl
        config.EXPERIENCE_LOG = config.EXPERIENCE_LOG.parent / Path(args.log).with_suffix(".jsonl").name

    answer = agent.answer_question(args.question, args.evidence, args.db, show_step=show_step)
    write_experience(args, answer)
    for question in answer["memory_examples"]:
        print(paint(f"Memory'den eklenen benzer soru: {question}", GRAY))
    color = {"ok": GREEN, "fallback": YELLOW}.get(answer["label"], RED)
    print(paint(f"\nLabel: {answer['label']}", color) + f" ({answer['tool_calls']} tool call)")
    if answer["stop_reason"]:
        print(paint(f"Durma nedeni: {answer['stop_reason']}", YELLOW))
    if answer["evaluation_error"]:
        print(paint(f"Evaluation model kullanılamadı: {answer['evaluation_error']}", RED))
    print(paint(f"Experience log: {config.EXPERIENCE_LOG.relative_to(config.PROJECT_DIR)}", GRAY))
    if answer["sql"] is None:
        print(paint(answer["error_message"], RED))
        return
    result = database.execute(args.db, answer["sql"], database.ANSWER_TIMEOUT_SECONDS)  # final check'te hatasız çalıştı
    print(f"SQL: {answer['sql']}\nSonuç ({result['row_count']} satır): {result['columns']}")
    for row in result["rows"][:10]:
        print(f"  {row}")


def write_experience(args, answer):
    """Experience log: sorunun bir satırı (soru, modeller, tool tanımları, cevap ve agent'ın gördüğü konuşma)."""
    record = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "split": "use", "db_id": Path(args.db).stem,
              "question": args.question, "evidence": args.evidence, "agent_model": config.AGENT_MODEL,
              "evaluation_model": config.EVALUATION_MODEL, "tools": prompts.TOOLS, **answer}
    config.EXPERIENCE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(config.EXPERIENCE_LOG, "a") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")


def show_step(number, step):
    """Bir adımı (tool call ve sonucu) olduğu anda yazar: tool call mavi; sonuç gri, ret kırmızı, kabul yeşil."""
    if step["tool"]:
        call = f"{step['tool']}({json.dumps(step['args'], ensure_ascii=False)})"
    else:
        call = "(tool call yok) " + repr(step["text"][:200])
    result = step["result"]
    color = RED if result.startswith(FAILED) else GREEN if result == "Accepted." else GRAY
    print(paint(f"[{number}] {call}", BLUE))
    print(paint("    " + result.replace("\n", "\n    "), color) + "\n", flush=True)


if __name__ == "__main__":
    main()
