import json
import os
import re
import tomllib
import unittest
import yaml

from _load import ROOT

US_SKILLS = ["trader-scanner", "trader-news", "trader-entry", "trader-exit", "trader-timemachine",
             "trader-risk", "trader-budget", "trader-broker", "trader-alerts", "trader-analyst",
             "trader-pelosi", "trader-data", "trader-quant", "trader-backtest", "trader-portfolio",
             "trader-journal", "trader-regime"]
SKILLS = US_SKILLS + ["trader-nse-scanner"]
SCRIPTS = {
    "trader-scanner": "scan.py",
    "trader-news": "news.py",
    "trader-entry": "entry.py",
    "trader-exit": "exit.py",
    "trader-timemachine": "timemachine.py",
    "trader-risk": "check.py",
    "trader-budget": "size.py",
    "trader-broker": "ticket.py",
    "trader-alerts": "alerts.py",
    "trader-analyst": "facts.py",
    "trader-pelosi": "ptr.py",
    "trader-nse-scanner": "nse_orb.py",
    "trader-data": "data.py",
    "trader-quant": "quant.py",
    "trader-backtest": "backtest.py",
    "trader-portfolio": "portfolio.py",
    "trader-journal": "journal.py",
    "trader-regime": "regime.py",
}
ORDER_PATH = ["trader-scanner", "trader-entry", "trader-exit", "trader-timemachine", "trader-budget",
              "trader-pelosi", "trader-risk", "trader-broker", "trader-alerts"]
V1_ONLY = ["trader-copycat", "trader-screener", "trader-tax", "trader-rebalance"]


def frontmatter(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    return (m.group(1) if m else ""), text


def every_text_file():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if f.endswith((".md", ".py", ".json", ".toml", ".yaml", ".yml", ".csv", ".txt", ".xml")) or f == "LICENSE":
                yield os.path.join(base, f)


class Repo(unittest.TestCase):
    def test_eleven_codex_skills_exist_with_valid_frontmatter(self):
        skills_dir = os.path.join(ROOT, ".agents", "skills")
        found = sorted(d for d in os.listdir(skills_dir)
                       if os.path.isfile(os.path.join(skills_dir, d, "SKILL.md")))
        self.assertEqual(found, sorted(SKILLS))
        seen_names = set()
        for s in SKILLS:
            skill_md = os.path.join(skills_dir, s, "SKILL.md")
            fm, text = frontmatter(skill_md)
            self.assertTrue(fm, "%s missing YAML frontmatter" % s)
            meta = yaml.safe_load(fm)
            self.assertEqual(meta["name"], s)
            self.assertNotIn(meta["name"], seen_names)
            seen_names.add(meta["name"])
            self.assertNotIn("argument-hint", meta, "%s should not keep Claude argument-hint" % s)
            self.assertGreater(len(meta["description"]), 100)
            self.assertLessEqual(len(meta["description"]), 1024)
            self.assertGreater(len(text.splitlines()), 50, s)

            openai_yaml = os.path.join(skills_dir, s, "agents", "openai.yaml")
            self.assertTrue(os.path.isfile(openai_yaml), "%s missing agents/openai.yaml" % s)
            with open(openai_yaml, encoding="utf-8") as fh:
                oy = yaml.safe_load(fh)
            self.assertIn("interface", oy)
            self.assertIn("display_name", oy["interface"])
            self.assertIn("short_description", oy["interface"])
            self.assertIn("default_prompt", oy["interface"])

            # Verify relative script paths exist from both repo root and SKILL.md directory
            root_script = "%s/%s" % (s, SCRIPTS[s])
            rel_script = "../../../%s/%s" % (s, SCRIPTS[s])
            self.assertIn(root_script, text, s)
            self.assertIn(rel_script, text, s)
            self.assertTrue(os.path.isfile(os.path.join(ROOT, s, SCRIPTS[s])), root_script)
            resolved = os.path.normpath(os.path.join(os.path.dirname(skill_md), rel_script))
            self.assertTrue(os.path.isfile(resolved), resolved)

    def test_root_structure_is_codex_native(self):
        root = sorted(d for d in os.listdir(ROOT) if d not in (".git", "trader", ".DS_Store"))
        expected = sorted([".agents", ".codex", ".github", ".gitignore", "AGENTS.md",
                           "CODEX_ENVIRONMENT_AUDIT.md", "LICENSE", "README.md",
                           "agents", "alpha_mt5", "docs", "documentation", "tests"] + SKILLS)
        self.assertEqual(root, expected)
        self.assertFalse(os.path.exists(os.path.join(ROOT, ".claude-plugin")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "trader-broker", "claude_desktop_config.example.json")))
        for s in SKILLS:
            self.assertFalse(os.path.exists(os.path.join(ROOT, s, "SKILL.md")),
                             "%s should only keep SKILL.md under .agents/skills/" % s)

    def test_order_path_skills_carry_the_safety_rule(self):
        for s in ORDER_PATH:
            _, text = frontmatter(os.path.join(ROOT, ".agents", "skills", s, "SKILL.md"))
            low = " ".join(text.lower().split())
            self.assertIn("not financial advice", low, s)
            self.assertIn("yes", low, s)
            self.assertIn("paper trading by default", low, s)
            self.assertNotIn("${CLAUDE_SKILL_DIR}", text, s)

    def test_codex_config_and_agents_md(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "AGENTS.md")))
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "trader-broker", "codex_mcp_example.toml")))
        with open(os.path.join(ROOT, ".codex", "config.toml"), "rb") as fh:
            cfg = tomllib.load(fh)
        self.assertEqual(cfg.get("approval_policy"), "on-request")
        self.assertEqual(cfg.get("sandbox_mode"), "workspace-write")

    def test_readme_branding_and_attribution(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        self.assertIn("# Somraj Codex Trading Skills", readme)
        self.assertIn("https://github.com/somraj-dev/codex-skill", readme)
        self.assertIn("Jakeschincariol/day-trader-skill", readme)
        self.assertIn("Jake Schincariol", readme)
        for s in SKILLS:
            self.assertIn("$" + s, readme, s)
        with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as fh:
            lic = fh.read()
        self.assertIn("MIT License", lic)
        self.assertIn("Jake Schincariol", lic)

    def test_no_personal_email_or_v1_leftovers(self):
        for path in every_text_file():
            rel = os.path.relpath(path, ROOT)
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            self.assertNotIn("jakeschincariol" + "@" + "gmail.com", text, rel)
            if rel.startswith("tests" + os.sep) or rel == "README.md":
                continue
            for old in V1_ONLY:
                self.assertNotIn(old, text, rel)

    def test_every_tool_runs_on_python_3_8(self):
        for s in US_SKILLS:
            folder = os.path.join(ROOT, s)
            for f in os.listdir(folder):
                if not f.endswith(".py"):
                    continue
                with open(os.path.join(folder, f), encoding="utf-8") as fh:
                    src = fh.read()
                for bad in ("import zoneinfo", "from zoneinfo", ".removeprefix(", ".removesuffix(",
                            "match ", "list[", "dict[", "tuple["):
                    if bad == "match ":
                        self.assertNotRegex(src, r"(?m)^\s+match \w+.*:$", "%s/%s" % (s, f))
                    elif bad.endswith("["):
                        self.assertNotRegex(src, r"(?<![\w.])%s" % re.escape(bad), "%s/%s" % (s, f))
                    else:
                        self.assertNotIn(bad, src, "%s/%s" % (s, f))

    def test_day_trading_limits_ship_in_the_example_config(self):
        with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        for k in ("max_loss_per_trade_usd", "max_daily_loss_usd", "max_trades_per_day",
                  "min_reward_risk", "require_stop", "no_entries_after", "flat_by"):
            self.assertIn(k, cfg, k)
        self.assertIs(cfg["require_stop"], True)
        self.assertIs(cfg.get("allow_short", False), False)
        self.assertIs(cfg.get("allow_margin", False), False)

    def test_paper_trading_is_the_default(self):
        with open(os.path.join(ROOT, "trader-budget", "config.example.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        self.assertIs(cfg["paper"], True)
        self.assertIs(cfg.get("allow_options", False), False)


if __name__ == "__main__":
    unittest.main()
