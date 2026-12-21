"""Integration boundary for a later Cube Sandbox run.

The synthetic benchmark is provider-independent. This module documents the
events that a Cube Sandbox adapter should record when the real environment is
connected. It deliberately does not call a remote Cube API.
"""

from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class SandboxEvent:
    event_type: str
    sandbox_id: str
    operation_id: str
    payload: Dict[str, Any]


EVENT_TYPES = {
    "created",
    "snapshot_created",
    "paused",
    "resumed",
    "cloned",
    "tool_call_started",
    "tool_call_completed",
    "egress_audit",
    "compensation_requested",
}


def normalize_event(raw: Dict[str, Any]) -> SandboxEvent:
    """Convert a provider event into the ledger shape used by the benchmark."""
    event_type = str(raw["event_type"])
    if event_type not in EVENT_TYPES:
        raise ValueError(f"Unsupported sandbox event type: {event_type}")
    return SandboxEvent(
        event_type=event_type,
        sandbox_id=str(raw["sandbox_id"]),
        operation_id=str(raw["operation_id"]),
        payload=dict(raw.get("payload", {})),
    )
