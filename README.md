# askdb-agent

Ask a PostgreSQL database a question in plain English. The agent writes the SQL, runs it, reads the result and fixes its own mistakes. This repo also measures how much that helps, compared with asking the same model once.

## Score

<!-- scores -->

Not measured yet. The exam runs once, after the code is frozen.

<!-- /scores -->

## How it works

One open model answers every question three ways, so any gap comes from the method and not the model.

| Setup | What the model gets |
| --- | --- |
| Single prompt | BIRD's own prompt, and one reply |
| Agent: run and fix | The same prompt, plus a tool that runs a query and shows the rows or the error |
| Agent: checked steps | The same prompt, plus tools to look up tables and stored values, and to build the query one tested step at a time |

- **Questions:** [BIRD Mini-Dev 2026](https://huggingface.co/datasets/birdsql/bird_mini_dev), 500 questions over 11 databases. 50 are for practice. The other 450 are the exam, and no model sees them until the code is frozen.
- **Marking:** an answer is right when its rows match the rows of BIRD's own answer. Row order and repeated rows don't count, column order does, and numbers must agree to 4 decimal places.
- **Safety:** the model can't change any data. Its login may only read, every query runs in a read-only transaction that is always undone, and a query stops after 30 seconds.

## Try the demo

Ask the Formula 1 database a question, and the page shows each step the agent takes.

You need Python 3.11 or newer, [Docker Desktop](https://www.docker.com/products/docker-desktop/), a free [Groq key](https://console.groq.com/keys) and about 5 GB of disk space.

1. Install the project and download BIRD's data, which is under 1 GB:

   ```bash
   pip install -e ".[demo]"
   python -m askdb.fetch --data data
   ```

2. Copy `.env.example` to `.env` and paste your Groq key into it.

3. Start the database and wait until it says `BIRD's databases are ready`. Only the first start is slow.

   ```bash
   docker compose up
   ```

4. In a second terminal, open the page:

   ```bash
   streamlit run app/demo.py
   ```

Groq's free plan allows 100 model calls a day, which is enough for about 15 questions.

**Without Docker:** use your own PostgreSQL 14 or newer. Run `bash scripts/load_postgres.sh data/BIRD_dev.sql "host=127.0.0.1 user=postgres password=..."`, then change `port=5433` to your port in `.env`. On Windows, use Git Bash, with PostgreSQL's `bin` folder on the PATH.

## Run the scoring

It runs on Kaggle's free GPU. [Open the notebook in Kaggle](https://www.kaggle.com/kernels/welcome?src=https://github.com/devanshmakwanaa/askdb-agent/blob/main/notebooks/kaggle.ipynb) and follow its first cell.

## Run the tests

They need Python 3.11 or newer, and a PostgreSQL superuser login. They make a small database of their own and delete it at the end.

```bash
pip install -e ".[dev]"
export ASKDB_TEST_ADMIN_DSN="host=127.0.0.1 user=postgres password=postgres dbname=postgres"
pytest
```

In PowerShell, the second line is `$env:ASKDB_TEST_ADMIN_DSN = "host=127.0.0.1 user=postgres password=postgres dbname=postgres"`.

## Why it is built this way

[`docs/build-notes.md`](docs/build-notes.md) lists the choices behind the code, why each was made, and what has not been tested yet.

## Credits

- [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev) by the BIRD team, CC BY-SA 4.0. This repo downloads it and doesn't store it.
- [KORD](https://github.com/wagner-niklas/kord), for the checksums of BIRD's files and how to load them.
- [kaggle-qwen3-coder-vllm](https://github.com/wuqingwei/kaggle-qwen3-coder-vllm) and [kaggle-tpu-lab](https://github.com/ARahim3/kaggle-tpu-lab), for vLLM settings that fit two T4 cards.

The code is under the [MIT license](LICENSE).
