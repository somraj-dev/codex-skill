#!/usr/bin/env python3
"""Truthful Codex & Hermes external CLI integration layer for Marcus Phase 2.

Python 3.8+ standard-library only. Verifies binary presence, configuration,
and actual subprocess invocation with timeouts, structured error capture, and
bounded retries. Never reports CONNECTED merely because a config file exists.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402

INTEGRATION_STATES = (
    "AVAILABLE",
    "CONFIGURED",
    "CONNECTED",
    "BUSY",
    "UNAVAILABLE",
    "UNAUTHENTICATED",
    "FAILED",
    "NOT_CONFIGURED",
)


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_codex_binary():
    """Locate the Codex CLI executable if installed."""
    return shutil.which("codex")


def find_hermes_binary():
    """Locate the native Hermes CLI executable."""
    found = shutil.which("hermes")
    if found:
        return found
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        os.path.join(local_app, "hermes", "hermes-agent", ".venv", "Scripts", "hermes.exe"),
        os.path.join(local_app, "hermes", "bin", "hermes.exe"),
        os.path.join(os.path.expanduser("~"), ".local", "bin", "hermes.exe"),
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def _check_codex_config(repo_root=ROOT):
    cfg_path = os.path.join(repo_root, ".codex", "config.toml")
    if not os.path.isfile(cfg_path):
        return False, None, "Missing .codex/config.toml"
    try:
        with open(cfg_path, "r", encoding="utf-8") as fh:
            text = fh.read().strip()
        if not text:
            return False, cfg_path, "Empty .codex/config.toml"
        return True, cfg_path, None
    except Exception as exc:
        return False, cfg_path, "Malformed .codex/config.toml: {0}".format(exc)


def _check_hermes_config(repo_root=ROOT):
    perms_path = os.path.join(repo_root, "agents", "hermes", "permissions.yaml")
    if not os.path.isfile(perms_path):
        return False, None, "Missing agents/hermes/permissions.yaml"
    try:
        perms = bus.load_permissions(perms_path)
        if perms.get("live_trading") or perms.get("autonomous_order_execution"):
            return False, perms_path, "Unsafe permissions.yaml"
        return True, perms_path, None
    except Exception as exc:
        return False, perms_path, "Malformed permissions.yaml: {0}".format(exc)


def _probe_cli(binary, args, timeout=10, runner_fn=None):
    run = runner_fn or subprocess.run
    kwargs = {"capture_output": True, "text": True, "timeout": timeout}
    if runner_fn is None or runner_fn is subprocess.run:
        env = dict(os.environ)
        env.setdefault("PYTHONIOENCODING", "utf-8:replace")
        kwargs["encoding"] = "utf-8"
        kwargs["errors"] = "replace"
        kwargs["env"] = env
    try:
        proc = run([binary] + list(args), **kwargs)
        out = (proc.stdout or proc.stderr or "").strip()
        return proc.returncode == 0, proc.returncode, out, None
    except subprocess.TimeoutExpired:
        return False, None, "", "Timed out after {0}s".format(timeout)
    except Exception as exc:
        return False, None, "", str(exc)


def probe_codex_status(repo_root=ROOT, timeout=10, runner_fn=None, active_tasks=0):
    """Determine truthful Codex integration state without fabricating connectivity."""
    cfg_ok, cfg_path, cfg_err = _check_codex_config(repo_root=repo_root)
    exe = find_codex_binary()

    if not exe and not cfg_ok:
        state = "NOT_CONFIGURED" if cfg_err and "Missing" in cfg_err else "UNAVAILABLE"
        return {
            "integration": "codex",
            "state": state,
            "installed": False,
            "configured": False,
            "connected": False,
            "executable": None,
            "config_path": cfg_path,
            "version": None,
            "error": cfg_err or "Codex CLI not installed",
            "checked_at": _utc_iso(),
        }

    if not exe and cfg_ok:
        return {
            "integration": "codex",
            "state": "CONFIGURED",
            "installed": False,
            "configured": True,
            "connected": False,
            "executable": None,
            "config_path": cfg_path,
            "version": None,
            "error": "Codex CLI binary not found in PATH",
            "checked_at": _utc_iso(),
        }

    ok, rc, out, err = _probe_cli(exe, ["--version"], timeout=timeout, runner_fn=runner_fn)
    if not ok:
        return {
            "integration": "codex",
            "state": "FAILED",
            "installed": True,
            "configured": cfg_ok,
            "connected": False,
            "executable": exe,
            "config_path": cfg_path,
            "version": None,
            "error": err or "Codex --version exited with {0}: {1}".format(rc, out),
            "checked_at": _utc_iso(),
        }

    if active_tasks > 0:
        state = "BUSY"
    elif cfg_ok:
        state = "CONNECTED"
    else:
        state = "AVAILABLE"

    return {
        "integration": "codex",
        "state": state,
        "installed": True,
        "configured": cfg_ok,
        "connected": bool(ok and cfg_ok),
        "executable": exe,
        "config_path": cfg_path,
        "version": out[:120],
        "error": cfg_err if not cfg_ok else None,
        "checked_at": _utc_iso(),
    }


def _check_hermes_auth():
    """Check if Hermes has an API key or OAuth credential configured without triggering browser challenges."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    hermes_home = os.path.join(local_app, "hermes") if local_app else os.path.expanduser("~/.hermes")
    env_path = os.path.join(hermes_home, ".env")
    auth_path = os.path.join(hermes_home, "auth.json")
    api_env_keys = (
        "OPENROUTER_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
        "NOUS_API_KEY", "GEMINI_API_KEY", "XAI_API_KEY",
    )
    for k in api_env_keys:
        if os.environ.get(k, "").strip():
            return True, "env:{0}".format(k)
    if os.path.isfile(env_path):
        try:
            with open(env_path, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    if k.strip() in api_env_keys and v.strip().strip('"').strip("'"):
                        return True, "hermes_env:{0}".format(k.strip())
        except Exception:
            pass
    if os.path.isfile(auth_path):
        try:
            with open(auth_path, "r", encoding="utf-8", errors="replace") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict):
                for p_name, p_val in doc.items():
                    if p_name == "providers" and isinstance(p_val, dict):
                        for sub_k, sub_v in p_val.items():
                            if isinstance(sub_v, dict) and (sub_v.get("access_token") or sub_v.get("api_key")):
                                if sub_k == "nous" and (sub_v.get("anon_token") or sub_v.get("account_tier") in ("anonymous", "free", None)):
                                    continue
                                return True, "auth_json:{0}".format(sub_k)
                    elif isinstance(p_val, dict) and (p_val.get("access_token") or p_val.get("api_key")):
                        if p_name == "nous" and (p_val.get("anon_token") or p_val.get("account_tier") in ("anonymous", "free", None)):
                            continue
                        return True, "auth_json:{0}".format(p_name)
        except Exception:
            pass
    return False, None


def probe_hermes_status(repo_root=ROOT, timeout=25, runner_fn=None, active_tasks=0):
    """Determine truthful Hermes integration state without fabricating connectivity."""
    cfg_ok, cfg_path, cfg_err = _check_hermes_config(repo_root=repo_root)
    exe = find_hermes_binary()

    if not exe and not cfg_ok:
        return {
            "integration": "hermes",
            "state": "NOT_CONFIGURED",
            "installed": False,
            "configured": False,
            "connected": False,
            "auth_configured": False,
            "executable": None,
            "config_path": cfg_path,
            "version": None,
            "doctor_ok": False,
            "error": cfg_err or "Hermes CLI not installed",
            "checked_at": _utc_iso(),
        }

    if not exe and cfg_ok:
        return {
            "integration": "hermes",
            "state": "CONFIGURED",
            "installed": False,
            "configured": True,
            "connected": False,
            "auth_configured": False,
            "executable": None,
            "config_path": cfg_path,
            "version": None,
            "doctor_ok": False,
            "error": "Hermes CLI binary not found",
            "checked_at": _utc_iso(),
        }

    ok_ver, rc_ver, ver_out, ver_err = _probe_cli(exe, ["--version"], timeout=timeout, runner_fn=runner_fn)
    if not ok_ver:
        return {
            "integration": "hermes",
            "state": "FAILED",
            "installed": True,
            "configured": cfg_ok,
            "connected": False,
            "auth_configured": False,
            "executable": exe,
            "config_path": cfg_path,
            "version": None,
            "doctor_ok": False,
            "error": ver_err or "Hermes --version failed (exit={0})".format(rc_ver),
            "checked_at": _utc_iso(),
        }

    auth_ok, auth_src = _check_hermes_auth()
    # Only run `hermes doctor` if auth is configured or a custom runner_fn (e.g. unit test) is supplied,
    # because `hermes doctor` on unauthenticated Nous free tier can open a browser challenge.
    if runner_fn is not None or auth_ok:
        ok_doc, rc_doc, doc_out, doc_err = _probe_cli(exe, ["doctor"], timeout=timeout, runner_fn=runner_fn)
    else:
        ok_doc, rc_doc, doc_out, doc_err = False, 1, "", "Hermes LLM auth not configured (run `hermes setup` or set OPENROUTER_API_KEY / OPENAI_API_KEY)"

    if not ok_doc:
        if not auth_ok and cfg_ok:
            st_label = "UNAUTHENTICATED"
        else:
            st_label = "AVAILABLE" if cfg_ok else "UNAVAILABLE"
        return {
            "integration": "hermes",
            "state": st_label,
            "installed": True,
            "configured": cfg_ok,
            "connected": False,
            "auth_configured": auth_ok,
            "auth_source": auth_src,
            "executable": exe,
            "config_path": cfg_path,
            "version": ver_out[:120],
            "doctor_ok": False,
            "error": doc_err or "Hermes doctor exited with {0}: {1}".format(rc_doc, doc_out[:200]),
            "checked_at": _utc_iso(),
        }

    if not auth_ok:
        return {
            "integration": "hermes",
            "state": "UNAUTHENTICATED" if cfg_ok else "UNAVAILABLE",
            "installed": True,
            "configured": cfg_ok,
            "connected": False,
            "auth_configured": False,
            "auth_source": auth_src,
            "executable": exe,
            "config_path": cfg_path,
            "version": ver_out[:120],
            "doctor_ok": bool(ok_doc),
            "error": "Hermes LLM auth not configured (run `hermes setup` or set OPENROUTER_API_KEY / OPENAI_API_KEY)",
            "checked_at": _utc_iso(),
        }

    state = "BUSY" if active_tasks > 0 else ("CONNECTED" if cfg_ok else "AVAILABLE")
    return {
        "integration": "hermes",
        "state": state,
        "installed": True,
        "configured": cfg_ok,
        "connected": bool(cfg_ok and ok_doc and auth_ok),
        "auth_configured": auth_ok,
        "auth_source": auth_src,
        "executable": exe,
        "config_path": cfg_path,
        "version": ver_out[:120],
        "doctor_ok": True,
        "error": cfg_err if not cfg_ok else None,
        "checked_at": _utc_iso(),
    }


def submit_external_task(
    integration,
    cmd_args,
    task_id=None,
    timeout=30,
    max_retries=1,
    repo_root=ROOT,
    runner_fn=None,
    audit_path="trader/state/audit.jsonl",
):
    """Submit a bounded, timeout-guarded task to an external CLI with fallback."""
    name = str(integration or "").lower()
    if name == "codex":
        probe = probe_codex_status(repo_root=repo_root, timeout=min(10, timeout), runner_fn=runner_fn)
    elif name == "hermes":
        probe = probe_hermes_status(repo_root=repo_root, timeout=min(10, timeout), runner_fn=runner_fn)
    else:
        return {
            "ok": False,
            "integration": name,
            "state": "UNAVAILABLE",
            "task_id": task_id,
            "attempts": 0,
            "error": "Unsupported external integration: {0}".format(name),
            "output": None,
        }

    if not probe.get("connected") and probe.get("state") != "AVAILABLE":
        bus.append_audit_event(
            audit_path, "external_integration_unavailable", actor="marcus",
            task_id=task_id, details={"integration": name, "state": probe.get("state"), "error": probe.get("error")},
        )
        return {
            "ok": False,
            "integration": name,
            "state": probe.get("state", "UNAVAILABLE"),
            "task_id": task_id,
            "attempts": 0,
            "error": probe.get("error") or "{0} is {1}".format(name, probe.get("state")),
            "output": None,
        }

    exe = probe["executable"]
    run = runner_fn or subprocess.run
    run_kwargs = {"cwd": repo_root, "capture_output": True, "text": True, "timeout": timeout}
    if runner_fn is None or runner_fn is subprocess.run:
        env = dict(os.environ)
        env.setdefault("PYTHONIOENCODING", "utf-8:replace")
        run_kwargs["encoding"] = "utf-8"
        run_kwargs["errors"] = "replace"
        run_kwargs["env"] = env
    attempts = 0
    last_err = None
    for attempt in range(max(1, int(max_retries) + 1)):
        attempts = attempt + 1
        try:
            proc = run([exe] + list(cmd_args), **run_kwargs)
            if proc.returncode == 0:
                bus.append_audit_event(
                    audit_path, "external_task_succeeded", actor=name,
                    task_id=task_id, details={"attempts": attempts},
                )
                return {
                    "ok": True,
                    "integration": name,
                    "state": "CONNECTED",
                    "task_id": task_id,
                    "attempts": attempts,
                    "exit_code": 0,
                    "output": (proc.stdout or "").strip(),
                    "error": None,
                }
            last_err = (proc.stderr or proc.stdout or "Exit code {0}".format(proc.returncode)).strip()
        except subprocess.TimeoutExpired:
            last_err = "Timed out after {0}s".format(timeout)
        except Exception as exc:
            last_err = str(exc)

    bus.append_audit_event(
        audit_path, "external_task_failed", actor=name,
        task_id=task_id, details={"attempts": attempts, "error": last_err},
    )
    return {
        "ok": False,
        "integration": name,
        "state": "FAILED",
        "task_id": task_id,
        "attempts": attempts,
        "error": last_err,
        "output": None,
    }
