"""Resolve only the user's own named Modal deployments. No saved workspace URL."""
import os
import re


def modal_endpoint(key):
    if key not in {"qwen35-9b", "qwen35-2b", "gemma4-e4b", "ministral3-8b"}:
        raise ValueError("Unknown Telecom deployment")
    workspace = os.getenv("TAU2_MODAL_WORKSPACE", "")
    if not workspace:
        # Offline validation must not contact an arbitrary deployment.
        return "https://unconfigured.invalid/v1"
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", workspace):
        raise ValueError("TAU2_MODAL_WORKSPACE must be a Modal workspace slug")
    return f"https://{workspace}--routerlab-telecom-{key}-serve.us-east.modal.run/v1"
