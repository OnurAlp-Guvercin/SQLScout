"""Adım 2 ve 8: agent loop. Agent model her turda tek bir tool çağırır, harness onu çalıştırır ve sonucu geri verir.
Cevap kabul edilmeden durursa fallback answer döner. Soru bitince experience log yazılır."""

import json
import time
import uuid
from pathlib import Path

import config
from harness.context import memory, prepare
from harness.state import Context
from harness.tools import execute_sql, search_values, submit
from llm import client, prompts

RETRY_TEMPERATURE = 0.7  # son çağrı reddedildiyse ya da tekrarsa sıradaki adım bununla örneklenir (0'da aynısı gelir)
BUDGET_WARNING = 2  # kalan budget her sonucun altında yazar; bu kadar kalınca "submit et" hatırlatması da eklenir

ARGUMENTS = {"search_values": "query", "execute_sql": "sql", "submit": "sql"}  # her tool'un tek argument'ı
REJECTED_CALL = ("Rejected: no valid tool call was found in your reply. Call exactly one of the tools (search_values, "
                 "execute_sql, submit) with its argument. To give your final answer, call submit with the SQL query "
                 "that answers the question.")


def answer_question(question, evidence, db_path, tags=None, score=None, show_step=None):
    """Bir soruyu baştan sona çözer. tags: experience log'a eklenecek bilgiler (ör. split). score: cevabı gold'a göre
    puanlayan fonksiyon; yalnızca değerlendirmede verilir, cevap kesinleşince çağrılır, agent onu görmez."""
    tags = tags or {}
    context = Context(question, evidence, db_path, show_step=show_step)
    examples = memory.similar(question, evidence, tags.get("run")) if config.MEMORY else []
    context.messages = [{"role": "system", "content": prompts.AGENT},
                        {"role": "user", "content": prepare.build_context(question, evidence, db_path, examples)}]
    try:
        result = run_steps(context)
    except RuntimeError as error:  # agent model cevap vermedi (ör. yerel sunucunun belleği doldu)
        context.stop_reason = f"the agent model gave an error: {error}"
        result = None
    if result is None:
        result = fallback_answer(context)  # adım 8
    result["correct"] = None if score is None else result["sql"] is not None and score(result["sql"])
    result["memory_examples"] = [example["question"] for example in examples]
    write_experience(context, result, tags)
    if config.MEMORY and result["sql"] is not None:
        label = "unchecked" if result["evaluation_error"] else result["label"]  # kontrolsüz cevap örnek olmaz
        memory.add([{"question": question, "evidence": evidence, "sql": result["sql"], "split": tags.get("split", "use"),
                     "run": tags.get("run"), "correct": result["correct"], "label": label}])
    return result


def run_steps(context):
    """Budget boyunca döngü. Return: kabul edilen cevap, ya da agent durunca None (nedeni context.stop_reason)."""
    for calls_left in range(config.MAX_TOOL_CALLS - 1, -1, -1):
        step = next_step(context)  # adım 2
        context.calls += 1
        outcome = take_step(step, context)  # adım 3–7
        if outcome == "accepted":
            return context.answer(step["args"]["sql"], "ok")
        if outcome == "stopped":
            return None
        if calls_left:  # kalan budget son observation'ın altına (yalnızca modele giden mesaja)
            note = f"\n[{calls_left} tool call(s) left."
            if calls_left <= BUDGET_WARNING:
                note += " If a query you ran answers the question, call submit with it now."
            context.messages[-1]["content"] += note + "]"
    context.stop_reason = "the tool-call budget ran out"
    return None


def next_step(context):
    """Agent model'den sıradaki tool call. Temperature 0; son çağrı reddedildiyse ya da tekrarsa aynı girdiye yine aynı
    cevap geleceği için RETRY_TEMPERATURE ile örneklenir."""
    temperature = RETRY_TEMPERATURE if context.stuck else None
    reply = client.chat(context.messages, config.AGENT_MODEL, config.AGENT_MODEL_URL, temperature=temperature,
                        tools=prompts.TOOLS)
    context.count_usage(reply)
    return read_tool_call(reply)


def take_step(step, context):
    """Tek bir tool call'u çalıştırır, sonucunu konuşmaya ekler. Return: "accepted", "stopped" ya da None."""
    earlier = earlier_calls(step, context)
    if step["error"]:
        result = step["error"]
    elif len(earlier) >= config.MAX_REPEATS:
        context.stop_reason = f"the same call was repeated {config.MAX_REPEATS} times"
        context.add(step, f"Stopped: {context.stop_reason}.")
        return "stopped"
    elif earlier:
        result = ("Not run again: this exact call was already made and its result will not change. Try a different "
                  "query, or submit your answer. Its result was:\n" + earlier[0]["result"])
    elif step["tool"] == "search_values":
        result = search_values.run(step["args"]["query"], context)  # adım 3
    elif step["tool"] == "execute_sql":
        result = execute_sql.run(step["args"]["sql"], context)  # adım 4–6
    else:
        outcome = submit.run(step["args"]["sql"], context)  # adım 7
        if outcome["done"]:
            context.add(step, "Accepted.")
            return "accepted"
        result = outcome["note"]
        if outcome["stopped"]:
            context.add(step, result)
            context.stop_reason = outcome["stopped"]
            return "stopped"
    context.add(step, result)
    context.stuck = bool(step["error"] or earlier) or result.startswith(("Rejected", "Final check failed: Rejected"))
    return None


def read_tool_call(reply):
    """Modelin cevabını tek bir tool call olarak okur (birden çoksa ilki). Okunamazsa step["error"] dolu olur: çağrı
    reddedilir, budget yine düşer. SQL argument'ı clean_sql ile temizlenir."""
    step = {"tool": None, "args": {}, "id": None, "arguments": "{}", "text": reply["text"], "error": None}
    try:
        call = reply["tool_calls"][0]
        arguments = call["function"].get("arguments") or "{}"
        arguments = arguments if isinstance(arguments, str) else json.dumps(arguments)
        args = json.loads(arguments)
        name = call["function"]["name"]
        value = args[ARGUMENTS[name]]
        if name != "search_values" and isinstance(value, str):
            value = args["sql"] = clean_sql(value)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("empty argument")
        json.dumps(args, ensure_ascii=False).encode()  # tek başına "\ud800" gibi kaçışlar SQLite'ı çökertir
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):  # biçimi bozuk, tool yok ya da argument eksik
        step["error"] = REJECTED_CALL
        return step
    step.update(tool=name, args=args, id=call.get("id") or "call_" + uuid.uuid4().hex[:8], arguments=arguments)
    return step


def clean_sql(sql):
    """SQL'in etrafındaki ```sql işaretlerini (kapanıştan sonraki metinle birlikte) ve baştaki -- ya da /* */
    yorumlarını atar; küçük modeller bunları sık ekler. Ör. "```sql\nSELECT 1\n```" → "SELECT 1"."""
    sql = sql.strip()
    if sql.startswith("```"):
        sql = sql[3:]
        for word in ("sqlite", "sql"):
            if sql.lower().startswith(word):
                sql = sql[len(word):]
                break
    sql = sql.split("```")[0].strip()
    while sql.startswith(("--", "/*")):
        end = "\n" if sql.startswith("--") else "*/"
        sql = sql.partition(end)[2].strip()
    return sql


def earlier_calls(step, context):
    """Bu çağrının daha önce yapılmış aynıları (aynı tool, aynı argument; SQL'de boşluklar önemsiz). submit ve
    reddedilen çağrılar tekrar sayılmaz: submit'i final check sınırlar."""
    if step["error"] or step["tool"] == "submit":
        return []
    same = []
    for old in context.steps:
        if old["tool"] != step["tool"] or not old["args"]:
            continue
        if step["tool"] == "execute_sql":
            match = execute_sql.sql_key(old["args"]["sql"]) == execute_sql.sql_key(step["args"]["sql"])
        else:
            match = old["args"] == step["args"]
        if match:
            same.append(old)
    return same


def fallback_answer(context):
    """Adım 8: hiçbir cevap kabul edilmediyse submit edilen ve hatasız çalışan son SQL (fallback, düşük güven); yoksa
    cevap yok (no_answer) ve nedeni. Keşif sorguları hiçbir zaman cevap olmaz."""
    if context.submitted_sql is None:
        message = f"No answer: no SQL query that runs without error was submitted (stop reason: {context.stop_reason})."
        return context.answer(None, "no_answer", error_message=message)
    return context.answer(context.submitted_sql, "fallback")


def write_experience(context, result, tags):
    """Experience log: her soru bir satır (run.py, evaluate, kullanım). Agent model'in gördüğü konuşmanın tamamı, modele
    sunulan tool tanımları, model adları ve cevap; ileride agent'ın eğitim verisi. correct yalnızca değerlendirmede dolu."""
    record = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "split": "use", **tags, "db_id": Path(context.db_path).stem,
              "question": context.question, "evidence": context.evidence, "sql": result["sql"], "label": result["label"],
              "correct": result["correct"], "stop_reason": result["stop_reason"],
              "evaluation_error": result["evaluation_error"], "agent_model": config.AGENT_MODEL,
              "evaluation_model": config.EVALUATION_MODEL, "tools": prompts.TOOLS, "messages": context.messages}
    config.EXPERIENCE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(config.EXPERIENCE_LOG, "a") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")


if __name__ == "__main__":  # örnek bir train sorusu (agent model yerel sunucuda); experience log'a ve memory'ye yazar
    db_path = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
    question = "Please list the IDs of all the cars on train no.1 that have 2 wheels."
    evidence = "train no.1 refers to train_id = 1; 2 wheels refers to wheels = 2"
    answer = answer_question(question, evidence, str(db_path),
                             show_step=lambda number, step: print(number, step["tool"], step["args"], "→", step["result"]))
    print(answer["label"], answer["sql"], answer["stop_reason"])
