"""IDE'den BIRD dev'den örnek bir soruyu normal akışta çalıştırır; experience log'a ve memory'ye yazmaz. Agent model
yerel sunucuda (mlx_lm.server açık olmalı), evaluation model API'de. Breakpoint'ler harness/ ve llm/ içinde çalışır.
Soru EXAMPLE_ID ile seçilir (BIRD'ün question_id'si) ya da komut satırından: python debug.py 621

mlx_lm.server --model models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged --port 8080 --chat-template-args '{"enable_thinking":false}'
"""

import sys
from unittest.mock import patch

from experiments.evaluate import database_path
from harness import agent
from harness.context import memory
from run import show_step

EXAMPLE_ID = 621

# question_id: (db_id, soru, evidence). Yorum: en iyi modelin (round2) test setindeki sonucu.
EXAMPLES = {
    4: ("california_schools",  # doğru
        "Please list the phone numbers of the direct charter-funded schools that are opened after 2000/1/1.",
        "Charter schools refers to `Charter School (Y/N)` = 1 in the frpm"),
    99: ("financial",  # doğru
         "Among the accounts who have loan validity more than 12 months, list out the accounts that have the highest "
         "approved amount and have account opening date in 1993.",
         "Loan validity more than 12 months refers to duration > 12"),
    196: ("toxicology",  # doğru
          "In the non-carcinogenic molecules, how many contain chlorine atoms?",
          "non-carcinogenic molecules refers to label = '-'; chlorine atoms refers to element = 'cl'"),
    213: ("toxicology",  # yanlış
          "What type of bond is there between the atoms TR004_8 and TR004_20?",
          "type of bond refers to bond_type; between the atoms TR004_8 and TR004_20 refers to atom_id = 'TR004_8' AND "
          "atom_id2 = 'TR004_20' OR another way around"),
    355: ("card_games",  # doğru
          "What is the keyword found on card 'Angel of Mercy'?",
          "Angel of Mercy' is the name of card;"),
    531: ("codebase_community",  # doğru
          "Which user has a higher reputation, Harlan or Jarrod Dixon?",
          "\"Harlan\" and \"Jarrod Dixon\" are both DisplayName; highest reputation refers to Max(Reputation)"),
    621: ("codebase_community",  # doğru (test setinde değil; bütün dev koşusundan)
          "What are the name of badges that users who have the lowest reputation obtained?",
          "lowest reputation refers to Min(Reputation); user refers to UserId"),
    723: ("superhero",  # doğru
          "Among the superheroes with blue eyes, how many of them have the super power of \"Agility\"?",
          "blue eyes refers to colour = 'Blue' and eye_colour_id = colour.id; super power of \"Agility\" refers to "
          "power_name = 'Agility'"),
    862: ("formula_1",  # doğru
          "For the Bahrain Grand Prix in 2007, how many drivers not finished the game?",
          "Bahrain Grand Prix refers to races.name = 'Bahrain Grand Prix'; drivers who finished the race refers to "
          "time is not empty (i.e. time IS NOT NULL);"),
    1022: ("european_football_2",  # doğru
           "What is the preferred foot when attacking of the player with the lowest potential?",
           "preferred foot when attacking refers to preferred_foot; lowest potential refers to MIN(potential);"),
    1037: ("european_football_2",  # yanlış
           "Calculate the percentage of players who prefer left foot, who were born between 1987 and 1992.",
           "players who prefer left foot refers to preferred_foot = 'left'; percentage of players who prefer left foot "
           "= DIVIDE(MULTIPLY((SUM(preferred_foot = 'left'), 100)), COUNT(player_fifa_api_id)); born between 1987 and "
           "1992 refers to YEAR(birthday) BETWEEN '1987' AND '1992';"),
    1162: ("thrombosis_prediction",  # doğru
           "How many female patients who came at the hospital in 1997 was immediately followed at the outpatient "
           "clinic?",
           "female refers to sex = 'F'; came at the hospital in 1997 refers to year(Description) = '1997'; immediately "
           "followed at the outpatient clinic refers to Admission = '-'"),
    1317: ("student_club",  # doğru
           "Among the students from the Student_Club who attended the event \"Women's Soccer\", how many of them want "
           "a T-shirt that's in medium size?",
           "Women's Soccer is an event name; T-shirt that is in medium size refers to t_shirt_size = 'Medium'"),
    1484: ("debit_card_specializing",  # doğru
           "How many more \"discount\" gas stations does the Czech Republic have compared to Slovakia?",
           "Czech Republic can be represented as the Country value in gasstations table is 'CZE'; Slovakia can be "
           "represented as the Country value in the gasstations table is 'SVK';  Computation of more \"discount\" gas "
           "stations= Total no. of discount gas stations in Czech Republic - Total no. of discount gas stations in "
           "Slovakia"),
}


def main(example_id):
    db_id, question, evidence = EXAMPLES[example_id]
    print(f"Soru {example_id} ({db_id}): {question}")
    with patch.object(agent, "write_experience"), patch.object(memory, "add"):  # kayıtlar diske yazılmaz
        answer = agent.answer_question(question, evidence, str(database_path(db_id)), show_step=show_step)
    print(f"Label: {answer['label']}")
    print(f"SQL: {answer['sql']}")
    print(f"Durma nedeni: {answer['stop_reason']}")


if __name__ == "__main__":
    main(EXAMPLE_ID)
