"""training/2_rejection_sampling.py: SFT verisinin seçimi (hangi konuşmalar girer, uzun/kısa oranı)."""

import importlib

import pytest

import config

rejection_sampling = importlib.import_module("training.2_rejection_sampling")


def record(calls, correct=True, label="ok", rejected=False):
    """calls tool call'lı sahte bir sonuç satırı; rejected: tool call'suz (reddedilen) bir adım da var."""
    messages = [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}]
    for number in range(calls):
        call = {"id": f"call_{number}", "type": "function", "function": {"name": "execute_sql", "arguments": "{}"}}
        messages += [{"role": "assistant", "content": "", "tool_calls": [call]}, {"role": "tool", "content": "ok"}]
    if rejected:
        messages += [{"role": "assistant", "content": "bozuk"}, {"role": "user", "content": "Rejected"}]
    return {"correct": correct, "label": label, "messages": messages}


def test_only_correct_accepted_conversations_without_rejected_steps_enter():
    records = [record(3), record(3, correct=False), record(3, label="fallback"), record(3, rejected=True), record(2),
               record(2, correct=None)]
    long, short = rejection_sampling.split_by_length(records)
    assert long == [records[0]]
    assert short == [records[4]]


def test_only_a_train_run_of_the_evaluation_model_is_used():
    rejection_sampling.check_run({"split": "train", "config": {"config.AGENT_MODEL": config.EVALUATION_MODEL}})
    with pytest.raises(SystemExit):
        rejection_sampling.check_run({"split": "dev", "config": {"config.AGENT_MODEL": config.EVALUATION_MODEL}})
    with pytest.raises(SystemExit):
        rejection_sampling.check_run({"split": "train", "config": {"config.AGENT_MODEL": "models/Qwen3.5-0.8B"}})


def test_more_than_two_tool_calls_is_long():
    long, short = rejection_sampling.split_by_length([record(1), record(2), record(3), record(7)])
    assert [rejection_sampling.tool_calls(item) for item in long] == [3, 7]
    assert [rejection_sampling.tool_calls(item) for item in short] == [1, 2]


def test_short_ones_are_sampled_so_long_ones_are_long_share_of_the_result():
    long = [record(3) for _ in range(36)]
    short = [record(2) for _ in range(200)]
    chosen = rejection_sampling.sample_short(long, short)
    assert len(chosen) == 64
    assert all(item in short for item in chosen)
    assert chosen == rejection_sampling.sample_short(long, short)  # aynı seed, aynı örnek


def test_all_short_ones_are_kept_if_there_are_not_enough():
    long = [record(3) for _ in range(36)]
    short = [record(2) for _ in range(10)]
    assert len(rejection_sampling.sample_short(long, short)) == 10
