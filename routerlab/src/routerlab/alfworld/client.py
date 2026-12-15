from __future__ import annotations

import os
import re
import time
from dataclasses import asdict

from ..contracts import ModelUsage
from ..model import ModelClient


class ServiceError(RuntimeError):
    def __init__(self, message, attempts=None):
        super().__init__(message)
        self.attempts = attempts or []


def _safe_provider_error(exc):
    """Keep bounded provider diagnostics while redacting credential-shaped text."""

    body = getattr(exc, "body", None)
    payload = body.get("error", body) if isinstance(body, dict) else None
    if not isinstance(payload, dict):
        return {}
    details = {}
    for source, target in (("type", "provider_type"), ("code", "provider_code"),
                           ("message", "provider_message")):
        value = payload.get(source)
        if value is None:
            continue
        text = str(value).replace("\r", " ").replace("\n", " ")[:500]
        text = re.sub(r"hf_[A-Za-z0-9_-]+", "[REDACTED_HF_TOKEN]", text)
        text = re.sub(r"(?i)bearer\s+[A-Za-z0-9._-]+", "Bearer [REDACTED]", text)
        details[target] = text
    return details


class ChatClient(ModelClient):
    """Explicit ALFWorld request controls; MBPP transport defaults are untouched."""

    def __init__(self, settings, requests):
        from openai import OpenAI
        self.settings, self.requests = settings, requests
        self.model_id = settings["checkpoint"]
        url = os.environ.get(settings.get("endpoint_env", ""), settings.get("base_url", ""))
        key = os.environ.get(settings.get("api_key_env", ""), "")
        if not url or not key:
            raise ValueError("Model endpoint/API key environment variables are missing")
        self.client = OpenAI(base_url=url, api_key=key, max_retries=0)

    def generate(self, messages):
        raise NotImplementedError("ALFWorld calls must specify output cap and deadline")

    def call(self, messages, *, max_tokens, deadline, timeout):
        settings = self.settings
        body = {"model": settings["checkpoint"], "messages": messages, "max_tokens": max_tokens}
        for key in ("temperature", "top_p", "response_format", "reasoning_effort"):
            if settings.get(key) is not None:
                value = settings[key]
                body[key] = {"type": value} if key == "response_format" and isinstance(value, str) else value
        extra = settings.get("extra_body", {})
        if settings.get("thinking") is False and not extra:
            raise ValueError("thinking=false requires a pinned provider-specific extra_body")
        if extra:
            body["extra_body"] = extra
        attempts = []
        started = time.monotonic()
        for attempt in range(self.requests["max_transient_retries"] + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ServiceError("Episode deadline exceeded before model request")
            before = time.monotonic()
            try:
                response = self.client.chat.completions.create(**body, timeout=min(timeout, remaining))
                attempts.append({"attempt": attempt + 1, "status": "ok", "latency_ms": (time.monotonic() - before) * 1000})
                break
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                attempt_record = {"attempt": attempt + 1, "status": status,
                                  "error_type": type(exc).__name__}
                attempt_record.update(_safe_provider_error(exc))
                attempts.append(attempt_record)
                if status not in (429, 500, 502, 503, 504) or attempt == self.requests["max_transient_retries"]:
                    raise ServiceError(f"Model transport failure: status={status}, type={type(exc).__name__}", attempts) from exc
                if deadline - time.monotonic() <= 1:
                    raise ServiceError("No deadline remaining for retry", attempts) from exc
                time.sleep(1)
        usage = response.usage.model_dump() if response.usage else {}
        choice = response.choices[0]
        if getattr(choice.message, "refusal", None):
            raise ServiceError("Model refused request")
        cost = usage.get("cost")
        expected = getattr(self, "expected_models", None)
        if expected and response.model not in expected:
            raise ServiceError("Provider resolved model drifted from deployment probe", attempts)
        return {"text": choice.message.content or "", "resolved_model": response.model,
                "finish_reason": choice.finish_reason,
                "usage": asdict(ModelUsage(input_tokens=usage.get("prompt_tokens", 0) or 0,
                                          output_tokens=usage.get("completion_tokens", 0) or 0,
                                          cost_usd=float(cost or 0))),
                "cost_reported": cost is not None, "attempts": attempts,
                "latency_ms": (time.monotonic() - started) * 1000}
