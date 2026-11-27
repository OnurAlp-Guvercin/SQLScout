"""IDE'den örnek bir train sorusunu normal akışta çalıştırır; experience log'a ve memory'ye yazmaz. Agent model yerel
sunucuda (mlx_lm.server açık olmalı), evaluation model API'de. Breakpoint'ler harness/ ve llm/ içinde çalışır."""

from unittest.mock import patch

from harness import agent
from harness.context import memory
from run import EXAMPLE_DB, EXAMPLE_EVIDENCE, EXAMPLE_QUESTION, show_step


def main():
    with patch.object(agent, "write_experience"), patch.object(memory, "add"):  # kayıtlar diske yazılmaz
        answer = agent.answer_question(EXAMPLE_QUESTION, EXAMPLE_EVIDENCE, str(EXAMPLE_DB), show_step=show_step)
    print(f"Label: {answer['label']}")
    print(f"SQL: {answer['sql']}")
    print(f"Durma nedeni: {answer['stop_reason']}")


if __name__ == "__main__":
    main()
