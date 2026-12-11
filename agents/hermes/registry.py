#!/usr/bin/env python3
"""Agent Capability Registry & Structured Result Contract for Marcus Phase 2.

Python 3.8+ standard-library only. Exposes discoverable capabilities for all
specialized Marcus agents, verifies required engine availability against the
actual repository, and validates structured inter-agent result contracts.
"""

import os
import sys
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import memory  # noqa: E402

CONTRACT_VERSION = "2.0.0"

ENGINE_PATHS = {
    "trader-data": os.path.join("trader-data", "data.py"),
    "trader-scanner": os.path.join("trader-scanner", "scan.py"),
    "trader-nse-scanner": os.path.join("trader-nse-scanner", "nse_orb.py"),
    "trader-news": os.path.join("trader-news", "news.py"),
    "trader-quant": os.path.join("trader-quant", "quant.py"),
    "trader-regime": os.path.join("trader-regime", "regime.py"),
    "trader-entry": os.path.join("trader-entry", "entry.py"),
    "trader-exit": os.path.join("trader-exit", "exit.py"),
    "trader-backtest": os.path.join("trader-backtest", "backtest.py"),
    "trader-budget": os.path.join("trader-budget", "size.py"),
    "trader-risk": os.path.join("trader-risk", "check.py"),
    "trader-portfolio": os.path.join("trader-portfolio", "portfolio.py"),
    "trader-journal": os.path.join("trader-journal", "journal.py"),
    "trader-alerts": os.path.join("trader-alerts", "alerts.py"),
    "paper_sim": os.path.join("agents", "hermes", "paper_sim.py"),
    "task_bus": os.path.join("agents", "hermes", "bus.py"),
    "intelligence": os.path.join("agents", "hermes", "intelligence.py"),
}

AGENT_DEFINITIONS = {
    "supervisor_agent": {
        "agent_id": "supervisor_agent",
        "name": "Marcus Supervisor Agent",
        "role": "supervisor",
        "description": "Central coordinator that decomposes objectives, resolves dependencies, enforces policy, and synthesizes terminal reports.",
        "supported_capabilities": [
            "objective_decomposition",
            "capability_discovery",
            "dependency_resolution",
            "task_delegation",
            "paper_workflow_coordination",
            "unified_reporting",
        ],
        "input_requirements": ["objective", "mode", "session_id"],
        "output_schema": "marcus_agent_result_v2",
        "required_engines": ["task_bus", "trader-risk", "paper_sim"],
        "permission_level": "coordinator_paper_only",
        "timeout_seconds": 120,
        "retry_policy": {"max_retries": 1, "backoff_seconds": 1},
        "version": "2.0.0",
    },
    "research_agent": {
        "agent_id": "research_agent",
        "name": "Research Agent",
        "role": "research",
        "description": "Researches market opportunities, news, regime, and evidence using existing data and scanner engines.",
        "supported_capabilities": [
            "market_data_inspection",
            "opportunity_screening",
            "news_context_summary",
            "hypothesis_generation",
            "provenance_recording",
        ],
        "input_requirements": ["symbols", "market"],
        "output_schema": "marcus_agent_result_v2",
        "required_engines": ["trader-data", "trader-scanner", "trader-nse-scanner", "trader-news", "trader-regime"],
        "permission_level": "read_market_data",
        "timeout_seconds": 60,
        "retry_policy": {"max_retries": 1, "backoff_seconds": 2},
        "version": "2.0.0",
    },
    "strategy_agent": {
        "agent_id": "strategy_agent",
        "name": "Strategy Agent",
        "role": "strategy",
        "description": "Translates research hypotheses into versioned strategy specifications and executes supported backtests.",
        "supported_capabilities": [
            "strategy_specification",
            "entry_exit_definition",
            "quant_signal_analysis",
            "strategy_versioning",
            "backtest_execution",
        ],
        "input_requirements": ["hypothesis", "symbol", "market"],
        "output_schema": "marcus_agent_result_v2",
        "required_engines": ["trader-quant", "trader-regime", "trader-entry", "trader-exit", "trader-backtest"],
        "permission_level": "run_quant_and_backtest",
        "timeout_seconds": 90,
        "retry_policy": {"max_retries": 1, "backoff_seconds": 2},
        "version": "2.0.0",
    },
    "validation_agent": {
        "agent_id": "validation_agent",
        "name": "Validation Agent",
        "role": "validation",
        "description": "Evaluates actual backtest metrics, sample size, data quality, costs, slippage, and overfitting risks.",
        "supported_capabilities": [
            "backtest_audit",
            "oos_walkforward_review",
            "cost_slippage_audit",
            "drawdown_evaluation",
            "missing_evidence_detection",
        ],
        "input_requirements": ["backtest_result", "data_quality"],
        "output_schema": "marcus_agent_result_v2",
        "required_engines": ["trader-backtest", "trader-data"],
        "permission_level": "read_and_validate",
        "timeout_seconds": 60,
        "retry_policy": {"max_retries": 0, "backoff_seconds": 0},
        "version": "2.0.0",
    },
    "risk_agent": {
        "agent_id": "risk_agent",
        "name": "Risk Agent",
        "role": "risk",
        "description": "Independently evaluates proposed strategies and paper plans without modifying limits or bypassing trader-risk.",
        "supported_capabilities": [
            "independent_risk_review",
            "exposure_concentration_check",
            "drawdown_review",
            "policy_compliance_check",
        ],
        "input_requirements": ["strategy_spec", "validation_result", "portfolio_state"],
        "output_schema": "marcus_agent_result_v2",
        "required_engines": ["trader-risk", "trader-budget", "trader-portfolio"],
        "permission_level": "read_only_fail_closed",
        "timeout_seconds": 45,
        "retry_policy": {"max_retries": 0, "backoff_seconds": 0},
        "version": "2.0.0",
    },
    "execution_monitoring_agent": {
        "agent_id": "execution_monitoring_agent",
        "name": "Execution Monitoring Agent",
        "role": "monitoring",
        "description": "Monitors paper-trading fills, open paper positions, stale data, and execution discrepancies.",
        "supported_capabilities": [
            "paper_order_monitoring",
            "position_tracking",
            "stale_data_detection",
            "execution_discrepancy_audit",
        ],
        "input_requirements": ["paper_ledger", "paper_portfolio"],
        "output_schema": "marcus_agent_result_v2",
        "required_engines": ["paper_sim", "trader-portfolio", "trader-alerts"],
        "permission_level": "paper_monitoring_only",
        "timeout_seconds": 45,
        "retry_policy": {"max_retries": 1, "backoff_seconds": 1},
        "version": "2.0.0",
    },
    "performance_audit_agent": {
        "agent_id": "performance_audit_agent",
        "name": "Performance and Audit Agent",
        "role": "performance_audit",
        "description": "Analyzes completed paper trades, computes performance metrics, and preserves experiment lineage.",
        "supported_capabilities": [
            "paper_pnl_analysis",
            "strategy_comparison",
            "agent_activity_reporting",
            "lineage_verification",
            "terminal_summary_generation",
        ],
        "input_requirements": ["journal", "paper_ledger", "lineage"],
        "output_schema": "marcus_agent_result_v2",
        "required_engines": ["intelligence", "trader-journal", "trader-portfolio"],
        "permission_level": "read_only_audit",
        "timeout_seconds": 45,
        "retry_policy": {"max_retries": 0, "backoff_seconds": 0},
        "version": "2.0.0",
    },
}

REQUIRED_RESULT_FIELDS = (
    "task_id",
    "session_id",
    "agent_id",
    "status",
    "summary",
    "findings",
    "evidence",
    "source_references",
    "metrics",
    "warnings",
    "limitations",
    "confidence",
    "created_at",
    "artifact_references",
)


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_engine_availability(engine_name, repo_root=ROOT):
    rel = ENGINE_PATHS.get(engine_name)
    if not rel:
        return False
    return os.path.isfile(os.path.join(repo_root, rel))


def _policy_is_safe(permissions_path):
    if not permissions_path or not os.path.isfile(permissions_path):
        return False
    try:
        with open(permissions_path, "r", encoding="utf-8") as fh:
            raw = fh.read()
        for req in (
            "live_trading:",
            "autonomous_order_execution:",
            "modify_risk_limits:",
            "require_explicit_user_yes:",
            "require_sha256_risk_pass:",
        ):
            if req not in raw:
                return False
        perms = bus.load_permissions(permissions_path)
        return bool(
            not perms.get("live_trading")
            and not perms.get("autonomous_order_execution")
            and not perms.get("modify_risk_limits")
            and perms.get("require_explicit_user_yes")
            and perms.get("require_sha256_risk_pass")
        )
    except Exception:
        return False


def get_agent_descriptor(agent_id, repo_root=ROOT, permissions_path="agents/hermes/permissions.yaml"):
    """Return full capability descriptor with real-time verified availability."""
    defn = AGENT_DEFINITIONS.get(agent_id)
    if not defn:
        raise KeyError("Unknown agent_id: {0}".format(agent_id))
    engines_status = {eng: check_engine_availability(eng, repo_root=repo_root) for eng in defn["required_engines"]}
    missing = [eng for eng, ok in engines_status.items() if not ok]
    policy_ok = _policy_is_safe(permissions_path)

    if not policy_ok:
        avail = "LOCKED"
    elif missing:
        avail = "UNAVAILABLE"
    else:
        avail = "AVAILABLE"

    desc = dict(defn)
    desc["availability"] = avail
    desc["engines_status"] = engines_status
    desc["missing_engines"] = missing
    desc["policy_safe"] = policy_ok
    return desc


def list_agents(repo_root=ROOT, permissions_path="agents/hermes/permissions.yaml"):
    """Return descriptors for all registered agents in deterministic order."""
    order = (
        "supervisor_agent",
        "research_agent",
        "strategy_agent",
        "validation_agent",
        "risk_agent",
        "execution_monitoring_agent",
        "performance_audit_agent",
    )
    return [get_agent_descriptor(aid, repo_root=repo_root, permissions_path=permissions_path) for aid in order]


def discover_capabilities(capability=None, repo_root=ROOT, permissions_path="agents/hermes/permissions.yaml"):
    """Find registered agents supporting a given capability (or all)."""
    agents = list_agents(repo_root=repo_root, permissions_path=permissions_path)
    if not capability:
        return agents
    return [a for a in agents if capability in a.get("supported_capabilities", [])]


def build_agent_result(
    task_id,
    session_id,
    agent_id,
    status,
    summary,
    findings=None,
    evidence=None,
    source_references=None,
    metrics=None,
    warnings=None,
    limitations=None,
    confidence="medium",
    artifact_references=None,
):
    """Construct a schema-v2 structured agent result with secret sanitization."""
    res = {
        "schema_version": CONTRACT_VERSION,
        "task_id": str(task_id or ""),
        "session_id": str(session_id or ""),
        "agent_id": str(agent_id),
        "status": str(status),
        "summary": str(summary),
        "findings": list(findings or []),
        "evidence": dict(evidence or {}),
        "source_references": list(source_references or []),
        "metrics": dict(metrics or {}),
        "warnings": list(warnings or []),
        "limitations": list(limitations or []),
        "confidence": str(confidence or "low"),
        "created_at": _utc_iso(),
        "artifact_references": list(artifact_references or []),
    }
    return memory.sanitize_no_secrets(res)


def validate_agent_result(result):
    """Validate an agent result against the Phase 2 contract. Returns (ok, errors)."""
    if not isinstance(result, dict):
        return False, ["Result must be a dict"]
    errors = []
    for field in REQUIRED_RESULT_FIELDS:
        if field not in result:
            errors.append("Missing required field: {0}".format(field))
    if result.get("agent_id") not in AGENT_DEFINITIONS:
        errors.append("Unknown agent_id: {0}".format(result.get("agent_id")))
    if not isinstance(result.get("findings"), list):
        errors.append("findings must be a list")
    if not isinstance(result.get("evidence"), dict):
        errors.append("evidence must be a dict")
    if not isinstance(result.get("metrics"), dict):
        errors.append("metrics must be a dict")
    if not isinstance(result.get("source_references"), list):
        errors.append("source_references must be a list")
    if not isinstance(result.get("warnings"), list):
        errors.append("warnings must be a list")
    if not isinstance(result.get("limitations"), list):
        errors.append("limitations must be a list")
    if not isinstance(result.get("artifact_references"), list):
        errors.append("artifact_references must be a list")
    return (len(errors) == 0), errors
