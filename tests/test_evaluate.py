"""experiments/evaluate.py testleri: BIRD kuralıyla puanlama, sabit alt küme ve experience log."""

import json

import pytest

import config
from experiments import evaluate
from harness import database
from llm import client, prompts
from harness.context import memory
from tests.fakes import execute_reply, submit_reply, text_reply


def gold(db, sql):
    return evaluate.run_gold({"db_path": db, "SQL": sql})


def test_same_rows_in_other_order_is_correct(db):
    assert evaluate.is_correct(db, "SELECT city FROM items ORDER BY id DESC", gold(db, "SELECT city FROM items"))


def test_other_rows_are_wrong(db):
    assert not evaluate.is_correct(db, "SELECT city FROM items WHERE id < 2", gold(db, "SELECT city FROM items"))


def test_failing_answer_is_wrong(db):
    assert not evaluate.is_correct(db, "SELECT nope FROM items", gold(db, "SELECT city FROM items"))


def test_failing_gold_makes_every_answer_wrong(db):
    failing = gold(db, "SELECT nope FROM items")
    assert not evaluate.is_correct(db, "SELECT city FROM items", failing)
    assert "nope" in failing["error"]


def test_failing_gold_is_reported(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply("SELECT COUNT(*) FROM items"), submit_reply("SELECT COUNT(*) FROM items")]
    question = {"question_id": 7, "db_id": "shop", "db_path": db, "question": "How many items?", "evidence": "",
                "SQL": "SELECT nope FROM items"}
    row = evaluate.run_one(question)
    assert row["correct"] is False and "nope" in row["gold_error"]


def test_gold_gets_the_long_timeout(db, monkeypatch):
    seen = []
    monkeypatch.setattr(evaluate.database, "execute", lambda path, sql, timeout: seen.append(timeout))
    gold(db, "SELECT 1")
    assert seen == [database.ANSWER_TIMEOUT_SECONDS]


@pytest.mark.skipif(not (config.BIRD_DEV_DIR / "dev.json").exists(), reason="BIRD dev indirilmemiş")
def test_limit_takes_a_fixed_sample_in_dataset_order():
    questions = evaluate.load_questions()
    first, second = evaluate.sample(questions, 50), evaluate.sample(questions, 50)
    assert len(first) == 50
    assert [q["question_id"] for q in first] == [q["question_id"] for q in second]
    assert [q["question_id"] for q in first] == sorted(q["question_id"] for q in first)
    assert len({q["db_id"] for q in evaluate.sample(questions, 10)}) > 1  # ilk 10 soru gibi tek veritabanından değil

def test_the_result_row_carries_the_question_its_score_and_the_conversation(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply("SELECT COUNT(*) FROM items"), submit_reply("SELECT COUNT(*) FROM items")]
    question = {"question_id": 7, "db_id": "shop", "db_path": db, "question": "How many items?", "evidence": "",
                "SQL": "SELECT COUNT(id) FROM items"}
    row = evaluate.run_one(question)
    assert row["question_id"] == 7 and row["question"] == "How many items?" and row["correct"] is True
    assert row["messages"][1]["content"].endswith("Question: How many items?")  # experience log: konuşmanın tamamı
    assert not config.EXPERIENCE_LOG.exists()  # ayrı bir log yazılmaz


def test_evaluation_scores_the_sql_the_evaluation_model_judged(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply("SELECT COUNT(*) FROM items"), submit_reply("SELECT COUNT(*) FROM items")]
    question = {"question_id": 7, "db_id": "shop", "db_path": db, "question": "How many items?", "evidence": "",
                "SQL": "SELECT COUNT(id) FROM items"}
    row = evaluate.run_one(question)
    assert row["evaluations"] == [{"sql": "SELECT COUNT(*) FROM items", "approved": True,
                                   "reason": "It answers the question.", "correct": True}]


def test_a_rejected_sql_is_scored_on_its_own(db, fake_model, monkeypatch):
    replies, _ = fake_model
    replies += [execute_reply("SELECT id FROM items"), submit_reply("SELECT id FROM items")]  # evaluation model: "no"
    replies += [execute_reply("SELECT COUNT(*) FROM items"), submit_reply("SELECT COUNT(*) FROM items")]  # düzeltti
    fake = client.chat

    def evaluation_model_says_no(messages, *args, **kwargs):  # yalnızca ilk cevaba "no"
        if messages[0]["content"] == prompts.EVALUATE_ANSWER and "SELECT id FROM items" in messages[1]["content"]:
            return text_reply('{"reason": "It lists ids.", "correct": false}')
        return fake(messages, *args, **kwargs)

    monkeypatch.setattr(client, "chat", evaluation_model_says_no)
    question = {"question_id": 7, "db_id": "shop", "db_path": db, "question": "How many items?", "evidence": "",
                "SQL": "SELECT COUNT(id) FROM items"}
    row = evaluate.run_one(question)
    assert row["correct"] is True and row["label"] == "ok"
    assert row["evaluations"] == [
        {"sql": "SELECT id FROM items", "approved": False, "reason": "It lists ids.", "correct": False},
        {"sql": "SELECT COUNT(*) FROM items", "approved": True, "reason": "It answers the question.", "correct": True}]


def test_a_train_question_goes_to_memory_as_train(db, fake_model):
    """Train sorularında eğitim verisi toplanır; memory'de split = train olur (orada gold'a göre doğrular örnek olur)."""
    replies, _ = fake_model
    replies += [execute_reply("SELECT COUNT(*) FROM items"), submit_reply("SELECT COUNT(*) FROM items")]
    question = {"question_id": 3, "db_id": "shop", "db_path": db, "question": "How many items?", "evidence": "",
                "SQL": "SELECT COUNT(id) FROM items"}
    evaluate.run_one(question, split="train")
    [record] = memory.read_rows()
    assert record["split"] == "train" and record["correct"]


def test_train_and_dev_databases_are_in_their_own_folders():
    assert evaluate.database_path("shop", "train") == config.BIRD_TRAIN_DIR / "train_databases" / "shop" / "shop.sqlite"
    assert evaluate.database_path("shop") == config.BIRD_DEV_DIR / "dev_databases" / "shop" / "shop.sqlite"


def test_the_header_records_what_the_memory_held_when_the_run_started():
    memory.add([{"question": "How many items?", "evidence": "", "sql": "SELECT 1", "split": "train", "run": "r",
                 "correct": True, "label": "ok"}])
    assert evaluate.memory_rows() == {"train": 1}


def run_main(monkeypatch, tmp_path, questions, *argv):
    """evaluate.main'i verilen sorularla çalıştırır; sonuçlar tmp_path/results'a yazılır."""
    monkeypatch.setattr(config, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(evaluate, "load_questions",
                        lambda split="dev", questions_file=None: [dict(question) for question in questions])
    monkeypatch.setattr("sys.argv", ["evaluate", *argv])
    evaluate.main()


def items_question(number):
    return {"question_id": number, "db_id": "shop", "question": "How many items?", "evidence": "",
            "SQL": "SELECT COUNT(id) FROM items"}


def test_a_stopped_run_goes_on_where_it_stopped_with_the_same_name(db, fake_model, monkeypatch, tmp_path):
    """Aynı adla yeniden başlatılan koşu cevaplanmış soruları atlar; satırlar aynı dosyaya eklenir, header bir kez."""
    replies, _ = fake_model
    questions = [items_question(1) | {"db_path": db}, items_question(2) | {"db_path": db}]
    replies += [submit_reply("SELECT COUNT(*) FROM items")]
    run_main(monkeypatch, tmp_path, questions[:1], "--name", "trial")
    replies += [submit_reply("SELECT COUNT(*) FROM items")]  # yalnızca 2. soru için cevap var
    run_main(monkeypatch, tmp_path, questions, "--name", "trial")
    lines = (tmp_path / "results" / "test_results" / "trial.jsonl").read_text().splitlines()
    assert len(lines) == 3 and json.loads(lines[0])["experiment"] == "trial"
    assert [json.loads(line)["question_id"] for line in lines[1:]] == [1, 2]
    runs = {record["run"] for record in memory.read_rows()}
    assert len(runs) == 1  # sürdürülen koşu memory'de aynı koşu sayılır


def test_a_run_without_a_name_gets_a_new_file(db, fake_model, monkeypatch, tmp_path):
    replies, _ = fake_model
    replies += [submit_reply("SELECT COUNT(*) FROM items")]
    run_main(monkeypatch, tmp_path, [items_question(1) | {"db_path": db}])
    [path] = (tmp_path / "results" / "test_results").glob("dev_*.jsonl")
    assert json.loads(path.read_text().splitlines()[0])["experiment"] == path.stem


def test_a_train_run_is_written_to_training(db, fake_model, monkeypatch, tmp_path):
    replies, _ = fake_model
    replies += [submit_reply("SELECT COUNT(*) FROM items")]
    train_file = str(config.BIRD_TRAIN_DIR / "train.json")  # train klasöründeki soru dosyası: train koşusu
    run_main(monkeypatch, tmp_path, [items_question(1) | {"db_path": db}], "--name", "trial", "--questions", train_file)
    assert (tmp_path / "results" / "training" / "trial.jsonl").exists()
    assert not (tmp_path / "results" / "test_results" / "trial.jsonl").exists()


def test_a_run_with_other_settings_does_not_go_on(tmp_path):
    """Ayarlar değiştiyse aynı adla sürmez; neyin değiştiği söylenir."""
    path = tmp_path / "trial.jsonl"
    old = {"split": "dev", "limit": 10, "config": {"config.AGENT_MODEL": "a"}, "prompts": {"AGENT": "p"}}
    path.write_text(json.dumps(old) + "\n" + json.dumps({"question_id": 1}) + "\n")
    assert evaluate.resume(path, old, evaluate.SETUP_KEYS) == (old, [{"question_id": 1}])
    changed = old | {"limit": 20, "config": {"config.AGENT_MODEL": "b"}}
    with pytest.raises(SystemExit, match="limit, config.AGENT_MODEL"):
        evaluate.resume(path, changed, evaluate.SETUP_KEYS)
    assert evaluate.resume(tmp_path / "new.jsonl", changed, evaluate.SETUP_KEYS) == (changed, [])


def test_the_split_comes_from_the_folder_of_the_questions_file():
    assert evaluate.split_of(config.BIRD_TRAIN_DIR / "train.json") == "train"
    assert evaluate.split_of(config.BIRD_DEV_DIR / "test_220.json") == "dev"


def test_train_questions_come_from_train_json(tmp_path, monkeypatch):
    (tmp_path / "train.json").write_text(json.dumps([{"question_id": 5, "db_id": "shop", "question": "q", "evidence": "",
                                                      "SQL": "SELECT 1"}]))
    monkeypatch.setattr(config, "BIRD_TRAIN_DIR", tmp_path)
    questions = evaluate.load_questions("train")
    assert [question["question_id"] for question in questions] == [5]
    assert questions[0]["db_path"] == str(evaluate.database_path("shop", "train"))


def test_train_questions_come_in_a_fixed_mixed_order(tmp_path, monkeypatch):
    """train.json veritabanı veritabanı sıralı: karışık sıra erken duran koşuya da bütün veritabanlarını getirir."""
    rows = [{"question_id": number, "db_id": f"db{number // 10}", "question": "q", "evidence": "", "SQL": "SELECT 1"}
            for number in range(40)]
    (tmp_path / "train.json").write_text(json.dumps(rows))
    monkeypatch.setattr(config, "BIRD_TRAIN_DIR", tmp_path)
    first = [question["question_id"] for question in evaluate.load_questions("train")]
    assert first == [question["question_id"] for question in evaluate.load_questions("train")]
    assert sorted(first) == list(range(40)) and first != list(range(40))
    assert len({number // 10 for number in first[:8]}) > 1


def test_questions_can_come_from_a_given_file(tmp_path, monkeypatch):
    """--questions: sorular verilen dosyadan gelir, veritabanları split'in klasöründen."""
    path = tmp_path / "test_set.json"
    path.write_text(json.dumps([{"question_id": 9, "db_id": "shop", "question": "q", "evidence": "", "SQL": "SELECT 1"}]))
    questions = evaluate.load_questions("dev", path)
    assert [question["question_id"] for question in questions] == [9]
    assert questions[0]["db_path"] == str(evaluate.database_path("shop", "dev"))


def test_a_run_with_another_question_file_does_not_go_on(tmp_path):
    path = tmp_path / "trial.jsonl"
    old = {"split": "dev", "questions": "a.json", "limit": None, "config": {}, "prompts": {}}
    path.write_text(json.dumps(old) + "\n")
    with pytest.raises(SystemExit, match="questions"):
        evaluate.resume(path, old | {"questions": "b.json"}, evaluate.SETUP_KEYS)
