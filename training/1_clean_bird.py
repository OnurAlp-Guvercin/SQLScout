"""Gold temizliği (eğitimden önce, bir kez): train ve dev sorularının gold SQL'i çalıştırılır. Hata veren,
zaman aşımına uğrayan ya da boş (yalnızca 0/NULL) dönen sorular silinir ve json dosyasının üzerine yazılır. Train'in
question_id'si yoktur; dosyadaki sırası question_id olur. Temiz dosyada yeniden çalıştırılırsa bir şey değişmez.
Kullanım: python -m training.1_clean_bird"""

import json

from experiments import evaluate
from harness import database
from harness.tools.execute_sql import has_rows


def gold_works(question, split):
    """Gold SQL hatasız çalışıp dolu bir sonuç veriyor mu?"""
    db_path = evaluate.database_path(question["db_id"], split)
    result = database.execute(db_path, question["SQL"], database.ANSWER_TIMEOUT_SECONDS)
    return has_rows(result)


def clean(split):
    path = evaluate.bird_dir(split) / f"{split}.json"
    if not path.exists():  # ör. yalnızca BIRD dev indirildiyse train yoktur
        print(f"{split}: {path} yok, atlandı")
        return
    questions = json.loads(path.read_text())
    for number, question in enumerate(questions):
        question.setdefault("question_id", number)
    kept = []
    for question in questions:
        if gold_works(question, split):
            kept.append(question)
    path.write_text(json.dumps(kept, indent=4, ensure_ascii=False))
    print(f"{split}: {len(questions)} soru, {len(questions) - len(kept)} silindi, {len(kept)} kaldı")


if __name__ == "__main__":
    for split in ["train", "dev"]:
        clean(split)
