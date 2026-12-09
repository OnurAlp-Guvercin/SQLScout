"""SFT verisi (rejection sampling): experience log'dan evaluation model'in agent olarak koştuğu doğru (correct) ve kabul edilmiş (label = ok)
train konuşmalarını seçer. Uzun konuşmaların (2'den çok tool call) hepsi alınır; kısalar, son veride uzunlar LONG_SHARE
olacak kadar rastgele seçilir. Çıktıyı training/sft.ipynb okur.
Kullanım: python -m training.2_rejection_sampling → experience/conversations_filtered_sft.jsonl.gz"""

import gzip
import json
import random

import config

LONG_SHARE = 0.36  # son verideki uzun konuşma oranı (NaturalThoughts: en iyi karışımda çözümlerin %36'sı uzun)
SAMPLE_SEED = 0
OUT_PATH = config.EXPERIENCE_LOG.parent / "conversations_filtered_sft.jsonl.gz"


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


def is_good(record):
    """Eğitime girebilir mi: train, agent model evaluation model, cevap doğru ve kabul edilmiş, reddedilen adım yok."""
    return (record["split"] == "train" and record["agent_model"] == config.EVALUATION_MODEL and record["correct"]
            and record["label"] == "ok" and not has_rejected_step(record))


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
    records = []
    with open(config.EXPERIENCE_LOG) as file:
        for line in file:
            records.append(json.loads(line))
    long, short = split_by_length(records)
    if not long:
        raise SystemExit("Uzun konuşma yok: experience log'da 2'den çok tool call'lı, doğru ve kabul edilmiş train "
                         "konuşması bulunamadı.")
    chosen_short = sample_short(long, short)
    chosen = long + chosen_short
    with gzip.open(OUT_PATH, "wt") as file:
        for record in chosen:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Experience log: {len(records)} konuşma; eğitime girebilen {len(long) + len(short)} "
          f"({len(long)} uzun, {len(short)} kısa)")
    print(f"Seçilen: {len(long)} uzun + {len(chosen_short)} kısa = {len(chosen)} "
          f"(uzun oranı %{100 * len(long) / len(chosen):.0f})")
    print(f"Yazıldı: {OUT_PATH}")


if __name__ == "__main__":
    main()
