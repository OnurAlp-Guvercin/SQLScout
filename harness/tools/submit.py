"""Adım 7: submit tool'u. Submit edilen SQL iki kapıdan geçer: hatasız çalışıyor mu, evaluation model doğru buluyor mu.
Geçerse cevap olur; geçmezse gerekçesi agent'a not olarak döner, 2. seferde agent durur."""

import json
import sys

import config
from harness.context import prepare
from harness.state import Context
from harness.tools import execute_sql
from llm import client, prompts

NO_API_KEY = (f"no API key ({client.LLM_API_KEY_NAME} in .env): the answer was accepted without the evaluation "
              "model")
EVALUATION_OFF = "the evaluation model is turned off (config.EVALUATION = False): the answer was accepted without it"
REVIEWER_NOTE = ("A reviewer judged this query to be wrong for the question: {reason} Check it against the question "
                 "and the evidence, run a corrected query and submit it.")


def run(sql, context):
    """Agent submit(sql) çağırınca. İki kapı sırayla: hatasız çalışıyor mu (geçerse SQL fallback adayı olur), evaluation
    model doğru buluyor mu. Geçmeyen kapının notu döner ve bir hak düşer. Return: {"done", "note", "stopped"}."""
    note = runs_without_error(sql, context)
    if note:
        return fail(note, context)
    context.submitted_sql = sql

    correct, reason = evaluate_answer(sql, context)
    if correct:
        return {"done": True, "note": None, "stopped": None}
    return fail(REVIEWER_NOTE.format(reason=reason), context)


def fail(note, context):
    """Bir kapı geçilmedi: not döner ve bir hak düşer. FINAL_CHECK_TRIES'a ulaşınca agent durur; notun altına neden
    yazılır."""
    context.final_check_fails += 1
    if context.final_check_fails >= config.FINAL_CHECK_TRIES:
        reason = f"the final check failed {config.FINAL_CHECK_TRIES} times"
        return {"done": False, "note": f"{note}\nStopped: {reason}.", "stopped": reason}
    return {"done": False, "note": note, "stopped": None}


def evaluate_answer(sql, context):
    """Evaluation model'e başlangıç bağlamını (memory örnekleri olmadan), SQL'i ve sonucunu verip "doğru mu?" diye
    sorar. Return: (correct, reason); karar context.evaluations'a yazılır. Model cevap vermezse agent'ın cevabı
    kaybolmasın diye kabul edilir ve hata context.evaluation_error'da kalır. Evaluation model kapalıysa
    (config.EVALUATION) ya da API key yoksa ona gidilmez: cevap kabul edilir ve nedeni context.evaluation_error'da
    kalır."""
    if not config.EVALUATION:
        context.evaluation_error = EVALUATION_OFF
        return True, ""
    if not has_evaluation_model():
        context.evaluation_error = NO_API_KEY
        return True, ""
    result = execute_sql.format_result(execute_sql.run_sql(sql, context, answer=True), hint=False)  # cache'ten gelir
    question = prepare.build_context(context.question, context.evidence, context.db_path)
    question = f"{question}\n\nSQL query:\n```sql\n{sql}\n```\nIts result:\n{result}"
    messages = [{"role": "system", "content": prompts.EVALUATE_ANSWER}, {"role": "user", "content": question}]
    try:
        reply = client.chat(messages, config.EVALUATION_MODEL, config.EVALUATION_MODEL_URL, temperature=0)
    except RuntimeError as error:
        context.evaluation_error = str(error)
        return True, ""
    context.count_usage(reply)
    correct, reason = read_review(reply["text"])
    context.evaluations.append({"sql": sql, "approved": correct, "reason": reason})
    return correct, reason


def has_evaluation_model():
    """Evaluation model çağrılabilir mi: API'deyse (https) key gerekir, yerel sunucuda gerekmez."""
    return not config.EVALUATION_MODEL_URL.startswith("https://") or client.api_key() is not None


def read_review(text):
    """'{"reason": "It counts every item.", "correct": true}' → (True, "It counts every item."). Okunamazsa ya da
    "correct" true/false değilse onaylanmamış sayılır."""
    try:
        review, _ = json.JSONDecoder().raw_decode(text[text.find("{"):])  # ilk JSON object'i; sonrası önemsenmez
    except json.JSONDecodeError:
        review = None
    if not isinstance(review, dict) or not isinstance(review.get("correct"), bool):
        return False, "Unreadable review: " + text.strip()[:200]
    return review["correct"], str(review.get("reason", ""))


def runs_without_error(sql, context):
    """Geçerse None, geçmezse dönecek not: pre-check'ten geçmeli ve ANSWER_TIMEOUT_SECONDS içinde hatasız çalışmalı."""
    note = execute_sql.check(context.db_path, sql)
    if note:
        return f"Final check failed: {note}"
    result = execute_sql.run_sql(sql, context, answer=True)
    if not result["ok"]:
        return f"Final check failed: the query gives an error: {result['error']}"
    return None


if __name__ == "__main__":  # python harness/tools/submit.py ["SQL"]: örnek bir soruda final check (evaluation model'e gider)
    db_path = config.BIRD_TRAIN_DIR / "train_databases" / "trains" / "trains.sqlite"
    question = "Please list the IDs of all the cars on train no.1 that have 2 wheels."
    evidence = "train no.1 refers to train_id = 1; 2 wheels refers to wheels = 2"
    sql = sys.argv[1] if len(sys.argv) > 1 else "SELECT id FROM cars WHERE train_id = 1 AND wheels = 2"
    context = Context(question, evidence, str(db_path))
    print(run(sql, context))
    print(context.evaluations)
