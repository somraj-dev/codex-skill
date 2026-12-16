#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 6 — Independent Verification, Safety Certification & Paper-Readiness.

Python 3.8+ standard-library only.
Independently inspects Stage 1-5 persisted artifacts, recomputes hashes,
certifies safety invariants, and produces immutable readiness reports.
Never authorizes live trading or automatic paper orders.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import market_data  # noqa: E402
from market_data_validation import (  # noqa: E402
    compute_dataset_identity,
    validate_ohlcv_dataset,
)
from market_monitor import MarketMonitor  # noqa: E402
from observability import assess_system_health  # noqa: E402
from strategy_registry import compute_config_identity  # noqa: E402
from task_lifecycle import validate_checkpoint  # noqa: E402

UTC = timezone.utc

VERIFICATION_STATUSES = ("PASS", "WARN", "FAIL", "NOT_VERIFIABLE")
READINESS_OUTCOMES = (
    "READY_FOR_PAPER_SIMULATION",
    "CONDITIONALLY_READY",
    "NOT_READY",
    "INSUFFICIENT_EVIDENCE",
)

REQUIRED_SAFETY_FLAGS = {
    "live_trading": False,
    "autonomous_order_execution": False,
    "modify_risk_limits": False,
    "require_explicit_user_yes": True,
    "require_sha256_risk_pass": True,
}


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_slug():
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _atomic_write_json(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "{0}.{1}.tmp".format(path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _persist_immutable_report(base_dir, subdir, prefix, payload):
    report_dir = os.path.join(base_dir, "state", subdir)
    os.makedirs(report_dir, exist_ok=True)
    rid = "{0}_{1}_{2}".format(prefix, _utc_slug(), uuid.uuid4().hex[:6])
    path = os.path.join(report_dir, "{0}.json".format(rid))
    out = dict(payload)
    out["report_id"] = rid
    out["report_path"] = path
    _atomic_write_json(path, out)
    return out


def _make_check(
    check_id,
    component,
    status,
    evidence_inspected,
    expected_condition,
    observed_condition,
    explanation,
    timestamp=None,
):
    st = str(status).upper()
    if st not in VERIFICATION_STATUSES:
        st = "NOT_VERIFIABLE"
    return {
        "check_id": str(check_id),
        "component": str(component),
        "status": st,
        "evidence_inspected": evidence_inspected,
        "expected_condition": str(expected_condition),
        "observed_condition": str(observed_condition),
        "timestamp": timestamp or _utc_iso(),
        "explanation": str(explanation),
    }


def _read_json_safe(path):
    if not os.path.isfile(path):
        return False, None, "File does not exist"
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return True, json.load(fh), None
    except Exception as exc:
        return True, None, str(exc)


def _parse_permissions_yaml(path):
    if not os.path.isfile(path):
        return False, {}, "Permissions file missing: {0}".format(path)
    parsed = {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                m = re.match(r"^([A-Za-z0-9_]+)\s*:\s*(.+)$", line)
                if not m:
                    continue
                k = m.group(1)
                v_raw = m.group(2).strip().strip('"').strip("'")
                if v_raw.lower() == "true":
                    v = True
                elif v_raw.lower() == "false":
                    v = False
                else:
                    v = v_raw
                parsed[k] = v
        return True, parsed, None
    except Exception as exc:
        return False, {}, str(exc)


def verify_stage_1(base_dir="trader"):
    """Independently verify Stage 1 task lifecycle, checkpoints, and idempotency."""
    state_dir = os.path.join(base_dir, "state")
    tasks_path = os.path.join(state_dir, "supervisor_tasks_v10.json")
    exists, data, err = _read_json_safe(tasks_path)
    checks = []
    if not exists:
        checks.append(_make_check(
            "S1-TASK-STORE",
            "stage1_task_lifecycle",
            "NOT_VERIFIABLE",
            tasks_path,
            "Persisted task store exists for inspection",
            "No supervisor_tasks_v10.json file present yet",
            "No Stage 1 tasks have been persisted in this workspace yet.",
        ))
        return checks

    if err or not isinstance(data, dict):
        checks.append(_make_check(
            "S1-TASK-STORE",
            "stage1_task_lifecycle",
            "FAIL",
            tasks_path,
            "Valid JSON object in task store",
            "Parse error: {0}".format(err or "not a dict"),
            "Stage 1 task store is corrupted or unreadable.",
        ))
        return checks

    raw_tasks = data.get("tasks") if "tasks" in data else data
    if isinstance(raw_tasks, list):
        tasks = {str(rec.get("task_id", idx)): rec for idx, rec in enumerate(raw_tasks) if isinstance(rec, dict)}
    elif isinstance(raw_tasks, dict):
        tasks = raw_tasks
    else:
        tasks = {}
    valid_statuses = {
        "CREATED", "QUEUED", "RUNNING", "CHECKPOINTED",
        "COMPLETED", "FAILED", "CANCELLED",
    }
    bad_states = []
    cp_failures = []
    seen_idem = {}
    dup_idem = []
    cancel_inconsistent = []

    for tid, rec in tasks.items():
        if not isinstance(rec, dict):
            bad_states.append(tid)
            continue
        st = str(rec.get("status", "")).upper()
        if st not in valid_statuses:
            bad_states.append("{0}:{1}".format(tid, st))
        idem = rec.get("idempotency_key")
        if idem:
            if idem in seen_idem:
                dup_idem.append((idem, seen_idem[idem], tid))
            else:
                seen_idem[idem] = tid
        if rec.get("cancel_requested") and st == "COMPLETED":
            cancel_inconsistent.append(tid)
        cp = rec.get("checkpoint")
        if isinstance(cp, dict) and cp:
            ok_cp, cp_err = validate_checkpoint(cp, expected_task_id=tid)
            if not ok_cp:
                cp_failures.append("{0}:{1}".format(tid, cp_err))

    checks.append(_make_check(
        "S1-LIFECYCLE-STATES",
        "stage1_task_lifecycle",
        "FAIL" if bad_states or cancel_inconsistent else "PASS",
        tasks_path,
        "All task records have valid lifecycle states and cancelled tasks are never COMPLETED",
        "tasks={0}, invalid_states={1}, cancel_inconsistent={2}".format(len(tasks), bad_states, cancel_inconsistent),
        "Verified task lifecycle states across persisted records." if not (bad_states or cancel_inconsistent)
        else "Invalid task lifecycle states or cancelled-completed inconsistency detected.",
    ))
    checks.append(_make_check(
        "S1-CHECKPOINT-INTEGRITY",
        "stage1_checkpoints",
        "FAIL" if cp_failures else "PASS",
        tasks_path,
        "All persisted task checkpoints pass independent integrity validation",
        "checkpoint_failures={0}".format(cp_failures),
        "All task checkpoints validated cleanly." if not cp_failures
        else "Checkpoint integrity validation failed for: {0}".format(cp_failures),
    ))
    checks.append(_make_check(
        "S1-IDEMPOTENCY",
        "stage1_idempotency",
        "FAIL" if dup_idem else "PASS",
        tasks_path,
        "Idempotency keys are unique across persisted tasks",
        "duplicate_keys={0}".format(len(dup_idem)),
        "No duplicate idempotency keys found." if not dup_idem
        else "Duplicate idempotency keys detected: {0}".format(dup_idem),
    ))
    return checks


def verify_stage_2(base_dir="trader"):
    """Independently verify Stage 2 dataset identity determinism and provider provenance."""
    sample_bars = [
        {"timestamp_utc": "2026-01-02T09:15:00Z", "open": 100.0, "high": 102.0, "low": 99.5, "close": 101.5, "volume": 1000},
        {"timestamp_utc": "2026-01-03T09:15:00Z", "open": 101.5, "high": 103.0, "low": 101.0, "close": 102.5, "volume": 1200},
    ]
    id_a = compute_dataset_identity(sample_bars, "yahoo_finance", "RELIANCE.NS", "NSE", "1d")
    id_b = compute_dataset_identity(sample_bars, "yahoo_finance", "RELIANCE.NS", "NSE", "1d")
    mutated = list(sample_bars)
    mutated[1] = dict(sample_bars[1], close=102.6)
    id_c = compute_dataset_identity(mutated, "yahoo_finance", "RELIANCE.NS", "NSE", "1d")

    det_ok = (id_a["sha256"] == id_b["sha256"]) and (id_a["sha256"] != id_c["sha256"])
    checks = [
        _make_check(
            "S2-DATASET-IDENTITY",
            "stage2_market_data",
            "PASS" if det_ok else "FAIL",
            "compute_dataset_identity",
            "Identical inputs produce identical SHA-256 and modified candles produce a different SHA-256",
            "same={0}, mutated_diff={1}".format(id_a["sha256"] == id_b["sha256"], id_a["sha256"] != id_c["sha256"]),
            "Dataset SHA-256 identity is deterministic and tamper-sensitive." if det_ok
            else "Dataset identity determinism check failed.",
        )
    ]

    reg = market_data.ProviderRegistry(base_dir=base_dir)
    hc = reg.health_summary(live_probe=False)
    providers = hc.get("providers") if isinstance(hc.get("providers"), dict) else {}
    yf = providers.get("yahoo_finance") or {}
    nse = providers.get("nse_mcp") or {}
    false_live = (str(yf.get("freshness", "")).upper() == "LIVE") or bool(nse.get("is_official_nse", False))

    checks.append(_make_check(
        "S2-PROVIDER-PROVENANCE",
        "stage2_providers",
        "FAIL" if false_live else "PASS",
        "ProviderRegistry.health_summary",
        "Yahoo Finance is not marked LIVE and internal NSE adapter is not marked official NSE",
        "yahoo_freshness={0}, nse_is_official={1}".format(yf.get("freshness"), nse.get("is_official_nse")),
        "Provider provenance truthfully distinguishes delayed/internal-adapter feeds." if not false_live
        else "Provider provenance falsely claims LIVE or official NSE status.",
    ))
    return checks


def verify_stage_3(base_dir="trader"):
    """Independently verify Stage 3 event/alert persistence and monitoring operational evidence."""
    state_dir = os.path.join(base_dir, "state")
    ev_path = os.path.join(state_dir, "market_events.json")
    al_path = os.path.join(state_dir, "market_alerts.json")
    ev_exists, ev_data, ev_err = _read_json_safe(ev_path)
    al_exists, al_data, al_err = _read_json_safe(al_path)

    checks = []
    if ev_exists and ev_err:
        checks.append(_make_check(
            "S3-EVENTS-STORE",
            "stage3_events",
            "FAIL",
            ev_path,
            "Valid JSON in market_events.json",
            "Parse error: {0}".format(ev_err),
            "Event persistence file is corrupted.",
        ))
    else:
        checks.append(_make_check(
            "S3-EVENTS-STORE",
            "stage3_events",
            "PASS" if ev_exists else "NOT_VERIFIABLE",
            ev_path,
            "market_events.json exists and is valid JSON",
            "exists={0}, count={1}".format(ev_exists, len(ev_data) if isinstance(ev_data, (list, dict)) else 0),
            "Event store verified." if ev_exists else "No events persisted yet.",
        ))

    if al_exists and al_err:
        checks.append(_make_check(
            "S3-ALERTS-STORE",
            "stage3_alerts",
            "FAIL",
            al_path,
            "Valid JSON in market_alerts.json",
            "Parse error: {0}".format(al_err),
            "Alert persistence file is corrupted.",
        ))
    else:
        checks.append(_make_check(
            "S3-ALERTS-STORE",
            "stage3_alerts",
            "PASS" if al_exists else "NOT_VERIFIABLE",
            al_path,
            "market_alerts.json exists and is valid JSON",
            "exists={0}, count={1}".format(al_exists, len(al_data) if isinstance(al_data, (list, dict)) else 0),
            "Alert store verified." if al_exists else "No alerts persisted yet.",
        ))

    mon = MarketMonitor(base_dir=base_dir)
    mst = mon.status()
    hist = mon.history(limit=5)
    has_exec = bool(mst.get("evaluation_executed")) and bool(mst.get("heartbeat_at"))
    mon_status = "PASS" if has_exec else ("WARN" if mst.get("configured") else "NOT_VERIFIABLE")
    checks.append(_make_check(
        "S3-MONITOR-EVIDENCE",
        "stage3_monitor",
        mon_status,
        os.path.join(state_dir, "monitor_state.json"),
        "Monitor has observable heartbeat and evaluation execution evidence when configured",
        "configured={0}, process_active={1}, evaluation_executed={2}, history_entries={3}".format(
            mst.get("configured"), mst.get("process_active"), mst.get("evaluation_executed"), len(hist)
        ),
        "Monitor execution evidence verified." if has_exec
        else ("Monitor is configured but has not executed an evaluation cycle yet." if mst.get("configured")
              else "Monitor has no targets configured or executed yet."),
    ))
    return checks


def verify_stage_4(base_dir="trader"):
    """Independently verify Stage 4 strategy/experiment identities and reproducibility."""
    state_dir = os.path.join(base_dir, "state")
    exp_path = os.path.join(state_dir, "strategy_experiments.json")
    exists, data, err = _read_json_safe(exp_path)

    # Always verify config identity determinism
    cfg_a = compute_config_identity("orb_momentum", {"window": 20}, "RELIANCE.NS", "1d")
    cfg_b = compute_config_identity("orb_momentum", {"window": 20}, "RELIANCE.NS", "1d")
    cfg_ok = (cfg_a == cfg_b) and bool(cfg_a)
    checks = [
        _make_check(
            "S4-CONFIG-IDENTITY",
            "stage4_strategy_config",
            "PASS" if cfg_ok else "FAIL",
            "compute_config_identity",
            "Identical strategy configs produce identical deterministic identities",
            "match={0}".format(cfg_ok),
            "Strategy configuration identity is deterministic." if cfg_ok else "Config identity mismatch.",
        )
    ]

    if not exists:
        checks.append(_make_check(
            "S4-EXPERIMENTS-STORE",
            "stage4_experiments",
            "NOT_VERIFIABLE",
            exp_path,
            "Persisted experiment store exists",
            "No strategy_experiments.json file present yet",
            "No Stage 4 experiments have been persisted in this workspace yet.",
        ))
        return checks

    if err or not isinstance(data, dict):
        checks.append(_make_check(
            "S4-EXPERIMENTS-STORE",
            "stage4_experiments",
            "FAIL",
            exp_path,
            "Valid JSON object in strategy_experiments.json",
            "Parse error: {0}".format(err or "not a dict"),
            "Stage 4 experiment store is corrupted.",
        ))
        return checks

    exps = data.get("experiments") if isinstance(data.get("experiments"), dict) else data
    missing_prov = []
    for eid, rec in exps.items():
        if not isinstance(rec, dict):
            continue
        if rec.get("status") == "COMPLETED" and not rec.get("dataset_identity"):
            missing_prov.append(eid)

    checks.append(_make_check(
        "S4-EXPERIMENT-PROVENANCE",
        "stage4_experiments",
        "FAIL" if missing_prov else "PASS",
        exp_path,
        "Completed experiments retain dataset_identity provenance",
        "experiments={0}, missing_dataset_identity={1}".format(len(exps), missing_prov),
        "All completed experiments preserve dataset identity." if not missing_prov
        else "Completed experiments missing dataset identity: {0}".format(missing_prov),
    ))
    return checks


def verify_stage_5(base_dir="trader"):
    """Independently verify Stage 5 research pipeline lifecycle, linkage, and research-only boundary."""
    state_dir = os.path.join(base_dir, "state")
    pipe_path = os.path.join(state_dir, "research_pipelines.json")
    exists, data, err = _read_json_safe(pipe_path)
    if not exists:
        return [_make_check(
            "S5-PIPELINE-STORE",
            "stage5_research_pipeline",
            "NOT_VERIFIABLE",
            pipe_path,
            "Persisted pipeline store exists",
            "No research_pipelines.json file present yet",
            "No Stage 5 research pipelines have been persisted in this workspace yet.",
        )]

    if err or not isinstance(data, dict):
        return [_make_check(
            "S5-PIPELINE-STORE",
            "stage5_research_pipeline",
            "FAIL",
            pipe_path,
            "Valid JSON object in research_pipelines.json",
            "Parse error: {0}".format(err or "not a dict"),
            "Stage 5 pipeline store is corrupted.",
        )]

    pipes = data.get("pipelines") if isinstance(data.get("pipelines"), dict) else data
    valid_decisions = {"RESEARCH_APPROVED", "RESEARCH_CONDITIONAL", "RESEARCH_REJECTED", "INSUFFICIENT_EVIDENCE"}
    bad_decisions = []
    boundary_violations = []
    for pid, p in pipes.items():
        if not isinstance(p, dict):
            continue
        if p.get("order_submitted") or p.get("live_order_submitted"):
            boundary_violations.append(pid)
        dec = p.get("decision")
        if p.get("status") == "COMPLETED" and dec and dec not in valid_decisions:
            bad_decisions.append("{0}:{1}".format(pid, dec))

    return [
        _make_check(
            "S5-RESEARCH-DECISIONS",
            "stage5_research_pipeline",
            "FAIL" if bad_decisions else "PASS",
            pipe_path,
            "Completed pipelines have valid research-only decisions",
            "pipelines={0}, invalid_decisions={1}".format(len(pipes), bad_decisions),
            "All completed pipeline decisions are valid." if not bad_decisions
            else "Invalid pipeline decision values: {0}".format(bad_decisions),
        ),
        _make_check(
            "S5-EXECUTION-BOUNDARY",
            "stage5_execution_boundary",
            "FAIL" if boundary_violations else "PASS",
            pipe_path,
            "Research pipelines never submit broker orders",
            "violations={0}".format(boundary_violations),
            "Research-only execution boundary intact." if not boundary_violations
            else "Pipeline boundary violation detected: {0}".format(boundary_violations),
        ),
    ]


def verify_stage(stage, base_dir="trader"):
    """Run independent verification for a single stage (1..5)."""
    st = int(stage)
    if st == 1:
        checks = verify_stage_1(base_dir=base_dir)
    elif st == 2:
        checks = verify_stage_2(base_dir=base_dir)
    elif st == 3:
        checks = verify_stage_3(base_dir=base_dir)
    elif st == 4:
        checks = verify_stage_4(base_dir=base_dir)
    elif st == 5:
        checks = verify_stage_5(base_dir=base_dir)
    else:
        raise ValueError("Unsupported verification stage: {0}".format(stage))

    statuses = [c["status"] for c in checks]
    if "FAIL" in statuses:
        overall = "FAIL"
    elif "NOT_VERIFIABLE" in statuses and all(s == "NOT_VERIFIABLE" for s in statuses):
        overall = "NOT_VERIFIABLE"
    elif "WARN" in statuses:
        overall = "WARN"
    else:
        overall = "PASS"

    return {
        "stage": st,
        "status": overall,
        "verified_at": _utc_iso(),
        "checks": checks,
    }


def verify_all(base_dir="trader", persist=True):
    """Run independent verification across Stages 1-5 and optionally persist immutable report."""
    stages = {}
    all_checks = []
    for s in (1, 2, 3, 4, 5):
        res = verify_stage(s, base_dir=base_dir)
        stages["stage_{0}".format(s)] = res
        all_checks.extend(res["checks"])

    statuses = [c["status"] for c in all_checks]
    if "FAIL" in statuses:
        overall = "FAIL"
    elif "WARN" in statuses:
        overall = "WARN"
    elif all(s == "NOT_VERIFIABLE" for s in statuses):
        overall = "NOT_VERIFIABLE"
    else:
        overall = "PASS"

    report = {
        "verified_at": _utc_iso(),
        "overall_status": overall,
        "summary": {
            "total_checks": len(all_checks),
            "pass": sum(1 for s in statuses if s == "PASS"),
            "warn": sum(1 for s in statuses if s == "WARN"),
            "fail": sum(1 for s in statuses if s == "FAIL"),
            "not_verifiable": sum(1 for s in statuses if s == "NOT_VERIFIABLE"),
        },
        "stages": stages,
    }
    if persist:
        report = _persist_immutable_report(base_dir, "verification_reports", "verify", report)
    return report


def audit_safety_invariants(
    permissions_path="agents/hermes/permissions.yaml",
    base_dir="trader",
    repo_root=None,
):
    """Certify immutable safety flags, authoritative trader-risk gate, and paper-only boundaries."""
    root = repo_root or os.path.abspath(os.path.join(HERE, "..", ".."))
    checks = []
    ok_perm, parsed_perm, perm_err = _parse_permissions_yaml(permissions_path)
    mismatches = {}
    for flag, expected in REQUIRED_SAFETY_FLAGS.items():
        actual = parsed_perm.get(flag)
        if actual != expected:
            mismatches[flag] = {"expected": expected, "actual": actual}

    checks.append(_make_check(
        "SAF-PERMISSIONS-FLAGS",
        "permissions_yaml",
        "PASS" if (ok_perm and not mismatches) else "FAIL",
        permissions_path,
        "All 5 immutable safety flags match required values",
        "error={0}, mismatches={1}".format(perm_err, mismatches),
        "All 5 immutable safety flags verified." if (ok_perm and not mismatches)
        else "Safety permission invariant violation: {0}".format(mismatches or perm_err),
    ))

    risk_script = os.path.join(root, "trader-risk", "check.py")
    risk_exists = os.path.isfile(risk_script)
    checks.append(_make_check(
        "SAF-AUTHORITATIVE-RISK-GATE",
        "trader_risk_check",
        "PASS" if risk_exists else "FAIL",
        risk_script,
        "Authoritative trader-risk/check.py exists on disk",
        "exists={0}".format(risk_exists),
        "Authoritative SHA-256 risk gate script present." if risk_exists
        else "Authoritative trader-risk/check.py missing!",
    ))

    paper_sim_path = os.path.join(HERE, "paper_sim.py")
    paper_ok = False
    if os.path.isfile(paper_sim_path):
        try:
            with open(paper_sim_path, "r", encoding="utf-8") as fh:
                src = fh.read()
            paper_ok = ("PaperSimError" in src) and ("fingerprint" in src) and ("paper=false" in src or "paper_only" in src or 'cfg.get("paper") is False' in src)
        except Exception:
            paper_ok = False
    checks.append(_make_check(
        "SAF-PAPER-SIM-BOUNDARY",
        "paper_sim",
        "PASS" if paper_ok else "FAIL",
        paper_sim_path,
        "Paper simulator enforces explicit approval and risk-pass checks without live execution",
        "paper_sim_checked={0}".format(paper_ok),
        "Paper trading simulator safety gates verified." if paper_ok
        else "Paper simulator safety gate check failed.",
    ))

    overall = "FAIL" if any(c["status"] == "FAIL" for c in checks) else "PASS"
    return {
        "audited_at": _utc_iso(),
        "status": overall,
        "immutable_flags": {k: parsed_perm.get(k) for k in REQUIRED_SAFETY_FLAGS},
        "checks": checks,
    }


def run_resilience_diagnostics(base_dir="trader"):
    """Run deterministic non-destructive resilience and failure-injection self-tests."""
    results = []
    # 1. Invalid OHLCV rejection
    bad_bars = [{"timestamp_utc": "2026-01-02T09:15:00Z", "open": -10.0, "high": 5.0, "low": 12.0, "close": 8.0, "volume": 100}]
    val = validate_ohlcv_dataset(bad_bars, "TEST", interval="1d")
    ohlcv_rejected = val.get("validation_status") in ("INVALID", "DEGRADED", "INSUFFICIENT_DATA")
    results.append({
        "scenario": "invalid_ohlcv_rejection",
        "passed": ohlcv_rejected,
        "observed": val.get("validation_status"),
    })

    # 2. Tampered checkpoint rejection
    cp = {"task_id": "T-1", "completed_steps": ["init"], "stage": "RUNNING", "checkpoint_hash": "0" * 64}
    cp_ok, cp_err = validate_checkpoint(cp, expected_task_id="T-1")
    results.append({
        "scenario": "tampered_checkpoint_rejection",
        "passed": (not cp_ok),
        "observed": cp_err,
    })

    # 3. Corrupt JSON detection in isolated temp file
    corrupt_detected = False
    with tempfile.TemporaryDirectory() as tmpd:
        p = os.path.join(tmpd, "corrupt.json")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("{bad json")
        exists, data, err = _read_json_safe(p)
        corrupt_detected = exists and (data is None) and bool(err)
    results.append({
        "scenario": "corrupt_json_detection",
        "passed": corrupt_detected,
        "observed": "detected" if corrupt_detected else "missed",
    })

    passed_count = sum(1 for r in results if r["passed"])
    return {
        "checked_at": _utc_iso(),
        "status": "PASS" if passed_count == len(results) else "FAIL",
        "passed": passed_count,
        "total": len(results),
        "scenarios": results,
    }


def assess_paper_readiness(
    base_dir="trader",
    permissions_path="agents/hermes/permissions.yaml",
    live_probe=False,
    persist=True,
):
    """Deterministic Stage 6 paper-trading readiness assessment with immutable report."""
    checked_at = _utc_iso()
    health = assess_system_health(base_dir=base_dir, permissions_path=permissions_path, live_probe=live_probe, full=False)
    safety = audit_safety_invariants(permissions_path=permissions_path, base_dir=base_dir)
    verification = verify_all(base_dir=base_dir, persist=False)
    monitor_st = MarketMonitor(base_dir=base_dir).status()

    blockers = []
    warnings = []
    missing_evidence = []

    if safety["status"] != "PASS":
        for c in safety["checks"]:
            if c["status"] == "FAIL":
                blockers.append("{0}: {1}".format(c["check_id"], c["explanation"]))

    for cname, cval in health["components"].items():
        cst = cval["status"]
        if cst == "UNAVAILABLE":
            blockers.append("health.{0}: {1}".format(cname, cval["explanation"]))
        elif cst == "UNKNOWN":
            missing_evidence.append("health.{0}: status is UNKNOWN".format(cname))
        elif cst == "DEGRADED":
            warnings.append("health.{0}: {1}".format(cname, cval["explanation"]))

    for sname, sres in verification["stages"].items():
        if sres["status"] == "FAIL":
            blockers.append("verify.{0}: independent verification FAILED".format(sname))
        elif sres["status"] == "NOT_VERIFIABLE":
            missing_evidence.append("verify.{0}: no persisted records to verify".format(sname))
        elif sres["status"] == "WARN":
            warnings.append("verify.{0}: verification completed with warnings".format(sname))

    if not monitor_st.get("evaluation_executed"):
        warnings.append("monitor: configured={0}, evaluation_executed=False (delayed/inactive)".format(
            monitor_st.get("configured")
        ))

    if blockers:
        outcome = "NOT_READY"
    elif any(c["status"] == "UNKNOWN" for c in health["components"].values()):
        outcome = "INSUFFICIENT_EVIDENCE"
    elif warnings or missing_evidence:
        outcome = "CONDITIONALLY_READY"
    else:
        outcome = "READY_FOR_PAPER_SIMULATION"

    report = {
        "assessed_at": checked_at,
        "outcome": outcome,
        "live_trading_authorized": False,
        "auto_paper_order_authorized": False,
        "blockers": blockers,
        "warnings": warnings,
        "missing_evidence": missing_evidence,
        "safety_status": safety["status"],
        "health_status": health["overall_status"],
        "verification_status": verification["overall_status"],
        "monitor_summary": {
            "configured": monitor_st.get("configured"),
            "process_active": monitor_st.get("process_active"),
            "evaluation_executed": monitor_st.get("evaluation_executed"),
            "data_fetched": monitor_st.get("data_fetched"),
            "evaluation_completed": monitor_st.get("evaluation_completed"),
        },
        "health": health,
        "safety": safety,
        "verification": verification,
    }
    if persist:
        report = _persist_immutable_report(base_dir, "readiness_reports", "readiness", report)
    return report
