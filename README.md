# Prompt lab: Orbita ticket triage

Course repository for *Prompt engineering, prompt versioning and prototype demo lab*.
Over four sessions you grow one small application: it classifies support tickets of
Orbita (a fictional SaaS), extracts fields into JSON and drafts replies from an FAQ.
The prompts live in git as files, and every version is measured on labelled tickets.

## Start with Docker or Podman

1. Copy `.env.example` to `.env` and fill in the endpoint and key from the trainer's message in the course chat.
2. Get the course image once: `docker load -i promptlab-1.0.tar` (file from the trainer),
   or build it yourself with `docker compose build`.
3. Start: `docker compose up -d`, then open http://localhost:8888
4. Self-test: `docker compose exec lab python tools/selftest.py --no-git`
5. Turn on the secret check for commits, once per clone: `git config core.hooksPath .githooks`

Podman: the same commands with `podman`. Stop with `docker compose down`.

## Without containers

Python 3.11 or newer:

```
python -m venv .venv
.venv\Scripts\activate          # Windows;  source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt
python tools/selftest.py
jupyter lab
```

## What is where

| Path | What |
|---|---|
| `prompts/` | prompt files (YAML) and `CHANGELOG.md` |
| `promptlab/` | client, prompt loader, schemas, the triage pipeline |
| `eval.py` | evaluation and comparison of prompt versions |
| `data/` | labelled tickets (dev 40, test 20, injection attempts), FAQ, labelling rules |
| `data/my_tickets.jsonl` | your own tickets, same format, always added to the dev split |
| `notebooks/` | primer and sessions 1-2 |
| `app/` | the prototype (session 4): web page `app.py`, terminal variant `cli.py`, `replay.py` |
| `logs/` | the prototype's call log, stays on your laptop (not in git) |
| `reports/` | evaluation reports, they belong in git and in pull requests |
| `notes/` | homework notes |
| `tools/` | self-test, secret check |

## Sessions

| Session | Where you work | Homework |
|---|---|---|
| Before the course | `notebooks/00_primer.ipynb` (30 min) | run the self-test |
| 1. How the model behaves | `notebooks/01_prompt_basics.ipynb` | `prompts/classify.yaml` v1, `notes/hw1.md` |
| 2. Prompts in code | `notebooks/02_prompts_in_code.ipynb`, `promptlab/` | extraction step, a pipeline that survives failures |
| 3. Versioning and evaluation | terminal: `eval.py`, git, a pull request | three prompt iterations with reports |
| 4. Prototype demo lab | `app/`: `docker compose exec lab streamlit run app/app.py`, then http://localhost:8501 | - |

## Rules

- Only the synthetic tickets from `data/` go to the model, also in your own experiments:
  no real tickets, logs or client data.
- The key lives in `.env` only. It never goes into git or screenshots, and nobody reposts it.
- The whole group shares one rate limit: `eval.py` makes one call at a time by default.

## Joining from a reference state

Missed a homework? Every session has a reference state in the course repository. With the
course repository added as `upstream` (setup guide), one command gives you its start:

```
git fetch upstream && git switch -c session-3 upstream/session-3-start
```
