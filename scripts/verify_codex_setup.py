#!/usr/bin/env python3
"""Verify Somraj Codex Trading Skills environment, skill manifests, and Codex config."""

import os
import sys
import tomllib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = [
    ("trader-scanner", "scan.py"),
    ("trader-news", "news.py"),
    ("trader-alerts", "alerts.py"),
    ("trader-analyst", "facts.py"),
    ("trader-entry", "entry.py"),
    ("trader-exit", "exit.py"),
    ("trader-timemachine", "timemachine.py"),
    ("trader-budget", "size.py"),
    ("trader-risk", "check.py"),
    ("trader-pelosi", "ptr.py"),
    ("trader-broker", "ticket.py"),
]


def main():
    if sys.version_info < (3, 8):
        print("FAIL: Python 3.8+ required, found %s" % sys.version.split()[0], file=sys.stderr)
        return 1
    missing = []
    for skill, script in SKILLS:
        for rel in (
            os.path.join(".agents", "skills", skill, "SKILL.md"),
            os.path.join(".agents", "skills", skill, "agents", "openai.yaml"),
            os.path.join(skill, script),
        ):
            if not os.path.isfile(os.path.join(ROOT, rel)):
                missing.append(rel)
    if missing:
        print("FAIL: missing files: %s" % ", ".join(missing), file=sys.stderr)
        return 1
    for toml_rel in (os.path.join(".codex", "config.toml"), os.path.join("mcp", "codex_mcp_example.toml")):
        with open(os.path.join(ROOT, toml_rel), "rb") as fh:
            tomllib.load(fh)
    print("OK: Python %s, all 11 Codex skills, scripts, and TOML configs verified." % sys.version.split()[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
