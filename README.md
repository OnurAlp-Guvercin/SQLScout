# SQLScout

**Agentic Text-to-SQL with an agent loop, a final check and memory.**

An agent model turns a natural-language question into SQL by calling tools: it searches for values, runs SQL and looks at the real result. It submits the SQL query it chooses as the answer; the answer passes a **final check**, in which an **evaluation model** judges it, and every answer that is returned has actually been executed. The agent model is a small local model; the evaluation model is a large model on an API, the same model that produced the training data.

The project is being developed as an ICML paper and a course project. The main benchmark is BIRD (SQLite, with evidence).

## Architecture

![SQLScout flow](docs/SQLScout_flow_EN.png)

Each column is a component: 🟦 agent model, 🟩 harness (plain Python, no LLM), 🟥 real database, 🩵 evaluation model, 🟪 harness decision (final check). The numbers are the steps below.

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
config.py, run.py, debug.py
harness/      the flow, no LLM: agent.py (loop), state.py (per-question state), database.py (SQLite), context/ (step 1),
              tools/ (one file per tool)
llm/          talking to the models: client.py, prompts.py
experiments/  measurement: evaluate.py, baseline.py, report.py
training/     data preparation for training: 1_clean_bird.py, 2_rejection_sampling.py (SFT data),
              3_filter_dapo_data.py, 4_pass_rate.py, 5_pass_rate_filter.py (DAPO data); SFT: sft.ipynb (Colab, Unsloth);
              RLVR: rlvr.ipynb (Colab or a Slurm cluster with uhem_*.sh; TRL + vLLM; DAPO or Dr. GRPO)
tests/        no API needed, a small test database
```

| File | Step | What it does |
|---|---|---|
| `harness/agent.py` | 2, 8 | The agent loop: each tool is one branch that goes to one file; reading tool calls, repeats, fallback answer, experience log |
| `harness/context/prepare.py`, `memory.py` | 1 | Initial context: schema, column descriptions and profiles, evidence; similar solved questions |
| `harness/tools/search_values.py` | 3 | Searching values |
| `harness/tools/execute_sql.py` | 4–6 | Pre-check, real execution and cache, turning the result into text |
| `harness/tools/submit.py` | 7 | Final check: runs without error; the evaluation model judges every answer and gives a reason |
| `harness/database.py` | 1, 5, 6 | SQLite: read-only execution, `EXPLAIN`, schema, profiles and column descriptions |
| `llm/client.py`, `llm/prompts.py` | | Talking to the models; everything the models see (prompts and tool definitions) |
| `experiments/` | | Evaluation on BIRD dev, the base (a tool-free single SQL), result tables. Every question, wherever it runs, is written to the experience log (`experience/log.jsonl`) for training the agent later |
| `config.py` | | All constants, including the two models (`AGENT_MODEL`, `EVALUATION_MODEL`) and their addresses |

Every part of the flow is always on; the ablation flag is `--no-memory` (no similar solved questions in the context). Details (in Turkish): [docs/KOD_YAPISI.md](docs/KOD_YAPISI.md).

## Status

- ✅ All 8 steps of the flow, on BIRD.
- ⏭ **Next:** training the agent with the experience log. First SFT: `training/sft.ipynb` trains the agent model with LoRA on Colab (Unsloth needs an NVIDIA GPU), only on the assistant's tool calls of Nemotron's correct, accepted conversations (`training/2_rejection_sampling.py`: every conversation with more than 2 tool calls, plus enough 2-call ones to make up 64% of the data). Then RLVR (RL with a verifiable reward; DAPO or Dr. GRPO): `training/rlvr.ipynb` trains the SFT model on its own rollouts inside the harness on a single GPU, L4 or A100 (TRL's `GRPOTrainer` with vLLM, LoRA); the reward is 1 when the submitted SQL returns the gold result, the evaluation model is off during rollouts, and the questions are those the SFT model solved in 1–3 of 4 rollouts on the Mac (`training/4_pass_rate.py`, `training/5_pass_rate_filter.py`), in shuffled order. Distillation later.
- ⏸ **Later:** the paper's numbers with local models (Qwen3.5-4B as the agent model). Development runs use a local Qwen3.5-0.8B trained with SFT as the agent model (the DAPO model once DAPO is done) and Nemotron 3 Ultra on NVIDIA's API (build.nvidia.com, free tier) as the evaluation model.

## Running

On Apple Silicon (MLX), Python 3.12:

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r requirements.txt

# Data (the data/ folder is not in the repository)
#   BIRD dev: https://bird-bench.github.io → data/bird/dev/ (dev.json, dev_databases/)
#   BIRD train (to collect training data): https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip
#     → data/bird/train/ (train.json, train_databases/; train_databases.zip inside train.zip is unzipped there)
# Gold cleaning, once: removes questions whose gold SQL errors or returns no rows
python -m training.1_clean_bird

# Local models (the models/ folder is not in the repository)
hf download Qwen/Qwen3.5-0.8B --local-dir models/Qwen3.5-0.8B   # the base model; the agent model is its SFT version
# models/Qwen3.5-0.8B-sft: the merged/ folder that training/sft.ipynb writes
hf download Qwen/Qwen3-Embedding-0.6B --local-dir models/Qwen3-Embedding-0.6B

# Local model server for the agent model (in a separate terminal); the API models use NVIDIA_API_KEY from .env
mlx_lm.server --model models/Qwen3.5-0.8B-sft --port 8080 --chat-template-args '{"enable_thinking":false}'

# A single question: prints every step of the agent
python run.py --db data/bird/dev/dev_databases/california_schools/california_schools.sqlite "How many schools are in Alameda county?"

# Evaluation and the base on the same questions (each run writes results/<name>.jsonl; without --name the name is
# the start time; starting a stopped run again with the same name goes on where it stopped)
python -m experiments.evaluate --name trial --limit 10
python -m experiments.baseline --name trial_base --limit 10
python -m experiments.report results/trial*.jsonl

# Every file under harness/, llm/ and experiments/ also runs on its own with a built-in example, e.g.
python harness/tools/search_values.py

# Tests (no API needed)
pytest tests/ --deselect tests/test_client.py::test_api_answers
```

The models and their addresses are in `config.py`.

## Documents

The documents are in Turkish; this README and the flow figure (`docs/SQLScout_flow_EN.png`) are in English.
- [docs/AGENTIC_FLOW.md](docs/AGENTIC_FLOW.md): the flow step by step, glossary, design decisions and references
- [docs/KOD_YAPISI.md](docs/KOD_YAPISI.md): code rules, file map, tools, constants, record formats, next stages
- [docs/ARASTIRMA.md](docs/ARASTIRMA.md): literature review, datasets, hyperparameters
- [docs/post_training/](docs/post_training/README.md): post-training literature (SFT, RL, distillation recipes)
