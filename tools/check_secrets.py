#!/usr/bin/env python3
"""Block a commit that contains a secret. Runs as a git pre-commit hook.

    git config core.hooksPath .githooks   # once, after cloning
    python tools/check_secrets.py      # by hand: checks the staged files

What it blocks:
  - a staged .env file (only .env.example belongs in git)
  - the value of AZURE_OPENAI_API_KEY from your .env, anywhere in the staged text
  - anything that looks like an Azure OpenAI key (32 hex characters, or 84 base62
    characters) next to a key-like name (key, api-key, secret, token, password, Bearer)
Bypass only for a false positive, and tell the trainer: git commit --no-verify
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY_LIKE = re.compile(
    r"(?i)(api[_-]?key|key|secret|token|password|bearer)['\"]?\s*[:=]?\s*['\"]?(?:bearer\s+)?"
    r"([A-Za-z0-9]{32}|[A-Za-z0-9]{84})\b")


def staged():
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    return [f for f in out.splitlines() if f]


def env_key():
    path = ROOT / ".env"
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().startswith("AZURE_OPENAI_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def main():
    key = env_key()
    problems = []
    for f in staged():
        if Path(f).name == ".env" or (Path(f).name.startswith(".env.") and not f.endswith(".example")):
            problems.append(f"{f}: environment file with secrets - remove it: git rm --cached {f}")
            continue
        blob = subprocess.run(["git", "show", f":{f}"], cwd=ROOT, capture_output=True).stdout
        try:
            text = blob.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if len(key) >= 16 and key in text:
            problems.append(f"{f}: contains your AZURE_OPENAI_API_KEY")
        for n, line in enumerate(text.splitlines(), 1):
            if KEY_LIKE.search(line):
                problems.append(f"{f}:{n}: looks like a secret")
    if problems:
        print("COMMIT BLOCKED - secrets in staged files:")
        print("\n".join("  " + p for p in problems))
        sys.exit(3)


if __name__ == "__main__":
    main()
