"""Settings from the environment (.env in the repository root).

Nothing secret is ever printed: use `describe()` to show what is configured.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "")
API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "")
DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1-mini")
API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21")
# Normally empty: the deployment comes from the `model:` field of each prompt file.
# Set only if the trainer moves part of the group to a second deployment.
DEPLOYMENT_OVERRIDE = os.getenv("AZURE_OPENAI_DEPLOYMENT_OVERRIDE", "")
# Session 4: which version of prompts/classify.yaml the prototype runs by default.
# Empty means the working copy; otherwise a branch, tag or commit (e.g. main, 3f2c1ab).
# Set it when you start the prototype, not in .env (you show your screen in session 4):
#   docker compose exec -e CLASSIFY_PROMPT_REV=3f2c1ab lab streamlit run app/app.py
CLASSIFY_PROMPT_REV = os.getenv("CLASSIFY_PROMPT_REV", "")

# Approximate list prices in USD per 1M tokens, used only to compare prompt
# versions with each other. Check the current price list before quoting them.
PRICE_IN = float(os.getenv("PRICE_INPUT_PER_1M", "0.40"))
PRICE_OUT = float(os.getenv("PRICE_OUTPUT_PER_1M", "1.60"))

DATA = ROOT / "data"
PROMPTS = ROOT / "prompts"
REPORTS = ROOT / "reports"
CACHE = ROOT / ".cache"


def describe():
    """What is configured, with the key masked."""
    masked = ("..." + API_KEY[-2:]) if len(API_KEY) > 8 else "(not set)"
    return {"endpoint": ENDPOINT or "(not set)", "deployment": DEPLOYMENT,
            "api_version": API_VERSION, "api_key": masked}
