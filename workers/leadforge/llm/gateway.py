"""One gateway for every AI call (spec §27). Providers speak the OpenAI chat API: Groq, Google Gemini (its
OpenAI-compatible endpoint) and a local server (Ollama / llama.cpp). Nothing is called unless LLM_MODE is
`api` (cloud providers with the user's own free keys) or `local`.

Each call: scrub personal data → cache lookup → providers in order (skipping ones cooling down after a
429/5xx) → strict JSON parse + required keys → one retry with a reminder → otherwise None, so the caller
falls back to its rules. Every attempt is logged in `llm_usage`; results are cached in `llm_cache`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from leadforge.common.http import USER_AGENT
from leadforge.llm.scrub import scrub

COOLDOWN_MIN_S, COOLDOWN_MAX_S = 30, 600
TIMEOUT_S = 30


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    model: str
    key: str | None


def mode() -> str:
    m = os.environ.get("LLM_MODE", "off").strip().lower()
    return m if m in ("off", "api", "local") else "off"


def providers() -> list[Provider]:
    """Configured providers in priority order. Cloud ones need their key; local needs its URL."""
    if mode() == "off":
        return []
    if mode() == "local":
        url = os.environ.get("LOCAL_LLM_URL", "").strip()
        return [Provider("local", url.rstrip("/"), os.environ.get("LOCAL_LLM_MODEL", "qwen3:4b"), None)] if url else []
    out: list[Provider] = []
    order = [p.strip() for p in os.environ.get("LLM_PROVIDERS", "groq,gemini").split(",") if p.strip()]
    for name in order:
        if name == "groq" and os.environ.get("GROQ_API_KEY"):
            out.append(Provider("groq", "https://api.groq.com/openai/v1", os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant"),
                                os.environ["GROQ_API_KEY"]))
        elif name == "gemini" and os.environ.get("GEMINI_API_KEY"):
            out.append(Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
                                os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest"), os.environ["GEMINI_API_KEY"]))
    return out


def enabled() -> bool:
    return bool(providers())


def available(monotonic: Callable[[], float] = time.monotonic) -> bool:
    """At least one configured provider is not cooling down after a rate limit or outage."""
    now = monotonic()
    return any(_cooldown.get(p.name, (0.0, 0.0))[0] <= now for p in providers())


def cooldown_left(monotonic: Callable[[], float] = time.monotonic) -> float:
    """Seconds until the first configured provider can be asked again (0 when one is free)."""
    now = monotonic()
    waits = [max(0.0, _cooldown.get(p.name, (0.0, 0.0))[0] - now) for p in providers()]
    return min(waits) if waits else 0.0


_cooldown: dict[str, tuple[float, float]] = {}


def _cool(name: str, retry_after: str | None, now: float) -> None:
    prev = _cooldown.get(name, (0.0, 0.0))[1]
    try:
        wait = float(retry_after) if retry_after else max(COOLDOWN_MIN_S, prev * 2)
    except ValueError:
        wait = max(COOLDOWN_MIN_S, prev * 2)
    wait = min(max(wait, COOLDOWN_MIN_S), COOLDOWN_MAX_S)
    _cooldown[name] = (now + wait, wait)


def reset() -> None:
    _cooldown.clear()


def _parse_json(text: str) -> dict | None:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        val = json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            val = json.loads(m.group(0))
        except ValueError:
            return None
    return val if isinstance(val, dict) else None


def _log(conn, workspace_id, task, provider, model, ok, *, cached=False, usage=None, latency_ms=None, error=None) -> None:
    if conn is None:
        return
    usage = usage or {}
    conn.execute(
        """INSERT INTO llm_usage (workspace_id, task, provider, model, prompt_tokens, completion_tokens, latency_ms, cached, ok, error, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())""",
        (workspace_id, task, provider, model, usage.get("prompt_tokens"), usage.get("completion_tokens"), latency_ms, cached, ok,
         (error or "")[:200] or None),
    )


def complete_json(task: str, system: str, user: str, required: list[str], *, conn=None, workspace_id: int | None = None,
                  max_tokens: int = 400, transport: httpx.BaseTransport | None = None,
                  validate: Callable[[dict], bool] | None = None, monotonic: Callable[[], float] = time.monotonic) -> dict | None:
    """JSON answer with `required` keys from the first provider that gives one, or None (use your rules)."""
    chain = providers()
    if not chain:
        return None
    user = scrub(user)
    prompt_hash = hashlib.sha256(f"{system}\n---\n{user}".encode("utf-8")).hexdigest()
    ok = lambda d: d is not None and all(k in d for k in required) and (validate is None or validate(d))  # noqa: E731

    for p in chain:
        if conn is not None:
            row = conn.execute("SELECT output FROM llm_cache WHERE task = %s AND model = %s AND prompt_hash = %s",
                               (task, p.model, prompt_hash)).fetchone()
            if row:
                _log(conn, workspace_id, task, p.name, p.model, True, cached=True)
                return row["output"]

    with httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT}, transport=transport) as client:
        for p in chain:
            if _cooldown.get(p.name, (0.0, 0.0))[0] > monotonic():
                continue
            messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
            for attempt in range(2):
                started = monotonic()
                headers = {"Authorization": f"Bearer {p.key}"} if p.key else {}
                try:
                    resp = client.post(f"{p.base_url}/chat/completions", headers=headers, json={
                        "model": p.model, "messages": messages, "temperature": 0.2, "max_tokens": max_tokens,
                        "response_format": {"type": "json_object"},
                    })
                except httpx.HTTPError as exc:
                    _log(conn, workspace_id, task, p.name, p.model, False, error=type(exc).__name__)
                    _cool(p.name, None, monotonic())
                    break
                latency = int((monotonic() - started) * 1000)
                if resp.status_code in (429, 500, 502, 503, 504):
                    _log(conn, workspace_id, task, p.name, p.model, False, latency_ms=latency, error=f"HTTP {resp.status_code}")
                    _cool(p.name, resp.headers.get("retry-after"), monotonic())
                    break
                if resp.status_code >= 400:
                    _log(conn, workspace_id, task, p.name, p.model, False, latency_ms=latency, error=f"HTTP {resp.status_code}")
                    break  # bad key / model name: try the next provider, no cooldown needed
                body = resp.json()
                text = (((body.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
                data = _parse_json(text)
                if ok(data):
                    _log(conn, workspace_id, task, p.name, p.model, True, usage=body.get("usage"), latency_ms=latency)
                    if conn is not None:
                        conn.execute("""INSERT INTO llm_cache (task, model, prompt_hash, output, created_at) VALUES (%s, %s, %s, %s, now())
                                        ON CONFLICT (task, model, prompt_hash) DO NOTHING""", (task, p.model, prompt_hash, json.dumps(data)))
                    return data
                _log(conn, workspace_id, task, p.name, p.model, False, usage=body.get("usage"), latency_ms=latency, error="invalid JSON")
                messages = messages + [{"role": "assistant", "content": text[:2000]},
                                       {"role": "user", "content": f"Reply with only a JSON object with keys: {', '.join(required)}."}]
    return None


def status() -> dict[str, Any]:
    """What the dashboard shows: mode and which providers are configured (never the keys)."""
    return {"mode": mode(), "providers": [{"name": p.name, "model": p.model} for p in providers()]}
