"""Sonuç dosyalarının özeti. evaluate.py her deneyin sonunda summary'yi yazdırır. Birden çok dosya verilince
(ör. aynı deneyin tekrar koşuları) her dosya için tek satırlık bir tablo yazar:
python -m experiments.report results/test_results/<deney>*.jsonl"""

import json
import sys

import config


def summary(rows, wall_seconds):
    """Bir deneyin özeti: doğruluk, süre, adım ve çalıştırma sayıları, evaluation model'in kararları."""
    correct = sum(bool(row["correct"]) for row in rows)
    print(f"Doğruluk: {correct}/{len(rows)} = {100 * correct / len(rows):.2f}%")
    print(f"Süre: {wall_seconds:.0f} sn toplam, soru başına ortalama {sum(r['seconds'] for r in rows) / len(rows):.1f} sn")
    labels = {}
    for row in rows:
        labels[row.get("label")] = labels.get(row.get("label"), 0) + 1
    print(f"Ortalama tool call: {sum(r.get('tool_calls', 0) for r in rows) / len(rows):.1f}"
          f" | ortalama gerçek çalıştırma: {sum(r.get('executions', 0) for r in rows) / len(rows):.1f}"
          f" | label'lar: {labels}")
    searches = 0
    for row in rows:
        searches += tool_names(row).count("search_values")
    print(f"Search çağrısı: {searches}")
    approved, rejected = [], []
    for row in rows:
        for evaluation in row.get("evaluations", []):
            (approved if evaluation["approved"] else rejected).append(evaluation)
    print(f"Evaluation model: {len(approved)} onay ({sum(bool(item.get('correct')) for item in approved)} doğru), "
          f"{len(rejected)} ret ({sum(bool(item.get('correct')) for item in rejected)} aslında doğru)")
    for row in rows:
        if "error" in row:
            print(f"  soru {row['question_id']} hata: {row['error'][:200]}")
        if row.get("evaluation_error"):
            print(f"  soru {row['question_id']} evaluation model kullanılamadı: {row['evaluation_error'][:200]}")
        if "gold_error" in row:
            print(f"  soru {row['question_id']} gold hatası: {row['gold_error']}")


def tool_names(row):
    """Satırdaki tool call'ların adları, konuşmadan (messages). Konuşmayı taşımayan eski sonuç dosyalarında steps'ten."""
    if "messages" not in row:
        return [step["tool"] for step in row.get("steps", [])]
    names = []
    for message in row["messages"]:
        for call in message.get("tool_calls") or []:
            names.append(call["function"]["name"])
    return names


def table(paths):
    """Her sonuç dosyası bir satır: deney, doğruluk, ortalama gerçek çalıştırma ve tool call."""
    print("deney | doğruluk | çalıştırma | tool call")
    for path in paths:
        lines = open(path).read().splitlines()
        header, rows = json.loads(lines[0]), [json.loads(line) for line in lines[1:]]
        if header.get("system") == "pass_rate":  # correct orada doğru rollout sayısı; özeti training/4_pass_rate.py yazar
            continue
        accuracy = f"{100 * sum(bool(row['correct']) for row in rows) / len(rows):.1f}%"
        executions = sum(row.get("executions", 0) for row in rows) / len(rows)
        calls = sum(row.get("tool_calls", 0) for row in rows) / len(rows)
        print(f"{header['experiment']} | {accuracy} ({len(rows)} soru) | "
              f"{executions:.1f} | {calls:.1f}")


if __name__ == "__main__":  # dosya verilmezse results/ ve alt klasörlerindeki bütün sonuçlar
    table(sys.argv[1:] or sorted(config.RESULTS_DIR.rglob("*.jsonl")))
