---
name: trader-pelosi
description: >-
  Tracks public US House Periodic Transaction Reports (PTRs) filed under the
  STOCK Act via the House Clerk's index and PDFs. Alerts once per new filing,
  parses transaction rows (member, owner SP/JT/DC, ticker, buy/sell, options
  strike/expiry, trade date, dollar range, disclosure delay), and flags
  overlap with trader/portfolio.json. Covers the manual Senate EFD route. Use
  when asked about congressional stock trades, Pelosi filings, or PTRs.
metadata:
  author: somraj-dev
  version: "2.0.0"
  upstream: "Jakeschincariol/day-trader-skill"
---

# trader-pelosi

Tracks public STOCK Act Periodic Transaction Reports (PTRs) from the US House
Clerk. PTRs are due up to 30-45 days after a trade, so they are **delayed
public disclosures, never inside information or real-time signals**. Always
state the disclosure delay in days.

## Script & Relative Paths

- Script path from repository root: `trader-pelosi/ptr.py`
- Script path relative to this `SKILL.md`: `../../../trader-pelosi/ptr.py`

```powershell
python trader-pelosi/ptr.py index --member pelosi
python trader-pelosi/ptr.py index --since 2026-10-01
python trader-pelosi/ptr.py new --member pelosi --read
python trader-pelosi/ptr.py fetch 20035143
python trader-pelosi/ptr.py parse ptr.txt --filed 2026-08-21 --json
```

Optional dependency: `pdftotext` (Poppler). On Windows, install Poppler via
`winget install oschwartz10612.Poppler` or `choco install poppler` if you want
automated PDF text extraction; otherwise `fetch` saves the PDF path locally for
manual inspection.

## Inputs and Outputs

| Artifact / Feed | Role |
| --- | --- |
| House Clerk ZIP/PDFs | `disclosures-clerk.house.gov/public_disc/financial-pdfs/<YEAR>FD.zip` and `ptr-pdfs/<YEAR>/<DocID>.pdf`. |
| `trader/state/pelosi.json` | Tracks seen DocIDs so each PTR alerts once. |
| `trader/state/ptr-pdfs/` | Stores downloaded PTR PDFs. |
| `trader/portfolio.json` | Optional read to highlight disclosures matching held stocks. |

## Execution Workflow

1. Run `index` to inspect filed PTRs or `new --member <NAME> --read` to fetch unseen filings.
2. Quote directly from the House Clerk PTR with DocID, link, owner (`SP`, `JT`, `DC`, or member), exact disclosed dollar range (never midpoint), options terms if options, and disclosure delay in days (flagging > 45 days as late).
3. Senate disclosures (`https://efdsearch.senate.gov/search/`) require accepting a legal terms checkbox in a browser. Never automate acceptance; instruct the user to search manually and paste the table or screenshot for formatting.
4. If the user asks to evaluate a disclosed stock for a trade, start fresh with `$trader-scanner` / `$trader-entry` (shares only, never copying options automatically).

## Error Handling

- **Exit code `0`**: Filings/rows found or PDF fetched.
- **Exit code `1`**: Nothing new (`new`), no matching rows, or network/parse error.
- **Missing `pdftotext`**: Script saves the PDF and prints its path so the user or agent can inspect it directly.

## Rules & What It Never Does

- Never imply inside information or claim copying Congress beats the market.
- Never present amount ranges as exact dollar values or third-party tracker dates over official PTRs.
- Never place orders, copy options trades, or automate the Senate legal agreement.

## Safety

- Education and tooling, not financial advice. A PASS or hit is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Going live is strictly the user's decision in their own `trader/config.json`.
- Nothing in this repository places an order except `$trader-broker`, and only when `$trader-risk` passed that exact order today, the user gave an explicit `"yes"` for that single order, and Codex CLI approval is confirmed.
- No options, margin, short selling, or leverage unless explicitly configured and confirmed by the user.
- Broker credentials live in environment variables or local secure config, never in chat.
