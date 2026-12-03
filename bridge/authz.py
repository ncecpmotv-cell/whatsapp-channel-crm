"""Token classification.

Two tokens exist: the owner's `BRIDGE_TOKEN` (human) and `AGENT_TOKEN`
(agent).  The MCP face accepts both but the guard must distinguish them, and
human-only endpoints (publishing hooks) must accept the bridge token only.

Unknown or missing tokens are **agents**, never humans: a request that reaches
a guard must fail closed.
"""
from __future__ import annotations

import hmac


def caller_for(cfg, supplied: str) -> str:
    """Return 'human' only for the exact bridge token; everything else is 'agent'."""
    bridge = getattr(cfg, "bridge_token", "") or ""
    if bridge and supplied and hmac.compare_digest(bridge, supplied):
        return "human"
    return "agent"


def human_token_ok(cfg, supplied: str) -> bool:
    bridge = getattr(cfg, "bridge_token", "") or ""
    return bool(bridge and supplied) and hmac.compare_digest(bridge, supplied)
