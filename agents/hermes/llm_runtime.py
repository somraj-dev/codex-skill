#!/usr/bin/env python3
"""MARCUS Phase 9 Real LLM Intelligence & Streaming Runtime.

Python 3.8+ standard-library only.
Connects MARCUS / Hermes to genuinely authenticated LLM providers:
  1. Hermes CLI (`hermes chat -q ... --format stream-json`) when Hermes auth/API key is configured
  2. Codex CLI (`codex exec --skip-git-repo-check -s read-only -`) when Codex is logged in
  3. Direct OpenAI / OpenRouter HTTP API (`OPENAI_API_KEY` / `OPENROUTER_API_KEY`)

Never labels local deterministic responses as external AI.
Never claims an LLM is connected without verified credentials/auth.
Never logs or prints API keys.
"""

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import integrations  # noqa: E402

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _check_codex_auth(timeout=8, runner_fn=None):
    exe = integrations.find_codex_binary()
    if not exe:
        return False, None, "Codex CLI not installed"
    ok, rc, out, err = integrations._probe_cli(exe, ["login", "status"], timeout=timeout, runner_fn=runner_fn)
    if ok:
        return True, out.strip() or "Logged in", None
    return False, None, err or out or "Codex not logged in (exit={0})".format(rc)


def _check_http_api_keys():
    if os.environ.get("OPENROUTER_API_KEY", "").strip():
        return "openrouter", "openai/gpt-4o-mini", "https://openrouter.ai/api/v1/chat/completions", os.environ["OPENROUTER_API_KEY"].strip()
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return "openai_api", "gpt-4o-mini", "https://api.openai.com/v1/chat/completions", os.environ["OPENAI_API_KEY"].strip()
    return None, None, None, None


def probe_llm_providers(repo_root=ROOT, timeout=8, runner_fn=None):
    """Inspect all supported LLM providers truthfully without fabricating connectivity."""
    hermes_st = integrations.probe_hermes_status(repo_root=repo_root, timeout=timeout, runner_fn=runner_fn)
    codex_st = integrations.probe_codex_status(repo_root=repo_root, timeout=timeout, runner_fn=runner_fn)
    codex_auth_ok, codex_auth_detail, codex_auth_err = (
        _check_codex_auth(timeout=timeout, runner_fn=runner_fn) if codex_st.get("installed") else (False, None, "Codex not installed")
    )
    http_prov, http_model, _http_url, _http_key = _check_http_api_keys()

    providers = {
        "hermes": {
            "installed": bool(hermes_st.get("installed")),
            "authenticated": bool(hermes_st.get("auth_configured")),
            "connected": bool(hermes_st.get("connected") and hermes_st.get("auth_configured")),
            "auth_source": hermes_st.get("auth_source"),
            "version": hermes_st.get("version"),
            "detail": "Authenticated" if hermes_st.get("auth_configured") else (hermes_st.get("error") or "No API key configured"),
        },
        "codex": {
            "installed": bool(codex_st.get("installed")),
            "authenticated": bool(codex_auth_ok),
            "connected": bool(codex_st.get("connected") and codex_auth_ok),
            "version": codex_st.get("version"),
            "detail": codex_auth_detail if codex_auth_ok else codex_auth_err,
        },
        "http_api": {
            "installed": True,
            "authenticated": bool(http_prov),
            "connected": bool(http_prov),
            "provider": http_prov,
            "model": http_model,
            "detail": "Configured via environment variable" if http_prov else "No OPENAI_API_KEY or OPENROUTER_API_KEY set",
        },
    }

    active_provider = None
    active_model = None
    if providers["hermes"]["connected"]:
        active_provider = "hermes"
        active_model = "hermes-configured"
    elif providers["http_api"]["connected"]:
        active_provider = http_prov
        active_model = http_model
    elif providers["codex"]["connected"]:
        active_provider = "codex"
        active_model = "openai/codex-cli"

    return {
        "connected": active_provider is not None,
        "active_provider": active_provider,
        "active_model": active_model,
        "providers": providers,
        "checked_at": _utc_iso(),
        "setup_instructions": (
            "To enable Hermes direct LLM: run `hermes setup` or set OPENROUTER_API_KEY / OPENAI_API_KEY in "
            "~/AppData/Local/hermes/.env, or run `hermes auth add openai-codex --type oauth`."
        ),
    }


def _parse_codex_exec_output(raw_text):
    """Extract assistant response, model, provider, and session_id from `codex exec` output."""
    lines = str(raw_text or "").splitlines()
    model = None
    provider = None
    session_id = None
    in_codex_block = False
    codex_lines = []
    for ln in lines:
        s = ln.strip()
        if s.startswith("model:"):
            model = s.split(":", 1)[1].strip()
        elif s.startswith("provider:"):
            provider = s.split(":", 1)[1].strip()
        elif s.startswith("session id:"):
            session_id = s.split(":", 1)[1].strip()
        elif s == "codex":
            in_codex_block = True
            codex_lines = []
            continue
        elif s == "tokens used":
            in_codex_block = False
            continue
        elif in_codex_block:
            codex_lines.append(ln)
    answer = "\n".join(codex_lines).strip()
    if not answer and lines:
        answer = lines[-1].strip()
    return {
        "answer": answer,
        "model": model or "codex-default",
        "provider": provider or "openai",
        "session_id": session_id,
    }


def _infer_via_codex(prompt, system_prompt=None, stream_callback=None, timeout=60, repo_root=ROOT):
    exe = integrations.find_codex_binary()
    if not exe:
        return {"ok": False, "provider": "codex", "is_external_llm": False, "error": "Codex CLI not found"}
    full_prompt = prompt if not system_prompt else "{0}\n\nUser request:\n{1}".format(system_prompt.strip(), prompt)
    cmd = [exe, "exec", "--skip-git-repo-check", "-s", "read-only", "-"]
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8:replace")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=repo_root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        out_data, _ = proc.communicate(input=full_prompt, timeout=timeout)
        parsed = _parse_codex_exec_output(out_data)
        if proc.returncode != 0 or not parsed["answer"]:
            return {
                "ok": False,
                "provider": "codex",
                "model": parsed["model"],
                "is_external_llm": False,
                "error": "Codex exec failed (exit={0}): {1}".format(proc.returncode, (out_data or "")[-300:]),
            }
        if stream_callback and callable(stream_callback):
            stream_callback(parsed["answer"])
        return {
            "ok": True,
            "provider": "codex ({0})".format(parsed["provider"]),
            "model": parsed["model"],
            "response": parsed["answer"],
            "is_external_llm": True,
            "session_id": parsed["session_id"],
            "error": None,
        }
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        return {"ok": False, "provider": "codex", "is_external_llm": False, "error": "Codex exec timed out after {0}s".format(timeout)}
    except Exception as exc:
        return {"ok": False, "provider": "codex", "is_external_llm": False, "error": str(exc)}


def _infer_via_hermes(prompt, system_prompt=None, session_id=None, stream_callback=None, timeout=60, repo_root=ROOT):
    exe = integrations.find_hermes_binary()
    if not exe:
        return {"ok": False, "provider": "hermes", "is_external_llm": False, "error": "Hermes CLI not found"}
    full_prompt = prompt if not system_prompt else "{0}\n\n{1}".format(system_prompt.strip(), prompt)
    cmd = [exe, "chat", "--query-file", "-", "-Q", "--oneshot", "--format", "stream-json", "--run-budget", str(max(10, int(timeout) - 5))]
    if session_id:
        cmd.extend(["--resume", str(session_id)])
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8:replace")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=repo_root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        out_data, err_data = proc.communicate(input=full_prompt, timeout=timeout)
        chunks = []
        model = "hermes-default"
        sess_out = session_id
        for line in (out_data or "").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                ev = json.loads(s)
                if ev.get("model"):
                    model = ev["model"]
                if ev.get("session_id"):
                    sess_out = ev["session_id"]
                delta = ev.get("delta") or ev.get("content") or ev.get("text") or ""
                if isinstance(delta, str) and delta:
                    chunks.append(delta)
                    if stream_callback and callable(stream_callback):
                        stream_callback(delta)
            except Exception:
                chunks.append(s)
        answer = "".join(chunks).strip()
        if proc.returncode != 0 or not answer:
            return {
                "ok": False,
                "provider": "hermes",
                "model": model,
                "is_external_llm": False,
                "error": (err_data or out_data or "Hermes chat exited with {0}".format(proc.returncode)).strip()[:300],
            }
        return {
            "ok": True,
            "provider": "hermes",
            "model": model,
            "response": answer,
            "is_external_llm": True,
            "session_id": sess_out,
            "error": None,
        }
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        return {"ok": False, "provider": "hermes", "is_external_llm": False, "error": "Hermes chat timed out after {0}s".format(timeout)}
    except Exception as exc:
        return {"ok": False, "provider": "hermes", "is_external_llm": False, "error": str(exc)}


def _infer_via_http(prompt, system_prompt=None, stream_callback=None, timeout=45):
    prov, model, url, api_key = _check_http_api_keys()
    if not prov:
        return {"ok": False, "provider": "http_api", "is_external_llm": False, "error": "No HTTP API key configured"}
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})
    body = json.dumps({"model": model, "messages": messages, "temperature": 0.2}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer {0}".format(api_key),
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8", errors="replace"))
        choices = doc.get("choices") or []
        content = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
        if not content:
            return {"ok": False, "provider": prov, "model": model, "is_external_llm": False, "error": "Empty response from {0}".format(prov)}
        if stream_callback and callable(stream_callback):
            stream_callback(content)
        return {
            "ok": True,
            "provider": prov,
            "model": doc.get("model") or model,
            "response": content,
            "is_external_llm": True,
            "session_id": None,
            "error": None,
        }
    except urllib.error.HTTPError as exc:
        return {"ok": False, "provider": prov, "model": model, "is_external_llm": False, "error": "HTTP {0}".format(exc.code)}
    except Exception as exc:
        return {"ok": False, "provider": prov, "model": model, "is_external_llm": False, "error": str(exc)}


def infer(prompt, system_prompt=None, session_id=None, stream_callback=None, timeout=60, repo_root=ROOT, preferred_provider=None):
    """Execute genuine LLM inference against the best verified connected provider.

    Never fabricates an external AI response when no provider is authenticated.
    """
    status = probe_llm_providers(repo_root=repo_root, timeout=min(8, timeout))
    if not status["connected"]:
        return {
            "ok": False,
            "provider": "LOCAL_DETERMINISTIC",
            "model": "NONE",
            "response": None,
            "is_external_llm": False,
            "session_id": None,
            "error": "No external LLM provider authenticated.",
            "setup_instructions": status["setup_instructions"],
        }

    order = []
    if preferred_provider:
        order.append(preferred_provider)
    for cand in ("hermes", "http_api", "codex"):
        if cand not in order:
            order.append(cand)

    last_err = None
    for cand in order:
        if cand == "hermes" and status["providers"]["hermes"]["connected"]:
            res = _infer_via_hermes(prompt, system_prompt=system_prompt, session_id=session_id, stream_callback=stream_callback, timeout=timeout, repo_root=repo_root)
            if res.get("ok"):
                return res
            last_err = res.get("error")
        elif cand in ("http_api", "openai_api", "openrouter") and status["providers"]["http_api"]["connected"]:
            res = _infer_via_http(prompt, system_prompt=system_prompt, stream_callback=stream_callback, timeout=timeout)
            if res.get("ok"):
                return res
            last_err = res.get("error")
        elif cand == "codex" and status["providers"]["codex"]["connected"]:
            res = _infer_via_codex(prompt, system_prompt=system_prompt, stream_callback=stream_callback, timeout=timeout, repo_root=repo_root)
            if res.get("ok"):
                return res
            last_err = res.get("error")

    return {
        "ok": False,
        "provider": "LOCAL_DETERMINISTIC",
        "model": "NONE",
        "response": None,
        "is_external_llm": False,
        "session_id": None,
        "error": last_err or "All connected LLM providers failed.",
        "setup_instructions": status["setup_instructions"],
    }
