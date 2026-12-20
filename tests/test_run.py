"""run.py testleri: tek bir sorunun experience log'u."""

import json
from argparse import Namespace

import config
import run
from llm import prompts


def test_a_question_is_written_to_the_experience_log():
    args = Namespace(db="data/shop/shop.sqlite", question="How many items?", evidence="")
    answer = {"sql": "SELECT COUNT(*) FROM items", "label": "ok", "correct": None, "messages": [{"role": "system"}]}
    run.write_experience(args, answer)
    run.write_experience(args, answer)
    records = [json.loads(line) for line in config.EXPERIENCE_LOG.read_text().splitlines()]
    assert len(records) == 2  # her çalıştırma sona eklenir
    assert records[0]["split"] == "use" and records[0]["db_id"] == "shop" and records[0]["question"] == "How many items?"
    assert records[0]["agent_model"] == config.AGENT_MODEL and records[0]["messages"] == [{"role": "system"}]
    assert records[0]["tools"] == prompts.TOOLS  # eğitimde konuşmanın yanında modele sunulan tool tanımları
