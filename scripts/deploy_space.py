"""Publish the web app as a Hugging Face Space (Docker).

    python scripts/deploy_space.py <hf-username> [space-name]

Reads HF_TOKEN (a write token from huggingface.co/settings/tokens) and, optionally, GROQ_API_KEY from the
environment. The Groq key is stored as a Space secret: it is never uploaded as a file and never printed.
Without it the Space replays the recorded AI runs.
"""

import os
import sys
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent.parent
IGNORE = [".git/*", ".github/*", "**/__pycache__/*", "*.pyc", ".env", "*.bat", "results/run_log_*",
          "results/*.partial.json", "README.md", "docs/*", ".venv/*", "tests/*"]

SPACE_README = """---
title: TrustChain AI
emoji: 🔗
colorFrom: green
colorTo: green
sdk: docker
app_port: 7860
pinned: true
short_description: A loan decision engine that shows its evidence and audits itself
---

# TrustChain AI

A self-auditing loan decision engine (SNH'26, problem SNH-AI-05) by Nayana S.

Enter an application with its documents and see the decision, the exact lines of evidence behind it,
the documents that disagree, what would change the answer, and a tamper-evident record of every step.

Code, evaluation and how to reproduce every number: {github}
"""


def main(user, name="trustchain"):
    token = os.environ.get("HF_TOKEN")
    if not token:
        sys.exit("Set HF_TOKEN first (a write token from huggingface.co/settings/tokens).")
    api = HfApi(token=token)
    repo_id = f"{user}/{name}"
    api.create_repo(repo_id, repo_type="space", space_sdk="docker", exist_ok=True)
    groq = os.environ.get("GROQ_API_KEY", "").strip()
    if groq:
        api.add_space_secret(repo_id, "GROQ_API_KEY", groq)
        print("Groq key saved as a Space secret (live AI).")
    else:
        print("No Groq key given: the Space will replay the recorded AI runs.")
    api.upload_folder(folder_path=str(ROOT), repo_id=repo_id, repo_type="space", ignore_patterns=IGNORE,
                      commit_message="Deploy TrustChain AI")
    api.upload_file(path_or_fileobj=SPACE_README.format(github=f"https://github.com/{user}/trustchain").encode(),
                    path_in_repo="README.md", repo_id=repo_id, repo_type="space",
                    commit_message="Space card")
    print(f"\nDone. It builds for 3 to 5 minutes, then opens at:\n  https://huggingface.co/spaces/{repo_id}\n"
          f"  https://{user}-{name}.hf.space")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(*sys.argv[1:3])
