"""experiments/report.py testleri: özetteki sayımlar."""

from experiments import report


def test_tool_names_come_from_the_conversation():
    call = {"function": {"name": "search_values", "arguments": "{}"}}
    row = {"messages": [{"role": "system"}, {"role": "assistant", "tool_calls": [call]}, {"role": "tool"}]}
    assert report.tool_names(row) == ["search_values"]


def test_old_result_rows_without_the_conversation_use_their_steps():
    assert report.tool_names({"steps": [{"tool": "execute_sql"}, {"tool": "submit"}]}) == ["execute_sql", "submit"]
