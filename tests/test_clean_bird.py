"""training/1_clean_bird.py: gold SQL'i çalışmayan ya da boş dönen sorular silinir; dosyası olmayan split atlanır."""

import importlib
import json
import shutil

import config

clean_bird = importlib.import_module("training.1_clean_bird")


def test_only_dev_downloaded(db, tmp_path, monkeypatch, capsys):
    dev = tmp_path / "bird" / "dev"
    (dev / "dev_databases" / "shop").mkdir(parents=True)
    shutil.copy(db, dev / "dev_databases" / "shop" / "shop.sqlite")
    questions = [{"question_id": 7, "db_id": "shop", "SQL": "SELECT COUNT(*) FROM items"},
                 {"question_id": 8, "db_id": "shop", "SQL": "SELECT id FROM items WHERE city = 'Paris'"},
                 {"question_id": 9, "db_id": "shop", "SQL": "SELECT town FROM items"}]
    (dev / "dev.json").write_text(json.dumps(questions))
    monkeypatch.setattr(config, "BIRD_DEV_DIR", dev)
    monkeypatch.setattr(config, "BIRD_TRAIN_DIR", tmp_path / "bird" / "train")  # train indirilmedi

    for split in ["train", "dev"]:
        clean_bird.clean(split)

    kept = json.loads((dev / "dev.json").read_text())
    assert [question["question_id"] for question in kept] == [7]  # boş dönen ve hata veren silindi
    assert "train: " in capsys.readouterr().out
