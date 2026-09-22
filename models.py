"""
Citadel — Model Layer.

This is the ONLY module in the application that names a concrete model or
endpoint. Everything else asks for a capability tier ("reasoning" / "vision").
The engine is configured entirely through the environment (.env locally, the
host's secret settings when deployed). The browser never receives a model ID,
an endpoint, a provider name or a key; errors are scrubbed before they leave.
"""
from __future__ import annotations

import asyncio
import os
import re
import time

import httpx
from dotenv import load_dotenv

# Settings: .env in the project, or ~/.citadel/.env to keep secrets out of it.
load_dotenv()
load_dotenv(os.path.join(os.path.expanduser("~"), ".citadel", ".env"))


def _pick(*names: str, default: str) -> str:
    """First env var that is set wins."""
    for n in names:
        v = os.getenv(n)
        if v and v.strip():
            return v.strip()
    return default


# ------------------------------------------------------------------ engine ---
RUNTIMES: dict[str, dict] = {
    "hosted": {
        "base_url": os.getenv("LLM_BASE_URL", "").rstrip("/"),
        "api_key": os.getenv("LLM_API_KEY", ""),
        "models": {
            "reasoning": _pick("TEXT_MODEL", default=""),
            "vision": _pick("VISION_MODEL", default=""),
        },
        "timeout": 180,
    },
}

RUNTIME_LABEL = {"hosted": "engine"}

# Capability tiers. `public_name` is what the UI shows.
ENGINES: dict[str, dict] = {
    "reasoning": {
        "public_name": "Citadel Reasoning Engine",
        "version": "v1",
        "modalities": ["text"],
        "handles": "documents, data, code and reports",
    },
    "vision": {
        "public_name": "Citadel Vision Engine",
        "version": "v1",
        "modalities": ["text", "image"],
        "handles": "photographs, scans, diagrams and drawings",
    },
}


def key_configured() -> bool:
    """True when the engine has an endpoint and a credential."""
    k = RUNTIMES["hosted"]["api_key"]
    return bool(k) and "PASTE_YOUR" not in k and bool(RUNTIMES["hosted"]["base_url"])


def resolve(runtime: str, tier: str) -> str:
    """(runtime, tier) -> concrete model ID. Server-side only."""
    return RUNTIMES[runtime]["models"].get(tier) or RUNTIMES[runtime]["models"]["reasoning"]


def public_name(tier: str) -> str:
    e = ENGINES.get(tier, ENGINES["reasoning"])
    return f"{e['public_name']} {e['version']}"


# ------------------------------------------------------------ availability ---
# The engine is probed at most every PROBE_TTL seconds for the status badge.
PROBE_TTL = 20.0
_state = {"hosted": {"ok": None, "at": 0.0}}


async def refresh(force: bool = False) -> None:
    st = _state["hosted"]
    if not force and time.monotonic() - st["at"] <= PROBE_TTL:
        return
    ok = False
    if key_configured():
        cfg = RUNTIMES["hosted"]
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{cfg['base_url']}/models",
                                     headers={"Authorization": f"Bearer {cfg['api_key']}"})
            ok = r.status_code == 200
        except httpx.HTTPError:
            ok = False
    st.update(ok=ok, at=time.monotonic())


def mark(rt: str, ok: bool, reachable: bool = True) -> None:
    _state[rt]["ok"] = ok
    _state[rt]["at"] = time.monotonic()


async def route(tier: str) -> list[str]:
    """Runtimes to try for this tier, in order."""
    return ["hosted"] if key_configured() else []


async def runtime_status() -> dict:
    """What the top bar shows. No provider, model or endpoint."""
    await refresh()
    return {
        "active": "ready" if _state["hosted"]["ok"] else "none",
        "configured": key_configured(),
    }


_CREDENTIAL = re.compile(r"\b(gsk|sk|sk-proj|pk|xai)[-_][A-Za-z0-9_\-]{6,}")
_VENDOR = re.compile(r"\b(groq|ollama|openai|anthropic|qwen[\w.:-]*|llama[\w.:-]*|gpt-oss[\w.:-]*|"
                     r"meta-llama|mistral[\w.:-]*|gemma[\w.:-]*)\b", re.I)


def scrub(text: str) -> str:
    """Remove provider names, model IDs, endpoints and credentials from text
    that may reach the operator."""
    out = _CREDENTIAL.sub("[credential]", text or "")
    for cfg in RUNTIMES.values():
        for m in cfg["models"].values():
            out = out.replace(m, "the engine")
        host = re.sub(r"^https?://", "", cfg["base_url"]).split("/")[0]
        out = out.replace(cfg["base_url"], "the runtime").replace(host, "the runtime")
    return _VENDOR.sub("engine", out)


# ------------------------------------------------------- modality routing ---
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}

# Tools that are structurally visual — these bypass heuristics entirely.
VISION_TOOLS = {"analyze_image"}

_VISION_HINTS = re.compile(
    r"\b(image|images|photo|photos|photograph|picture|pictures|scan|scanned|"
    r"visual|visually|diagram|drawing|blueprint|screenshot|jpg|jpeg|png|"
    r"look at|see the|shown in|depicted|wear|damage|crack|corrosion|defect)\b",
    re.I,
)


def classify_work(goal: str = "", filenames: list[str] | None = None,
                  tool: str | None = None, vision_available: bool = True) -> dict:
    """
    Decide which engine handles a unit of work, and say why.

    Order of precedence:
      1. The tool being invoked (hard rule — analyze_image is always visual).
      2. Presence of image files in scope.
      3. Language in the goal that implies visual inspection.
      4. Default to the reasoning engine.
    """
    filenames = filenames or []

    if tool and tool in VISION_TOOLS:
        tier = "vision"
        reason = f"tool '{tool}' operates on image data"
    elif not vision_available:
        # The agent was granted no image-capable tool, so it structurally
        # cannot reach the vision engine. Never advertise it as multimodal.
        tier = "reasoning"
        reason = "no image-capable tool granted to this agent"
    else:
        images = [f for f in filenames if os.path.splitext(f)[1].lower() in IMAGE_EXT]
        if images:
            tier = "vision"
            reason = f"{len(images)} image file(s) in scope: {', '.join(images[:3])}"
        elif goal and _VISION_HINTS.search(goal):
            tier = "vision"
            reason = "the goal describes visual inspection"
        else:
            tier = "reasoning"
            reason = "text, tabular and code content only"

    return {
        "tier": tier,
        "engine": public_name(tier),
        "modality": "MULTIMODAL" if tier == "vision" else "TEXT",
        "reason": reason,
    }


# ---------------------------------------------------------------- reporting -
def public_manifest() -> dict:
    """
    Everything the browser is allowed to know. Deliberately contains no model
    ID, no endpoint, no provider and no key. Live state comes from
    runtime_status().
    """
    return {
        "configured": key_configured(),
        "engines": [
            {
                "tier": tier,
                "name": f"{e['public_name']} {e['version']}",
                "modalities": e["modalities"],
                "handles": e["handles"],
            }
            for tier, e in ENGINES.items()
        ],
    }
