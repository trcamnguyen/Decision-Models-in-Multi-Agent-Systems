"""Classified, fail-closed router errors for protocol v7.

A v7 router never turns one of these into STOP or into another action. The
workflow ends the episode with ``termination_reason = "router_error:<category>"``.
"""

from __future__ import annotations


ROUTER_ERROR_CATEGORIES = (
    "router_input_truncated",
    "router_input_overflow",
    "router_invalid_choice",
    "router_refusal",
    "router_transport_error",
    "router_distribution_invalid",
)
# Infrastructure failures: reported, but excluded from the "valid episodes"
# denominator (same denominator rule as pilot A).
INFRASTRUCTURE_ERROR_CATEGORIES = frozenset({"router_transport_error"})


class RouterError(RuntimeError):
    category = "router_transport_error"

    def __init__(self, message: str = "", **details) -> None:
        super().__init__(message or self.category)
        self.details = details


class RouterInputOverflow(RouterError):
    """Mandatory view content does not fit the router input budget."""

    category = "router_input_overflow"


class RouterInputTruncated(RouterError):
    """The SDK would cut the instruction, an option or state tokens."""

    category = "router_input_truncated"


class RouterInvalidChoice(RouterError):
    category = "router_invalid_choice"


class RouterRefusal(RouterError):
    category = "router_refusal"


class RouterTransportError(RouterError):
    category = "router_transport_error"


class RouterDistributionInvalid(RouterError):
    category = "router_distribution_invalid"


class LayaSDKVersionMismatch(RuntimeError):
    """Raised at load time; v7 rendering is only verified against one SDK version."""
