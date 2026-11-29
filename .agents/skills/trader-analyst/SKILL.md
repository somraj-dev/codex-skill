---
name: trader-analyst
description: >-
  Reads SEC EDGAR XBRL company facts (10-Q/10-K) and latest Item 2.02 8-K
  earnings releases to summarize quarterly revenue, gross/operating/net margins,
  net income, diluted EPS, YoY growth, and trailing twelve months (TTM). Also
  summarizes user-provided earnings call transcripts. Use when the user asks to
  analyze earnings, check 10-Q/10-K numbers, compare margins, check if a stock
  reports soon, or review fundamentals before trading.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-analyst

Earnings move stocks sharply and can create overnight gap risk that jumps past
stops. This skill reads primary SEC EDGAR XBRL filings directly rather than
press-release spin, lining up quarters YoY and flagging derived Q4 figures,
one-off non-operating gains, and data lag.

## Script & Relative Paths

- Script path from repository root: `trader-analyst/facts.py`
- Script path relative to this `SKILL.md`: `../../../trader-analyst/facts.py`

```powershell
python trader-analyst/facts.py --help
python trader-analyst/facts.py TSLA
python trader-analyst/facts.py TSLA NVDA AMD --quarters 8 --metrics trader/metrics.json
python trader-analyst/facts.py TSLA --json
```

**Mandatory SEC User-Agent:** SEC EDGAR refuses requests without `"Your Name you@example.com"`.
Provide it via `$env:SEC_USER_AGENT="Your Name you@example.com"`, `"sec_user_agent"`
in `trader/config.json`, or `--user-agent`.

## Inputs and Outputs

| Artifact / Feed | Role |
| --- | --- |
| SEC EDGAR XBRL Company Facts | `data.sec.gov/api/xbrl/companyfacts/CIK##########.json` |
| SEC Submissions & 8-K folder | Latest 10-Q/10-K and Item 2.02 8-K (`EX-99.1` press release). |
| `trader/metrics.json` | Optional summary output via `--metrics` (example: `trader-analyst/metrics.example.json`). |
| `trader/config.json` | Reads `"sec_user_agent"`. |

## Execution Workflow

1. Run `python trader-analyst/facts.py <TICKER>` (use `--cik` if no ticker, `--quarters 8` for two years).
2. Review any `NOTE` printed when a newer 10-Q has been filed than appears in XBRL companyfacts; inspect the linked filing before summarizing.
3. Check the linked `EX-99.1` press release for guidance and segment context, and check `$trader-news` / IR pages for the next earnings date (not stored in SEC XBRL).
4. Report concisely: latest quarter revenue/EPS/YoY growth, margin trends, derived Q4 or one-off flags (`net income > operating income`), and whether upcoming earnings pose gap risk before `$trader-exit`.

## Error Handling

- **Exit code `0`**: Summary produced.
- **Exit code `1`**: Missing SEC User-Agent, unknown ticker/CIK, missing XBRL tags, or SEC HTTP error (prints one plain diagnostic line).
- **Rate limit**: Script spaces SEC requests safely below 10 req/sec.

## Rules & What It Never Does

- Never declare a stock cheap, expensive, a buy, or a sell.
- Never fabricate numbers missing from filings or estimate underivable quarters.
- Never call SEC without a valid User-Agent.
- Note that banks and insurers have no gross margin (shown blank, not zero).

## Safety

- Education and tooling, not financial advice. This skill only reads public SEC filings.
- Paper trading by default (`"paper": true`).
- Nothing places an order except `$trader-broker` after `$trader-risk` passes that exact order and the user gives an explicit `"yes"`.
