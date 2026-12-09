"""training/3_filter_dapo_data.py, 4_pass_rate.py ve 5_pass_rate_filter.py: DAPO'nun soru havuzu, pass rate ve filtresi."""

import gzip
import importlib
import json

import pytest

import config
from harness import agent
from harness.tools import submit
from llm import client
from tests.fakes import execute_reply, submit_reply

filter_dapo_data = importlib.import_module("training.3_filter_dapo_data")
pass_rate = importlib.import_module("training.4_pass_rate")
pass_rate_filter = importlib.import_module("training.5_pass_rate_filter")

GOLD = "SELECT id FROM items WHERE city = 'Boston'"
WRONG = "SELECT id FROM items"


@pytest.fixture
def rollout_settings(monkeypatch):
    """use_rollout_settings'in değiştirdiği her şey test bitince eski hâline döner."""
    changed = [(config, "AGENT_MODEL"), (config, "AGENT_MODEL_URL"), (config, "EVALUATION_MODEL"), (config, "MEMORY"),
               (client, "TEMPERATURE"), (client, "TOP_P"), (client, "LLM_TIMEOUT_SECONDS"), (agent, "RETRY_TEMPERATURE"), (agent, "write_experience"),
               (submit, "evaluate_answer")]
    for module, name in changed:
        monkeypatch.setattr(module, name, getattr(module, name))
    pass_rate.use_rollout_settings()


def question(db):
    return {"question_id": 3, "db_id": "shop", "db_path": db, "question": "Which items are in Boston?", "evidence": "",
            "SQL": GOLD}


def test_questions_used_in_sft_are_left_out(tmp_path):
    path = tmp_path / "sft.jsonl.gz"
    with gzip.open(path, "wt") as file:
        for question_id in (1, 3):
            file.write(json.dumps({"question_id": question_id, "messages": []}) + "\n")
    questions = [{"question_id": number} for number in range(5)]
    kept = filter_dapo_data.unused_questions(questions, filter_dapo_data.sft_question_ids(path))
    assert kept == [{"question_id": 0}, {"question_id": 2}, {"question_id": 4}]


def test_unsolved_questions_are_the_ones_with_no_correct_rollout(tmp_path):
    path = tmp_path / "result.jsonl"
    rows = [{"config": {}}] + [{"question_id": 10 + correct, "correct": correct} for correct in (0, 1, 4)]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert pass_rate.unsolved_ids(path) == {10}


def test_rollouts_sample_at_temperature_one(rollout_settings):
    body = client.request_body([{"role": "user", "content": "hi"}], None, None, config.AGENT_MODEL)
    assert (body["temperature"], body["top_p"]) == (1.0, 1.0)
    assert agent.RETRY_TEMPERATURE == 1.0
    assert client.LLM_TIMEOUT_SECONDS == pass_rate.LLM_TIMEOUT_SECONDS
    assert config.AGENT_MODEL == pass_rate.MODEL and not config.MEMORY


def test_every_rollout_is_scored_against_gold(db, fake_model, rollout_settings):
    replies, seen = fake_model
    for number in range(pass_rate.ROLLOUTS):
        sql = GOLD if number % 2 else WRONG
        replies += [execute_reply(sql), submit_reply(sql)]
    row = pass_rate.solve(question(db), "test run")
    assert row["correct"] == pass_rate.ROLLOUTS // 2
    assert [rollout["correct"] for rollout in row["rollouts"]] == [False, True] * (pass_rate.ROLLOUTS // 2)
    assert all(rollout["label"] == "ok" for rollout in row["rollouts"])  # evaluation model'e gitmeden kabul
    assert len(seen) == 2 * pass_rate.ROLLOUTS  # yalnızca agent model'e istek gitti


def test_rollouts_go_to_the_experience_log_but_not_to_memory(db, fake_model, rollout_settings):
    replies, _ = fake_model
    for _ in range(pass_rate.ROLLOUTS):
        replies += [execute_reply(GOLD), submit_reply(GOLD)]
    pass_rate.solve(question(db), "test run")
    records = [json.loads(line) for line in config.EXPERIENCE_LOG.read_text().splitlines()]
    assert [record["rollout"] for record in records] == list(range(pass_rate.ROLLOUTS))
    assert all(record["evaluation_model"] == "none" and record["correct"] for record in records)
    assert not config.MEMORY_DB.exists()


def test_run_stops_and_logs_nothing_when_the_agent_model_does_not_answer(db, monkeypatch, rollout_settings):
    def no_server(*args, **kwargs):
        raise RuntimeError("Modele ulaşılamadı")

    monkeypatch.setattr(client, "chat", no_server)
    with pytest.raises(RuntimeError, match="agent model gave an error"):
        pass_rate.solve(question(db), "test run")
    assert not config.EXPERIENCE_LOG.exists()  # kesinti experience log'a deneme olarak yazılmaz


def test_summary_counts_questions_by_correct_rollouts(capsys):
    pass_rate.summary([{"correct": 0}, {"correct": 3}, {"correct": 3}, {"correct": pass_rate.ROLLOUTS}])
    out = capsys.readouterr().out
    assert f"3/{pass_rate.ROLLOUTS} doğru:     2 soru" in out
    assert f"1–{pass_rate.ROLLOUTS - 1} arası: 2 soru" in out


def test_server_crash_returns_its_error_and_keeps_finished_questions(tmp_path, monkeypatch, rollout_settings):
    class FakeServer:
        def terminate(self):
            pass

        def wait(self):
            pass

    def fake_solve(question, run):
        if question["question_id"] == 2:
            raise RuntimeError("the agent model gave an error: generation thread died")
        return {"question_id": question["question_id"], "correct": 1}

    monkeypatch.setattr(pass_rate, "start_server", lambda log_path: FakeServer())
    monkeypatch.setattr(pass_rate, "solve", fake_solve)
    monkeypatch.setattr(pass_rate, "WORKERS", 1)
    out_path, rows = tmp_path / "out.jsonl", []
    questions = [{"question_id": number} for number in (1, 2, 3)]
    error = pass_rate.run_until_server_dies(questions, {"run": "test"}, out_path, rows, tmp_path / "server.log")
    saved = [row["question_id"] for row in rows]
    assert "generation thread died" in error
    assert 1 in saved and 2 not in saved  # biten soru kalır (3 düşmeden önce bitmiş olabilir), düşüren yazılmaz
    assert [json.loads(line)["question_id"] for line in out_path.read_text().splitlines()] == saved


def test_filter_keeps_sometimes_solved_questions_easy_first():
    questions = [{"question_id": number} for number in range(6)]
    rows = [{"question_id": 0, "correct": 1}, {"question_id": 1, "correct": 0}, {"question_id": 2, "correct": 3},
            {"question_id": 3, "correct": 4}, {"question_id": 4, "correct": 1}, {"question_id": 5, "correct": 2}]
    kept = pass_rate_filter.learnable_questions(questions, rows, 4)
    assert [question["question_id"] for question in kept] == [2, 5, 0, 4]
    assert [question["pass_rate"] for question in kept] == [0.75, 0.5, 0.25, 0.25]


def test_filter_stops_when_a_result_question_is_missing():
    with pytest.raises(SystemExit, match="1 soru"):
        pass_rate_filter.learnable_questions([{"question_id": 0}], [{"question_id": 9, "correct": 1}], 4)
