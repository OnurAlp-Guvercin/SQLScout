"""harness/tools/submit.py testleri (adım 7): hatasız çalışıyor mu, evaluation model'in kararı ve iki kez geçmeyince
agent'ın durması."""

import json

import config
from llm import client, prompts
from harness.agent import Context
from harness.tools import submit

HAS_EVALUATION_MODEL = submit.has_evaluation_model  # gerçek fonksiyon; conftest testlerde onu "hep var"la değiştirir


def test_final_check_accepts_a_query_that_runs_even_if_empty(db, monkeypatch):
    monkeypatch.setattr(submit, "evaluate_answer", lambda sql, context: (True, ""))
    context = Context("q", "", db)
    assert submit.run("SELECT COUNT(*) FROM items", context) == {"done": True, "note": None, "stopped": None}
    assert submit.runs_without_error("SELECT id FROM items WHERE city = 'Paris'", context) is None  # boş sonuç geçer


def test_final_check_catches_failing_queries(db):
    context = Context("q", "", db)
    assert submit.runs_without_error("SELECT town FROM items", context).startswith(
        "Final check failed: Rejected before running: no such column: town")


def test_second_failure_stops_the_agent(db):
    context = Context("q", "", db)
    first = submit.run("SELECT town FROM items", context)
    assert first["note"].startswith("Final check failed") and first["stopped"] is None
    second = submit.run("SELECT town FROM items", context)
    assert second["stopped"] == f"the final check failed {config.FINAL_CHECK_TRIES} times"
    assert second["note"].endswith(f"\nStopped: the final check failed {config.FINAL_CHECK_TRIES} times.")


def review(reason, correct):
    """Sahte evaluation model: modelin JSON cevabı."""
    text = json.dumps({"reason": reason, "correct": correct})
    return lambda messages, model=None, url=None, temperature=None, tools=None: {"text": text}


def test_evaluation_model_sees_the_question_sql_and_result(db, monkeypatch):
    sent = {}

    def fake_chat(messages, model=None, url=None, temperature=None, tools=None):
        sent.update(messages=messages, temperature=temperature, model=model)
        return {"text": '{"reason": "It counts every item.", "correct": true}'}

    monkeypatch.setattr(client, "chat", fake_chat)
    context = Context("How many items?", "", db)
    context.messages = [{}, {"content": "Database schema ... Question: How many items?"}]
    assert submit.evaluate_answer("SELECT COUNT(*) FROM items", context) == (True, "It counts every item.")
    assert sent["messages"][0]["content"] == prompts.EVALUATE_ANSWER
    assert sent["messages"][1]["content"].endswith("SELECT COUNT(*) FROM items\n```\nIts result:\nColumns: COUNT(*)\n1 rows:\n150")
    assert sent["temperature"] == 0 and sent["model"] == config.EVALUATION_MODEL


def test_evaluation_is_recorded_with_its_reason(db, monkeypatch):
    monkeypatch.setattr(client, "chat", review("It counts rows, not cities.", False))
    context = Context("How many cities?", "", db)
    context.messages = [{}, {"content": "Question: How many cities?"}]
    assert submit.evaluate_answer("SELECT COUNT(*) FROM items", context) == (False, "It counts rows, not cities.")
    assert context.evaluations == [{"sql": "SELECT COUNT(*) FROM items", "approved": False,
                                    "reason": "It counts rows, not cities."}]


def test_answer_is_kept_when_the_evaluation_model_cannot_be_reached(db, monkeypatch):
    def failing_chat(messages, model=None, url=None, temperature=None, tools=None):
        raise RuntimeError("Model API hatası 429: engine_overloaded")

    monkeypatch.setattr(client, "chat", failing_chat)
    context = Context("How many items?", "", db)
    context.messages = [{}, {"content": "Question: How many items?"}]
    assert submit.evaluate_answer("SELECT COUNT(*) FROM items", context) == (True, "")  # agent'ın cevabı kaybolmaz
    assert context.evaluation_error == "Model API hatası 429: engine_overloaded"  # kontrolün yapılmadığı kayıtlı
    assert context.evaluations == []


def test_submitted_sql_is_kept_only_if_it_runs(db, monkeypatch):
    monkeypatch.setattr(submit, "evaluate_answer", lambda sql, context: (False, "Wrong."))
    context = Context("q", "", db)
    submit.run("SELECT town FROM items", context)  # hata veriyor: fallback olamaz
    assert context.submitted_sql is None
    submit.run("SELECT COUNT(*) FROM items", context)  # hatasız: fallback adayı
    assert context.submitted_sql == "SELECT COUNT(*) FROM items"


def test_review_is_read_from_json_even_inside_a_code_block():
    assert submit.read_review('```json\n{"reason": "Fine.", "correct": true}\n```') == (True, "Fine.")
    assert submit.read_review("Yes") == (False, "Unreadable review: Yes")  # JSON değil: onay sayılmaz
    assert submit.read_review('{"reason": "Fine.", "correct": "yes"}')[0] is False  # correct true/false değil


def test_rejected_answer_comes_back_to_the_agent_with_the_reason(db, monkeypatch):
    monkeypatch.setattr(client, "chat", review("It returns an extra id column.", False))
    context = Context("q", "", db)
    context.messages = [{}, {"content": "Question: q"}]
    outcome = submit.run("SELECT id, city FROM items", context)
    assert outcome == {"done": False, "note": submit.REVIEWER_NOTE.format(reason="It returns an extra id column."),
                       "stopped": None}
    assert context.final_check_fails == 1  # ret bir final check hakkı harcar


def test_evaluation_model_does_not_see_the_agent_hint(db, monkeypatch):
    sent = []
    monkeypatch.setattr(client, "chat", lambda messages, model=None, url=None, temperature=None, tools=None: sent.append(messages) or
                        {"text": '{"reason": "Fine.", "correct": true}'})
    context = Context("How many?", "", db)
    context.messages = [{}, {"content": "Question: How many?"}]
    submit.evaluate_answer("SELECT COUNT(*) FROM items WHERE city = 'Paris'", context)
    assert sent[0][1]["content"].endswith("Its result:\nColumns: COUNT(*)\n1 rows:\n0")


def test_text_after_the_review_json_does_not_change_the_decision():
    assert submit.read_review('{"reason": "Fine.", "correct": true}\nNote: {x}') == (True, "Fine.")


def test_without_an_api_key_the_answer_is_accepted_without_the_evaluation_model(db, monkeypatch):
    monkeypatch.setattr(submit, "has_evaluation_model", HAS_EVALUATION_MODEL)
    monkeypatch.setattr(config, "EVALUATION_MODEL_URL", "https://api.example.com/v1")
    monkeypatch.setattr(client, "api_key", lambda: None)
    monkeypatch.setattr(client, "chat", lambda *args, **kwargs: 1 / 0)  # çağrılırsa test düşer
    context = Context("How many items?", "", db)
    assert submit.evaluate_answer("SELECT COUNT(*) FROM items", context) == (True, "")
    assert context.evaluation_error == submit.NO_API_KEY and context.evaluations == []


def test_when_evaluation_is_off_the_answer_is_accepted_without_the_evaluation_model(db, monkeypatch):
    monkeypatch.setattr(config, "EVALUATION", False)
    monkeypatch.setattr(client, "chat", lambda *args, **kwargs: 1 / 0)  # çağrılırsa test düşer
    context = Context("How many items?", "", db)
    assert submit.run("SELECT COUNT(*) FROM items", context) == {"done": True, "note": None, "stopped": None}
    assert context.evaluation_error == submit.EVALUATION_OFF and context.evaluations == []


def test_evaluation_model_needs_a_key_only_on_the_api(monkeypatch):
    monkeypatch.setattr(submit, "has_evaluation_model", HAS_EVALUATION_MODEL)
    monkeypatch.setattr(client, "api_key", lambda: None)
    monkeypatch.setattr(config, "EVALUATION_MODEL_URL", "https://api.example.com/v1")
    assert submit.has_evaluation_model() is False
    monkeypatch.setattr(config, "EVALUATION_MODEL_URL", "http://127.0.0.1:8081/v1")  # yerel sunucu
    assert submit.has_evaluation_model() is True
    monkeypatch.setattr(config, "EVALUATION_MODEL_URL", "https://api.example.com/v1")
    monkeypatch.setattr(client, "api_key", lambda: "secret")
    assert submit.has_evaluation_model() is True
