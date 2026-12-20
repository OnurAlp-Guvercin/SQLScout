"""SFT verisi (rejection sampling): evaluation model'in (Nemotron) agent olarak koştuğu train koşusundan
(results/training/sft_data_nemotron.jsonl; her satır konuşmayı da taşır) doğru (correct) ve kabul edilmiş
(label = ok) konuşmaları seçer. Uzun konuşmaların (2'den çok tool call) hepsi alınır; kısalar, son veride uzunlar
LONG_SHARE olacak kadar rastgele seçilir. Çıktıyı training/sft.ipynb okur (konuşma, soru ve tool tanımları).
Kullanım: python -m training.2_rejection_sampling → data/bird/train/conversations_filtered_sft.jsonl.gz"""

import gzip
import json
import random

import config

LONG_SHARE = 0.36  # son verideki uzun konuşma oranı (NaturalThoughts: en iyi karışımda çözümlerin %36'sı uzun)
SAMPLE_SEED = 0
SOURCE = config.RESULTS_DIR / "training" / "sft_data_nemotron.jsonl"  # Nemotron'un agent olduğu train koşusu
OUT_PATH = config.BIRD_TRAIN_DIR / "conversations_filtered_sft.jsonl.gz"


def tool_calls(record):
    """Konuşmadaki tool call sayısı."""
    count = 0
    for message in record["messages"]:
        if message["role"] == "assistant":
            count += len(message.get("tool_calls") or [])
    return count


def has_rejected_step(record):
    """Agent'ın tool call yazamadığı (reddedilen) bir adım var mı: modelin bozuk çıktısı ve ret notu eğitime girmesin."""
    for message in record["messages"]:
        if message["role"] == "assistant" and not message.get("tool_calls"):
            return True
    return False


def check_run(header):
    """Koşu SFT verisi olabilir mi: train sorularında ve agent model evaluation model (büyük model)."""
    agent_model = header["config"]["config.AGENT_MODEL"]
    if header["split"] != "train" or agent_model != config.EVALUATION_MODEL:
        raise SystemExit(f"{SOURCE.name}: split {header['split']}, agent model {agent_model}; SFT verisi train'de "
                         f"{config.EVALUATION_MODEL}'in konuşmalarından seçilir.")


def is_good(record):
    """Eğitime girebilir mi: cevap doğru ve kabul edilmiş, reddedilen adım yok."""
    return record["correct"] and record["label"] == "ok" and not has_rejected_step(record)


def split_by_length(records):
    """Eğitime girebilen konuşmalar: uzunlar (2'den çok tool call) ve kısalar."""
    long, short = [], []
    for record in records:
        if not is_good(record):
            continue
        if tool_calls(record) > 2:
            long.append(record)
        else:
            short.append(record)
    return long, short


def sample_short(long, short):
    """Kısalardan, son veride uzunlar LONG_SHARE olacak kadar rastgele örnek (ör. 287 uzun → 510 kısa); kısa yetmezse
    hepsi."""
    count = min(len(short), round(len(long) * (1 - LONG_SHARE) / LONG_SHARE))
    return random.Random(SAMPLE_SEED).sample(short, count)


def main():
    lines = SOURCE.read_text().splitlines()
    header = json.loads(lines[0])  # ilk satır koşunun ayarları
    check_run(header)
    records = []
    for line in lines[1:]:
        records.append(json.loads(line))
    long, short = split_by_length(records)
    if not long:
        raise SystemExit(f"Uzun konuşma yok: {SOURCE.name}'da 2'den çok tool call'lı, doğru ve kabul edilmiş "
                         "konuşma bulunamadı.")
    chosen_short = sample_short(long, short)
    chosen = long + chosen_short
    with gzip.open(OUT_PATH, "wt") as file:
        for record in chosen:
            example = {"question_id": record["question_id"], "db_id": record["db_id"], "question": record["question"],
                       "evidence": record["evidence"], "tools": header["prompts"]["TOOLS"],
                       "messages": record["messages"]}
            file.write(json.dumps(example, ensure_ascii=False) + "\n")
    print(f"{SOURCE.name}: {len(records)} konuşma; eğitime girebilen {len(long) + len(short)} "
          f"({len(long)} uzun, {len(short)} kısa)")
    print(f"Seçilen: {len(long)} uzun + {len(chosen_short)} kısa = {len(chosen)} "
          f"(uzun oranı %{100 * len(long) / len(chosen):.0f})")
    print(f"Yazıldı: {OUT_PATH}")


if __name__ == "__main__":
    main()
