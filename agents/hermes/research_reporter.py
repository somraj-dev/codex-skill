#!/usr/bin/env python3
"""Structured Research Report Generator for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Generates 13-section markdown & JSON research reports from actual execution
results using explicit epistemic labels. Never invents numbers.
"""

import json
import os
from datetime import datetime, timezone

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_structured_report(
    objective,
    task_doc,
    strategy_eval=None,
    portfolio_risk=None,
    report_dir="trader/reports",
    save_files=True,
):
    """Build and optionally save a 13-section research report from actual results."""
    run_id = (task_doc or {}).get("task_id") or "REP-{0}".format(datetime.now(UTC).strftime("%Y%m%d%H%M%S"))
    agent_results = (task_doc or {}).get("agent_results") or {}
    conflicts = (task_doc or {}).get("conflicts") or []
    sources = (task_doc or {}).get("data_sources") or []
    symbols = (task_doc or {}).get("symbols") or []

    synth = agent_results.get("research_synthesis_agent") or {}
    tech = agent_results.get("technical_research_agent") or {}
    quant = agent_results.get("quantitative_research_agent") or {}
    critic = agent_results.get("strategy_critic_agent") or {}

    report_obj = {
        "report_id": run_id,
        "generated_at": _utc_iso(),
        "1_research_objective": objective,
        "2_executive_summary": {
            "label": synth.get("epistemic_label", "MODEL-GENERATED"),
            "summary": synth.get("summary") or "No synthesis summary available.",
        },
        "3_market_context": {
            "label": (agent_results.get("market_intelligence_agent") or {}).get("epistemic_label", "UNVERIFIED"),
            "market": (task_doc or {}).get("market", "unknown"),
            "symbols": symbols,
            "related_event_ids": (task_doc or {}).get("related_event_ids") or [],
            "findings": (agent_results.get("market_intelligence_agent") or {}).get("findings") or {},
        },
        "4_data_sources_and_freshness": {
            "label": "VERIFIED" if sources else "PROVIDER UNAVAILABLE",
            "sources": sources,
        },
        "5_agent_contributions": {
            aid: {
                "status": r.get("status"),
                "epistemic_label": r.get("epistemic_label"),
                "stance": r.get("stance"),
                "model_used": r.get("model_used"),
                "summary": r.get("summary"),
            }
            for aid, r in sorted(agent_results.items())
        },
        "6_quantitative_findings": {
            "label": quant.get("epistemic_label", "INSUFFICIENT DATA"),
            "technical_regimes": (tech.get("findings") or {}).get("regimes"),
            "backtests": (quant.get("findings") or {}).get("backtests"),
        },
        "7_strategy_hypotheses": {
            "label": "HYPOTHESIS",
            "strategy": (task_doc or {}).get("strategy"),
        },
        "8_backtest_and_validation": {
            "label": "VERIFIED" if strategy_eval else "INSUFFICIENT DATA",
            "evaluation": strategy_eval,
        },
        "9_portfolio_and_risk_analysis": {
            "label": "VERIFIED" if portfolio_risk else "INSUFFICIENT DATA",
            "risk": portfolio_risk or (agent_results.get("risk_intelligence_agent") or {}).get("findings"),
        },
        "10_contradictory_evidence": {
            "label": "VERIFIED",
            "conflicts": conflicts,
            "critic_warnings": (critic.get("findings") or {}).get("warnings", []),
        },
        "11_limitations": [
            "Paper/research only (live_trading: false, autonomous_order_execution: false)",
            "Delayed or offline fixture data used unless credentialed live feed configured",
        ],
        "12_final_assessment": {
            "label": "MODEL-GENERATED",
            "requires_escalation": len(conflicts) > 0,
            "paper_eligible": bool(strategy_eval and strategy_eval.get("status") == "VALIDATED"),
        },
        "13_reproducibility_metadata": {
            "run_id": run_id,
            "timestamp": _utc_iso(),
            "symbols": symbols,
        },
    }

    md_lines = [
        "# MARCUS Research Report: {0}".format(run_id),
        "",
        "**Generated:** {0}  ".format(report_obj["generated_at"]),
        "**Objective:** {0}  ".format(objective),
        "",
        "## 1. Research Objective",
        objective,
        "",
        "## 2. Executive Summary [{0}]".format(report_obj["2_executive_summary"]["label"]),
        report_obj["2_executive_summary"]["summary"],
        "",
        "## 3. Market Context [{0}]".format(report_obj["3_market_context"]["label"]),
        "- Market: {0} | Symbols: {1}".format(report_obj["3_market_context"]["market"], ", ".join(symbols)),
        "",
        "## 4. Data Sources & Freshness [{0}]".format(report_obj["4_data_sources_and_freshness"]["label"]),
        "- Sources: {0}".format(", ".join(sources) if sources else "None"),
        "",
        "## 5. Agent Contributions",
    ]
    for aid, info in report_obj["5_agent_contributions"].items():
        md_lines.append("- **{0}** (`{1}`, `{2}`): {3}".format(aid, info["status"], info["epistemic_label"], info["summary"]))
    md_lines.extend([
        "",
        "## 6. Quantitative Findings [{0}]".format(report_obj["6_quantitative_findings"]["label"]),
        "```json",
        json.dumps(report_obj["6_quantitative_findings"], indent=2),
        "```",
        "",
        "## 7. Strategy Hypotheses [HYPOTHESIS]",
        "- Candidate Strategy: `{0}`".format(report_obj["7_strategy_hypotheses"]["strategy"]),
        "",
        "## 8. Backtest & Validation Results [{0}]".format(report_obj["8_backtest_and_validation"]["label"]),
        "```json",
        json.dumps(strategy_eval, indent=2) if strategy_eval else "No OOS experiment attached.",
        "```",
        "",
        "## 9. Portfolio & Risk Analysis [{0}]".format(report_obj["9_portfolio_and_risk_analysis"]["label"]),
        "```json",
        json.dumps(report_obj["9_portfolio_and_risk_analysis"]["risk"], indent=2),
        "```",
        "",
        "## 10. Contradictory Evidence [VERIFIED]",
        "- Conflicts: {0}".format(len(conflicts)),
        "- Critic Warnings: {0}".format(", ".join(report_obj["10_contradictory_evidence"]["critic_warnings"]) or "None"),
        "",
        "## 11. Limitations",
    ])
    for lim in report_obj["11_limitations"]:
        md_lines.append("- {0}".format(lim))
    md_lines.extend([
        "",
        "## 12. Final Assessment [MODEL-GENERATED]",
        "- Paper Eligible: `{0}` | Escalation Required: `{1}`".format(
            report_obj["12_final_assessment"]["paper_eligible"],
            report_obj["12_final_assessment"]["requires_escalation"],
        ),
        "",
        "## 13. Reproducibility Metadata",
        "- Run ID: `{0}` | Timestamp: `{1}`".format(run_id, report_obj["generated_at"]),
    ])
    markdown = "\n".join(md_lines)

    paths = {}
    if save_files and report_dir:
        os.makedirs(report_dir, exist_ok=True)
        md_path = os.path.join(report_dir, "{0}.md".format(run_id))
        json_path = os.path.join(report_dir, "{0}.json".format(run_id))
        with open(md_path, "w", encoding="utf-8") as fh:
            fh.write(markdown)
        with open(json_path, "w", encoding="utf-8") as fh:
            json.dump(report_obj, fh, indent=2)
        paths = {"markdown_path": md_path, "json_path": json_path}

    return {"report": report_obj, "markdown": markdown, "paths": paths}
