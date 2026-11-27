"""harness/agent.py testleri: akış uçtan uca, tool call okuma ve tekrar kuralı. Model yerine sırayla verilen sahte
cevaplar kullanılır; API'ye istek gitmez."""

import json

import config
from harness import agent
from harness.agent import Context
from harness.tools import execute_sql, submit
from llm import client, prompts
from tests.fakes import call_reply, execute_reply, submit_reply, text_reply, observation

COUNT_SQL = "SELECT COUNT(*) FROM items"
EMPTY_SQL = "SELECT id FROM items WHERE city = 'Paris'"


def different_queries(count):
    """Her biri dolu sonuç veren, birbirinden farklı sorgular: tekrar sayılmaz."""
    return [execute_reply(f"SELECT {number}") for number in range(1, count + 1)]


def recording(monkeypatch, calls):
    """Agent model'in her isteğini (model, temperature) olarak kaydeder; evaluation model'in isteği tool'suzdur."""
    fake = client.chat

    def chat(messages, tools=None, temperature=None, model=None):
        if tools:
            calls.append((model, temperature))
        return fake(messages, tools=tools, temperature=temperature, model=model)

    monkeypatch.setattr(client, "chat", chat)


def test_execute_then_submit(db, fake_model):
    replies, seen = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert answer["sql"] == COUNT_SQL and answer["label"] == "ok" and answer["stop_reason"] is None
    assert answer["tool_calls"] == 2 and answer["executions"] == 1  # final check sonucu cache'ten aldı
    assert "Table items (150 rows)" in seen[0][1]["content"]  # adım 1'in bağlamı modele gitti
    assert seen[1][-1]["role"] == "tool" and observation(seen[1][-1]) == "Columns: COUNT(*)\n1 rows:\n150"
    assert answer["prompt_tokens"] == 300  # agent model'in 2 isteği ve evaluation model


def test_submit_returns_the_chosen_query_not_the_last_one(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), execute_reply("SELECT id FROM items LIMIT 5"),  # ara sorgu
                submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert answer["label"] == "ok" and answer["sql"] == COUNT_SQL


def test_broken_output_is_rejected_and_counted(db, fake_model):
    replies, seen = fake_model
    replies += [text_reply("The answer is 150."), execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert answer["label"] == "ok" and answer["tool_calls"] == 3  # reddedilen cevap da budget'tan düştü
    assert observation(seen[1][-1]).startswith("Rejected: no valid tool call was found")


def test_wasted_calls_do_not_stop_the_agent(db, fake_model):
    replies, _ = fake_model
    replies += [text_reply("I am not sure.")] * config.MAX_TOOL_CALLS
    answer = agent.answer_question("How many items?", "", db)
    assert answer["tool_calls"] == config.MAX_TOOL_CALLS  # erken durma yok: budget'ın tamamı
    assert answer["label"] == "no_answer" and answer["stop_reason"] == "the tool-call budget ran out"


def test_error_and_empty_result_go_back_to_agent(db, fake_model):
    replies, seen = fake_model
    boston = "SELECT id FROM items WHERE city = 'Boston'"
    replies += [execute_reply("SELECT town FROM items"), execute_reply(EMPTY_SQL), execute_reply(boston),
                submit_reply(boston)]
    answer = agent.answer_question("Which items are in Boston?", "", db)
    assert observation(seen[1][-1]).startswith("Rejected before running: no such column: town. ")  # pre-check yakaladı
    assert observation(seen[2][-1]).startswith("Columns: id\nNo rows: the result is empty. If the query filters")
    assert answer["label"] == "ok" and answer["executions"] == 2  # ilk SQL çalıştırılmadı


def test_long_result_says_how_many_rows_are_shown(db, fake_model):
    replies, seen = fake_model
    replies += [execute_reply("SELECT id FROM items"), submit_reply("SELECT id FROM items")]
    agent.answer_question("List all items.", "", db)
    text = observation(seen[1][-1])
    assert f"150 rows (first {config.SHOWN_ROWS} shown):" in text  # kırpma
    assert len(text.splitlines()) == 2 + config.SHOWN_ROWS + 1  # başlık, satırlar ve kırpma notu
    assert text.endswith(execute_sql.TRIMMED_HINT)  # hepsini görmeden submit edebilir


def test_explored_queries_are_never_an_answer(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), execute_reply(EMPTY_SQL)] + different_queries(config.MAX_TOOL_CALLS - 2)
    answer = agent.answer_question("How many items?", "", db)
    assert answer["stop_reason"] == "the tool-call budget ran out"
    assert answer["label"] == "no_answer" and answer["sql"] is None  # hiçbir SQL submit edilmedi
    assert answer["error_message"] == ("No answer: no SQL query that runs without error was submitted (stop reason: "
                                       "the tool-call budget ran out).")


def test_repeated_sql_is_not_run_again(db, fake_model):
    replies, seen = fake_model
    replies += [execute_reply(COUNT_SQL), execute_reply("SELECT  COUNT(*)\nFROM items"),  # aynı SQL, farklı boşluk
                submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert answer["executions"] == 1 and answer["tool_calls"] == 3  # tekrar çalıştırılmadı ama budget'tan düştü
    assert observation(seen[2][-1]) == "Not run again: this exact call was already made and its result will not " \
                                     "change. Try a different query, or submit your answer. Its result was:\n" \
                                     "Columns: COUNT(*)\n1 rows:\n150"


def test_search_values_tool(db, fake_model):
    replies, seen = fake_model
    replies += [call_reply("search_values", {"query": "Los Angles"}), execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    agent.answer_question("Items in LA?", "", db)
    assert observation(seen[1][-1]) == "Values similar to 'Los Angles':\n- items.city = 'Los Angeles'"


def test_final_check_rejects_a_query_that_does_not_run(db, fake_model):
    replies, seen = fake_model
    replies += [submit_reply("SELECT town FROM items"), execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert observation(seen[1][-1]).startswith("Final check failed: Rejected before running: no such column: town. ")
    assert answer["label"] == "ok" and answer["sql"] == COUNT_SQL


def test_submit_without_running_the_query_first(db, fake_model):
    replies, _ = fake_model
    replies += [submit_reply(COUNT_SQL)]  # agent sorguyu önce execute_sql ile denemedi
    answer = agent.answer_question("How many items?", "", db)
    assert answer["label"] == "ok" and answer["tool_calls"] == 1 and answer["executions"] == 1  # final check çalıştırdı


def test_final_check_failing_twice_stops_the_agent(db, fake_model):
    replies, _ = fake_model
    replies += [submit_reply("SELECT town FROM items"), submit_reply("SELECT town FROM items")]
    answer = agent.answer_question("How many items?", "", db)
    assert answer["stop_reason"] == f"the final check failed {config.FINAL_CHECK_TRIES} times"
    assert answer["tool_calls"] == config.FINAL_CHECK_TRIES and answer["label"] == "no_answer"
    last = answer["steps"][-1]["result"]  # son not experience log'da kalır, altında neden
    assert last.startswith("Final check failed: Rejected before running: no such column: town")
    assert last.endswith(f"Stopped: the final check failed {config.FINAL_CHECK_TRIES} times.")


def test_empty_result_is_accepted(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply(EMPTY_SQL), submit_reply(EMPTY_SQL)]
    answer = agent.answer_question("Which items are in Paris?", "", db)
    assert answer["label"] == "ok" and answer["sql"] == EMPTY_SQL


def test_every_question_is_written_to_the_experience_log(db, fake_model):
    """Kullanımda (ör. run.py) da her soru loga girer; doğru SQL olmadığı için correct boş kalır."""
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    agent.answer_question("How many items?", "", db)
    record = json.loads(config.EXPERIENCE_LOG.read_text())
    assert record["split"] == "use" and record["correct"] is None and record["label"] == "ok"
    assert record["agent_model"] == config.AGENT_MODEL and record["evaluation_model"] == config.EVALUATION_MODEL
    assert record["messages"][1]["content"].endswith("Question: How many items?")  # adım 1'in bağlamı
    assert record["messages"][-1]["content"] == "Accepted."
    assert record["tools"] == prompts.TOOLS  # eğitimde konuşmanın yanında modele sunulan tool tanımları


def test_agent_is_reminded_to_submit_when_the_budget_is_almost_gone(db, fake_model):
    replies, seen = fake_model
    replies += different_queries(config.MAX_TOOL_CALLS)
    agent.answer_question("How many items?", "", db)
    last_agent_turn = seen[config.MAX_TOOL_CALLS - 1][-1]["content"]  # agent'ın son isteğinden önceki not
    assert last_agent_turn.endswith("[1 tool call(s) left. If a query you ran answers the question, call submit with it now.]")


def test_remaining_budget_is_shown_under_every_result(db, fake_model):
    replies, seen = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert seen[1][-1]["content"].endswith(f"\n[{config.MAX_TOOL_CALLS - 1} tool call(s) left.]")
    assert answer["steps"][0]["result"] == "Columns: COUNT(*)\n1 rows:\n150"  # adım kaydında budget notu yok


def test_third_repeat_of_the_same_call_stops_the_agent(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL)] * (config.MAX_REPEATS + 1)
    answer = agent.answer_question("How many items?", "", db)
    assert answer["stop_reason"] == f"the same call was repeated {config.MAX_REPEATS} times"
    assert answer["tool_calls"] == config.MAX_REPEATS + 1 and answer["label"] == "no_answer"
    assert answer["steps"][-1]["result"] == f"Stopped: the same call was repeated {config.MAX_REPEATS} times."


def test_stuck_agent_samples_its_next_step(db, fake_model, monkeypatch):
    replies, _ = fake_model
    replies += [text_reply("hmm"), execute_reply(COUNT_SQL)] + different_queries(2)
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    calls = []
    recording(monkeypatch, calls)
    agent.answer_question("How many items?", "", db)
    retry = config.RETRY_TEMPERATURE
    assert [temperature for _, temperature in calls] == [None, retry, None, None, None, retry]  # ret ve tekrardan sonra


def test_agent_samples_after_a_query_rejected_by_the_pre_check(db, fake_model, monkeypatch):
    replies, _ = fake_model
    replies += [execute_reply("SELECT town FROM items"), execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    calls = []
    recording(monkeypatch, calls)
    agent.answer_question("How many items?", "", db)
    assert [temperature for _, temperature in calls] == [None, config.RETRY_TEMPERATURE, None]  # "no such column"dan sonra


def test_agent_model_error_stops_the_agent_and_is_logged(db, fake_model, monkeypatch):
    def agent_model_down(messages, tools=None, temperature=None, model=None):
        raise RuntimeError("Insufficient Memory")

    monkeypatch.setattr(client, "chat", agent_model_down)
    answer = agent.answer_question("How many items?", "", db)
    assert answer["stop_reason"] == "the agent model gave an error: Insufficient Memory"
    assert answer["label"] == "no_answer"
    record = json.loads(config.EXPERIENCE_LOG.read_text())
    assert record["stop_reason"] == answer["stop_reason"]  # soru experience log'dan kaybolmadı


def test_rejected_answer_comes_back_to_the_agent(db, fake_model, monkeypatch):
    monkeypatch.setattr(submit, "evaluate_answer", lambda sql, context: (sql == COUNT_SQL, "It lists ids."))
    replies, _ = fake_model
    replies += [execute_reply(EMPTY_SQL), submit_reply(EMPTY_SQL),  # reddedildi: gerekçe agent'a döner
                execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]  # agent düzeltti
    answer = agent.answer_question("How many items?", "", db)
    assert answer["steps"][1]["result"] == submit.REVIEWER_NOTE.format(reason="It lists ids.")
    assert answer["label"] == "ok" and answer["sql"] == COUNT_SQL and answer["stop_reason"] is None


def test_second_rejected_answer_stops_the_agent_with_the_last_one_as_fallback(db, fake_model, monkeypatch):
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL), execute_reply(EMPTY_SQL), submit_reply(EMPTY_SQL)]
    fake = client.chat

    def evaluation_model_says_no(messages, **kwargs):
        if messages[0]["content"] == prompts.EVALUATE_ANSWER:
            return text_reply('{"reason": "Wrong.", "correct": false}')
        return fake(messages, **kwargs)

    monkeypatch.setattr(client, "chat", evaluation_model_says_no)
    answer = agent.answer_question("How many items?", "", db)
    assert answer["steps"][-1]["result"].endswith(f"Stopped: the final check failed {config.FINAL_CHECK_TRIES} times.")
    assert [evaluation["sql"] for evaluation in answer["evaluations"]] == [COUNT_SQL, EMPTY_SQL]  # her karar kayıtlı
    assert answer["label"] == "fallback" and answer["sql"] == EMPTY_SQL  # submit edilen ve çalışan son SQL


def test_rejected_answer_is_the_fallback_when_the_budget_runs_out(db, fake_model, monkeypatch):
    monkeypatch.setattr(submit, "evaluate_answer", lambda sql, context: (False, "Wrong."))
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    replies += [text_reply("I am not sure.")] * (config.MAX_TOOL_CALLS - 2)
    answer = agent.answer_question("How many items?", "", db)
    assert answer["stop_reason"] == "the tool-call budget ran out"
    assert answer["label"] == "fallback" and answer["sql"] == COUNT_SQL


def test_submit_without_the_semicolon_uses_the_cache(db, fake_model):
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL + ";"), submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert answer["label"] == "ok" and answer["executions"] == 1  # aynı sorgu: final check sonucu cache'ten aldı


def test_answer_is_accepted_when_the_evaluation_model_cannot_be_reached(db, fake_model, monkeypatch):
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    fake = client.chat

    def evaluation_model_down(messages, **kwargs):
        if messages[0]["content"] == prompts.EVALUATE_ANSWER:
            raise RuntimeError("Modele ulaşılamadı")
        return fake(messages, **kwargs)

    monkeypatch.setattr(client, "chat", evaluation_model_down)
    answer = agent.answer_question("How many items?", "", db)
    assert answer["label"] == "ok" and answer["sql"] == COUNT_SQL  # agent'ın cevabı kaybolmadı
    assert answer["evaluation_error"] == "Modele ulaşılamadı"
    record = json.loads(config.EXPERIENCE_LOG.read_text())
    assert record["evaluation_error"] == "Modele ulaşılamadı"


def test_agent_and_evaluation_requests_go_to_their_own_models(db, fake_model, monkeypatch):
    monkeypatch.setattr(config, "AGENT_MODEL", "agent")
    monkeypatch.setattr(config, "EVALUATION_MODEL", "judge")
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    models = []
    fake = client.chat

    def chat(messages, tools=None, temperature=None, model=None):
        models.append(model)
        return fake(messages, tools=tools, temperature=temperature, model=model)

    monkeypatch.setattr(client, "chat", chat)
    agent.answer_question("How many items?", "", db)
    assert models == ["agent", "agent", "judge"]  # iki agent adımı, sonra submit'in değerlendirmesi


def test_agent_model_can_also_be_the_evaluation_model(db, fake_model, monkeypatch):
    monkeypatch.setattr(config, "AGENT_MODEL", config.EVALUATION_MODEL)
    replies, _ = fake_model
    replies += [execute_reply(COUNT_SQL), submit_reply(COUNT_SQL)]
    answer = agent.answer_question("How many items?", "", db)
    assert answer["label"] == "ok" and len(answer["evaluations"]) == 1  # cevabı yine evaluation model değerlendirdi
    record = json.loads(config.EXPERIENCE_LOG.read_text())
    assert record["agent_model"] == record["evaluation_model"] == config.EVALUATION_MODEL


def reply_with(name, arguments, text=""):
    return {"text": text, "tool_calls": [{"id": "c1", "function": {"name": name, "arguments": arguments}}]}


def test_valid_call_is_read():
    step = agent.read_tool_call(reply_with("search_values", '{"query": "Boston"}'))
    assert step["error"] is None
    assert step["tool"] == "search_values" and step["args"] == {"query": "Boston"} and step["id"] == "c1"


def test_every_unreadable_call_gets_the_same_rejection():
    unreadable = [{"text": "The answer is 150.", "tool_calls": []},  # düz metin
                  reply_with("drop_table", "{}"),  # olmayan tool
                  reply_with("search_values", '{"query": "Boston"'),  # bozuk JSON
                  reply_with("search_values", '["Boston"]'),  # object değil
                  reply_with("search_values", '{"query": "  "}'),  # boş argument
                  reply_with("search_values", '{"query": 123}'),  # metin değil
                  reply_with("submit", "{}"),  # argument yok
                  reply_with("submit", '{"sql": "```sql\\n```"}'),  # temizlenince boş
                  reply_with("execute_sql", '{"sql": "SELECT \'\\ud800\'"}')]  # UTF-8'e çevrilemiyor
    for reply in unreadable:
        step = agent.read_tool_call(reply)
        assert step["error"] == agent.REJECTED_CALL
        assert step["id"] is None and step["arguments"] == "{}"  # bozuk argument'lar konuşma geçmişine girmez


def test_only_first_of_many_calls_is_taken():
    reply = {"text": "", "tool_calls": [
        {"id": "a", "function": {"name": "search_values", "arguments": '{"query": "Boston"}'}},
        {"id": "b", "function": {"name": "submit", "arguments": '{"sql": "SELECT 1"}'}},
    ]}
    assert agent.read_tool_call(reply)["args"] == {"query": "Boston"}


def test_code_fences_and_comments_are_removed_from_sql():
    step = agent.read_tool_call(reply_with("execute_sql", '{"sql": "```sql\\n-- count them\\nSELECT 1\\n```"}'))
    assert step["error"] is None and step["args"]["sql"] == "SELECT 1"
    assert agent.clean_sql("```sqlite\nSELECT 1") == "SELECT 1"  # kapanmamış blok
    assert agent.clean_sql("SELECT 1\n```") == "SELECT 1"  # yalnızca kapanış işareti
    assert agent.clean_sql("SELECT 1 -- son yorum kalır") == "SELECT 1 -- son yorum kalır"
    assert agent.clean_sql("/* count items */\nSELECT COUNT(*) FROM items") == "SELECT COUNT(*) FROM items"
    assert agent.clean_sql("```sql\nSELECT 1\n```\nThis counts rows.") == "SELECT 1"


def past(*steps):
    return Context("q", "", "db", steps=list(steps))


def test_repeat_rules():
    old = {"tool": "execute_sql", "args": {"sql": "SELECT 1"}, "result": "Columns: 1"}
    same_sql = {"tool": "execute_sql", "args": {"sql": " SELECT   1 "}, "error": None}
    assert agent.earlier_calls(same_sql, past(old)) == [old]
    other_sql = {"tool": "execute_sql", "args": {"sql": "SELECT 2"}, "error": None}
    assert agent.earlier_calls(other_sql, past(old)) == []
    search = {"tool": "search_values", "args": {"query": "Boston"}, "result": "..."}
    assert agent.earlier_calls(dict(search, error=None), past(search, search)) == [search, search]  # tekrarlar sayılır
    submitted = {"tool": "submit", "args": {"sql": "SELECT 1"}, "result": "Final check failed: ..."}
    assert agent.earlier_calls(dict(submitted, error=None), past(submitted)) == []  # submit'i final check sınırlar
    rejected = {"tool": None, "args": {}, "result": "Rejected: ..."}  # reddedilen çağrının argument'ı yok
    assert agent.earlier_calls(other_sql, past(rejected)) == []
    broken = {"tool": None, "args": {}, "error": "Rejected: ..."}
    assert agent.earlier_calls(broken, past(old)) == []
