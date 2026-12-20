# SQLScout

**Agentic Text-to-SQL with an agent loop, a final check and memory.**

🎥 Project video: https://youtu.be/6SEv0SJiiJU

An agent model turns a natural-language question into SQL by calling tools: it searches for values, runs SQL and looks at the real result. It submits the SQL query it chooses as the answer; the answer passes a **final check**, in which an **evaluation model** judges it, and every answer that is returned has actually been executed. The agent model is a small local model; the evaluation model is a large model on an API, the same model that produced the training data.

The main benchmark is BIRD (SQLite, with evidence).

## Architecture

![SQLScout flow](docs/SQLScout_flow_EN.png)

## How a question is answered

| # | Step | Who | What happens |
|---|---|---|---|
| 1 | Initial context | Harness | Schema, column descriptions, column profiles, up to 3 similar questions solved before (memory), evidence |
| 2 | Agent decides | Agent | One tool call per turn, in the order it chooses: try or explore with SQL, search a value, or submit. At most 10 tool calls |
| 3 | Search for values | Harness | `search_values`: how a value is written and in which column |
| 4 | `execute_sql` | Agent | The agent sends the SQL it wants to try, or a small query to check something it is not sure about |
| 5 | Pre-check | Harness | Is it read-only? Does `EXPLAIN` fail? Has it run before (cache)? |
| 6 | Real execution | Harness | The real result goes back to the agent (at most 20 rows); if it is empty or only 0/NULL, a note suggests checking the value's spelling with `search_values` |
| 7 | `submit` → final check | Harness, evaluation model | Two gates: does it run without error, and does the evaluation model find it correct (a JSON reply with a reason)? If not, the reason goes back to the agent as a note; failing twice → 8 |
| 8 | Stopping and the fallback answer | Harness | The final check failing twice, the same call 3 times or the budget running out stops the agent: the last submitted SQL that runs is returned with the `fallback` label, or `no_answer` if there is none |

Example: *"Which category had the most returns in 2025?"* → 1 → 2 → 4 (SQL) → 5 → 6 (1 row) → 2 → 7 (passed) → ✔

## Design decisions

| Decision | Why |
|---|---|
| The final answer is always really executed | Whether an unexecuted SQL is correct cannot be known |
| Error notes say how to fix the error | A small model fixes a wrong column only when the note lists the real columns of the tables in its query |
| A small local agent, judged by a large API model | The small model is the one to be trained; it does not notice its own mistakes, so a stronger model judges its answer |
| No LLM and no agent framework in the harness | Every decision is plain Python: readable and reproducible |

All decisions and the work they are based on (in Turkish): [docs/AGENTIC_FLOW.md](docs/AGENTIC_FLOW.md).

## Code

```
config.py, run.py
harness/      the flow, no LLM: agent.py (loop), state.py (per-question state), database.py (SQLite), context/ (step 1),
              tools/ (one file per tool)
llm/          talking to the models: client.py, prompts.py
experiments/  measurement: evaluate.py, baseline.py, report.py
training/     data preparation for training: 1_clean_bird.py, 2_rejection_sampling.py (SFT data),
              3_filter_grpo_data.py, 4_pass_rate.py, 5_pass_rate_filter.py (DAPO data); SFT: sft.ipynb (Colab, Unsloth);
              RLVR: rlvr.ipynb (Colab or a Slurm cluster with uhem_*.sh; TRL + vLLM; DAPO or Dr. GRPO)
tests/        no API needed, a small test database
```

| File | Step | What it does |
|---|---|---|
| `harness/agent.py` | 2, 8 | The agent loop: each tool is one branch that goes to one file; reading tool calls, repeats, fallback answer; the answer carries the whole conversation |
| `harness/context/prepare.py`, `memory.py` | 1 | Initial context: schema, column descriptions and profiles, evidence; similar solved questions |
| `harness/tools/search_values.py` | 3 | Searching values |
| `harness/tools/execute_sql.py` | 4–6 | Pre-check, real execution and cache, turning the result into text |
| `harness/tools/submit.py` | 7 | Final check: runs without error; the evaluation model judges every answer and gives a reason |
| `harness/database.py` | 1, 5, 6 | SQLite: read-only execution, `EXPLAIN`, schema, profiles and column descriptions |
| `llm/client.py`, `llm/prompts.py` | | Talking to the models; everything the models see (prompts and tool definitions) |
| `experiments/` | | Evaluation on BIRD dev, the base (a tool-free single SQL), result tables. Each run is one file: every line is a question with its answer, its score and the whole conversation (the experience log, the training data) |
| `config.py` | | All constants, including the two models (`AGENT_MODEL`, `EVALUATION_MODEL`) and their addresses |

Every part of the flow is always on; the ablation flag is `--no-memory` (no similar solved questions in the context). Details (in Turkish): [docs/KOD_YAPISI.md](docs/KOD_YAPISI.md).

## Status

- ✅ All 8 steps of the flow, on BIRD.
- ⏭ **Next:** training the agent with the experience log. First SFT: `training/sft.ipynb` trains the agent model with LoRA on Colab (Unsloth needs an NVIDIA GPU), only on the assistant's tool calls of Nemotron's correct, accepted conversations (`training/2_rejection_sampling.py`: every conversation with more than 2 tool calls, plus enough 2-call ones to make up 64% of the data). Then RLVR (RL with a verifiable reward; DAPO or Dr. GRPO): `training/rlvr.ipynb` trains the SFT model on its own rollouts inside the harness on a single GPU, L4 or A100 (TRL's `GRPOTrainer` with vLLM, LoRA); the reward is 1 when the submitted SQL returns the gold result, the evaluation model is off during rollouts, and the questions are those the SFT model solved in 1–3 of 4 rollouts on the Mac (`training/4_pass_rate.py`, `training/5_pass_rate_filter.py`), in shuffled order. Distillation later.
- ⏸ **Later:** the paper's numbers with local models (Qwen3.5-4B as the agent model). Development runs use a local Qwen3.5-0.8B trained with SFT and then two rounds of Dr. GRPO as the agent model, and Nemotron 3 Ultra on NVIDIA's API (build.nvidia.com, free tier) as the evaluation model.

## Running

On Apple Silicon (MLX), Python 3.12:

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r requirements.txt

# Data (the data/ folder is not in the repository)
#   BIRD dev (https://bird-bench.github.io): dev.zip holds dev_20240627/ with dev.json and dev_databases.zip
curl -LO https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip && unzip -q dev.zip
mkdir -p data/bird/dev && mv dev_20240627/dev.json data/bird/dev/ && unzip -q dev_20240627/dev_databases.zip -d data/bird/dev/
#   BIRD train (to collect training data; the built-in examples below also use its trains database):
#     https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip
#     → data/bird/train/ (train.json, train_databases/; train_databases.zip inside train.zip is unzipped there)
# Gold cleaning, once: removes questions whose gold SQL errors or returns no rows (a split that is not downloaded is skipped)
python -m training.1_clean_bird
# The test set (data/bird/dev/test_220.json), rebuilt from the question ids in a test result file
python -c "import json; ids = {json.loads(l).get('question_id') for l in open('results/test_results/test220_base_r1.jsonl')}; json.dump([q for q in json.load(open('data/bird/dev/dev.json')) if q['question_id'] in ids], open('data/bird/dev/test_220.json', 'w'), indent=2)"

# Local models (the models/ folder is not in the repository)
hf download Qwen/Qwen3.5-0.8B --local-dir models/Qwen3.5-0.8B   # the base model; the agent model is its trained version
# models/<model>/: every trained model has lora/ (the trained LoRA) and merged/ (the model to serve)
hf download Qwen/Qwen3-Embedding-0.6B --local-dir models/Qwen3-Embedding-0.6B

# Local model server for the agent model (in a separate terminal). --model must be config.AGENT_MODEL: the trained
# model (SFT, then two rounds of Dr. GRPO), which is not in the repository. Without it, set
# AGENT_MODEL = "models/Qwen3.5-0.8B" in config.py and serve that folder instead (the untrained base model).
mlx_lm.server --model models/Qwen3.5-0.8B-sft-drgrpo-step140-round2-step64/merged --port 8080 --chat-template-args '{"enable_thinking":false}'

# A single question: prints every step of the agent
python run.py --db data/bird/dev/dev_databases/california_schools/california_schools.sqlite "How many schools are in Alameda county?"

# Evaluation and the base on the same questions (each run writes results/test_results/<name>.jsonl; without --name the name is
# the start time; starting a stopped run again with the same name goes on where it stopped)
python -m experiments.evaluate --name trial --limit 10
# the test set: 20 questions from each of the 11 dev databases, keeping each database's difficulty mix (seed 0)
python -m experiments.evaluate --name test_sft --questions data/bird/dev/test_220.json
python -m experiments.baseline --name trial_base --limit 10
python -m experiments.report results/test_results/trial*.jsonl

# Every file under harness/, llm/ and experiments/ also runs on its own with a built-in example (a question on the
# trains database of BIRD train, so it needs data/bird/train/train_databases/trains/), e.g.
python -m harness.tools.search_values

# Tests (no API needed)
pytest tests/ --deselect tests/test_client.py::test_api_answers
```

The models and their addresses are in `config.py`.

### API key (optional)

The agent model always runs locally; only the evaluation model in the final check is on NVIDIA's API. The commands are the same either way.

- **With the evaluation model:** create a `.env` file in the project root with `NVIDIA_API_KEY=<key>` (a free key from build.nvidia.com). An `NVIDIA_API_KEY` environment variable works too. Every submitted answer is judged; if it is judged wrong, the agent gets the reason and can try again.
- **Without it:** set `EVALUATION = False` in `config.py`, or have no `.env` file and no `NVIDIA_API_KEY` variable. No request goes to the API: the final check only checks that the answer runs without error, and the answer is accepted. The agent gets no note on a wrong answer, so accuracy can be lower. `run.py` prints that the evaluation model was skipped, and result files record it in `evaluation_error`.

## Documents

The documents are in Turkish; this README and the flow figure (`docs/SQLScout_flow_EN.png`) are in English.
- [docs/AGENTIC_FLOW.md](docs/AGENTIC_FLOW.md): the flow step by step, glossary, design decisions and references
- [docs/KOD_YAPISI.md](docs/KOD_YAPISI.md): code rules, file map, tools, constants, record formats, next stages
- [docs/ARASTIRMA.md](docs/ARASTIRMA.md): literature review, datasets, hyperparameters
- [docs/post_training/](docs/post_training/README.md): post-training literature (SFT, RL, distillation recipes)
