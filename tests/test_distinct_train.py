"""training/distinct_train.py testleri: birbirine en az benzeyen soruların seçimi."""

import json

import numpy as np

import config
from experiments import evaluate
from training import distinct_train


def normalized(rows):
    vectors = np.array(rows, dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def test_near_duplicates_are_left_out():
    vectors = normalized([[1, 0], [1, 0.01], [1, 0.02], [0, 1]])  # üç neredeyse aynı soru ve bir farklı soru
    assert distinct_train.pick_distinct(vectors, 2) == [0, 3]


def test_the_chosen_questions_are_less_alike():
    vectors = normalized([[1, 0], [1, 0.01], [0, 1], [0.01, 1]])
    chosen = distinct_train.pick_distinct(vectors, 2)
    assert distinct_train.mean_closest(vectors[chosen]) < distinct_train.mean_closest(vectors)


def test_train_questions_come_from_the_distinct_file(tmp_path, monkeypatch):
    path = tmp_path / "train_distinct.json"
    path.write_text(json.dumps([{"question_id": 5, "db_id": "shop", "question": "q", "evidence": "", "SQL": "SELECT 1"}]))
    monkeypatch.setattr(config, "TRAIN_QUESTIONS", path)
    questions = evaluate.load_questions("train")
    assert [question["question_id"] for question in questions] == [5]
    assert questions[0]["db_path"] == str(evaluate.database_path("shop", "train"))
