from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import yaml

from .endpoints import modal_endpoint

from . import UPSTREAM_REVISION, FRAME_REVISION, BINDING_REVISION, SUBSET_SHA256


# Pin the entire custom selection, including order, sampling and upstream files.
# Hash normalized JSON so Windows line endings and indentation are immaterial.
MAIN300_SHA256 = "e4c8d16cfcb7f653001da2ef905691f0787d350ab51b51f13b9abb997f96b609"


def manifest_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def load(path, manifest_override=None):
    path = Path(path).resolve()
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if config.get("worker", {}).get("api_base") == "modal:qwen35-9b":
        config["worker"]["api_base"] = modal_endpoint("qwen35-9b")
    if config["method"] not in ("single", "fixed", "dynamic"):
        raise ValueError("method must be single, fixed or dynamic")
    if not isinstance(config.get("enforce_communication_protocol", True), bool):
        raise ValueError("enforce_communication_protocol must be a boolean")
    if config["method"] == "dynamic" and not config.get("router_model"):
        raise ValueError("dynamic requires router_model")
    if config["budget"]["max_native_steps"] <= 0 or config["budget"]["max_errors"] <= 0 or config["budget"]["wall_time_seconds"] <= 0:
        raise ValueError("Budget values must be positive")
    config["dataset"]["manifest"] = str(Path(manifest_override).resolve() if manifest_override else (path.parent / config["dataset"]["manifest"]).resolve())
    config["output_dir"] = str((path.parent / config["output_dir"]).resolve())
    if config["worker"].get("mixed_response", "reject") not in ("reject", "tool_only"):
        raise ValueError("worker.mixed_response must be reject or tool_only")
    for name in ("worker", "user_simulator"):
        model = config[name]
        if not model["checkpoint"] or not model["api_key_env"] or model["temperature"] != 0:
            raise ValueError(f"Invalid {name} model settings")
    return config


def manifest(config):
    m = json.loads(Path(config["dataset"]["manifest"]).read_text(encoding="utf-8"))
    if m.get("benchmark") == "custom":
        if manifest_digest(m) != MAIN300_SHA256 or m["seed"] != config["dataset"]["seed"]:
            raise ValueError("Expected the frozen Main300 manifest and matching seed")
        return m
    expected = {"schema_version": "telecom-manifest-v1", "benchmark": "text-v1", "preset": "text",
                "domain": "telecom", "language": "en", "upstream_revision": UPSTREAM_REVISION,
                "frame_revision": FRAME_REVISION, "binding_revision": BINDING_REVISION,
                "subset_sha256": SUBSET_SHA256, "seed": config["dataset"]["seed"]}
    for key, expected_value in expected.items():
        if m.get(key) != expected_value:
            raise ValueError(f"Manifest {key} differs from locked protocol")
    episodes = m["episodes"]
    ids = [x["episode_id"] for x in episodes]
    canonical = [x["canonical_task_id"] for x in episodes]
    if not episodes or len(episodes) > 50 or len(set(ids)) != len(ids) or len(set(canonical)) != len(canonical):
        raise ValueError("Invalid manifest episode selection")
    import re
    if any(not re.fullmatch(r"telecom-\d{3}", e) for e in ids):
        raise ValueError("Episode IDs must be opaque telecom-NNN identifiers")
    return m


def llm_args(settings):
    # Native LiteLLM handles provider credentials. Never place API keys in the
    # recorded config or model prompts.
    args = {"temperature": settings["temperature"], "top_p": settings.get("top_p", 1),
            "max_tokens": settings["max_tokens"], "timeout": settings.get("timeout_seconds", 60),
            "num_retries": settings.get("num_retries", 0)}
    if settings.get("extra_body"):
        args["extra_body"] = settings["extra_body"]
    if settings.get("api_base"):
        # tau2 logs the request kwargs. Let LiteLLM resolve this reference
        # at dispatch so neither the log nor the protocol contains the token.
        if (settings["api_key_env"] != "MODAL_PROXY_TOKEN"
                or not settings["checkpoint"].startswith("openai/")
                or settings["api_base"] != modal_endpoint("qwen35-9b")):
            raise ValueError("Unexpected Telecom Modal endpoint or credential")
        args.update(api_base=settings["api_base"], api_key="os.environ/MODAL_PROXY_TOKEN")
    return args


def credential_errors(config):
    errors = []
    if config["worker"].get("api_base") and not os.getenv("TAU2_MODAL_WORKSPACE"):
        errors.append("Export TAU2_MODAL_WORKSPACE before starting Python")
    for name in ("worker", "user_simulator"):
        env = config[name]["api_key_env"]
        if not os.getenv(env):
            errors.append(f"Missing {name} setting: {env}")
    if config["method"] == "dynamic":
        from ..config import DecisionModelConfig
        from ..decision_models import resolve_decision_model
        try:
            resolved = resolve_decision_model(DecisionModelConfig(**config["router_model"]))
            if resolved.api_key_env and not os.getenv(resolved.api_key_env):
                errors.append(f"Missing router setting: {resolved.api_key_env}")
        except Exception as exc:
            errors.append(f"Invalid router configuration: {type(exc).__name__}: {exc}")
    return errors
