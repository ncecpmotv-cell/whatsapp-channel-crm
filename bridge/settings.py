"""Model selection as a product surface.

The owner should not need a shell to move the agent between the local FreeRide gateway and a direct
provider. This module turns PicoClaw's `model_list` into page rows and performs the switch through
the same CLI the agent uses (`picoclaw model <name>`), then restarts the agent so the running
gateway picks the new default up.
"""
from __future__ import annotations

import logging
import os
import subprocess

import modelwatch

log = logging.getLogger("bridge.settings")

# Friendly names for the three roles. Internal names stay as PicoClaw knows them.
LABELS: dict[str, tuple[str, str]] = {
    "freeride": ("FreeRide", "بوابة محلية على المنفذ 11343 توزّع الطلب على مزوّدين مجانيين وتتنقّل عند نفاد الحصة"),
    "default": ("Direct", "Ollama Cloud مباشرة بلا بوابة — طبقة أقل وزمن أقل"),
    "fallback": ("احتياطي", "OpenRouter مباشرة — طبقة مجانية بسقف يومي"),
}

SV = "/data/data/com.termux/files/usr/bin/sv"
SVDIR = "/data/data/com.termux/files/usr/var/service"


def _host(base: str) -> str:
    host = (base or "").split("://")[-1]
    return host.split("/")[0]


def options(home: str) -> list[dict]:
    """Every configured model, marked with the active one and a friendly label."""
    active = modelwatch.current_model(home)
    rows = []
    for item in modelwatch.read_models(home):
        label, desc = LABELS.get(item["name"], (item["name"], ""))
        rows.append({
            "name": item["name"],
            "label": label,
            "desc": desc,
            "model": item.get("model") or "",
            "base": item.get("base") or "",
            "host": _host(item.get("base") or ""),
            "enabled": item.get("enabled", True),
            "active": item["name"] == active,
        })
    return rows


def probe_all(home: str, timeout: float = 3.0) -> list[dict]:
    """Liveness per option: GET /models, no tokens spent, short timeout for a page action."""
    out = []
    for row in options(home):
        healthy, reason = modelwatch.probe(row, timeout=timeout)
        out.append({"name": row["name"], "label": row["label"], "healthy": healthy, "reason": reason})
    return out


def restart_agent() -> bool:
    """Restart PicoClaw so the new default is what the running gateway actually uses."""
    if not os.path.exists(SV):
        return False
    try:
        result = subprocess.run([SV, "restart", "picoclaw"], capture_output=True, text=True,
                                env=dict(os.environ, SVDIR=SVDIR), timeout=30)
        return result.returncode == 0
    except Exception:
        log.warning("picoclaw restart failed", exc_info=True)
        return False


def switch(name: str, home: str) -> dict:
    """Switch the agent's default model. Only names already configured are accepted."""
    known = {row["name"] for row in modelwatch.read_models(home)}
    if name not in known:
        return {"ok": False, "error": "unknown_model", "active": modelwatch.current_model(home)}
    ok, output = modelwatch.switch(name, home)
    restarted = restart_agent() if ok else False
    active = modelwatch.current_model(home)
    return {"ok": bool(ok and active == name), "error": "" if ok else "cli_failed",
            "output": output, "restarted": restarted, "active": active, "to": name}
