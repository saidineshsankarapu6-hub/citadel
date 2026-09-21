"""
Citadel — Model Layer.

This is the ONLY module in the application that names a concrete model or
endpoint. Everything else asks for a capability tier ("reasoning" / "vision").

Two inference runtimes serve the same tiers:
  hosted  a hosted open-weight runtime, used while this machine is online
  local   open-weight models running on this machine, available offline

Routing is automatic: the hosted engine while online, the on-premise engine
only while offline (no internet connection). The browser never receives a model ID, an
endpoint, a provider name or a key; errors are scrubbed before they leave.
"""
from __future__ import annotations

import asyncio
import os
import re
import time

import httpx
import psutil
from dotenv import load_dotenv

load_dotenv()


def _pick(*names: str, default: str) -> str:
    """First env var that is set wins."""
    for n in names:
        v = os.getenv(n)
        if v and v.strip():
            return v.strip()
    return default


# ---------------------------------------------------------------- runtimes ---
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
    "local": {
        "base_url": os.getenv("LOCAL_BASE_URL", "http://localhost:11434/v1").rstrip("/"),
        "api_key": os.getenv("LOCAL_API_KEY", "local"),
        "models": {
            "reasoning": os.getenv("LOCAL_TEXT_MODEL", "citadel-reasoner"),
            "vision": os.getenv("LOCAL_VISION_MODEL", "citadel-vision"),
        },
        # Lighter engines used when the preferred one does not fit in free memory.
        "fallbacks": {
            "reasoning": [os.getenv("LOCAL_TEXT_MODEL_LITE", "citadel-reasoner-lite")],
            "vision": [],
        },
        "timeout": 900,     # CPU inference on a laptop is slow
    },
}

# What the operator sees. Never a provider name.
RUNTIME_PUBLIC = {"hosted": "hosted", "local": "on_premise"}
RUNTIME_LABEL = {"hosted": "primary engine", "local": "offline engine"}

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
    """True when the hosted runtime has a credential."""
    k = RUNTIMES["hosted"]["api_key"]
    return bool(k) and "PASTE_YOUR" not in k and bool(RUNTIMES["hosted"]["base_url"])


def resolve(runtime: str, tier: str) -> str:
    """(runtime, tier) -> concrete model ID. Server-side only."""
    return RUNTIMES[runtime]["models"].get(tier) or RUNTIMES[runtime]["models"]["reasoning"]


def public_name(tier: str) -> str:
    e = ENGINES.get(tier, ENGINES["reasoning"])
    return f"{e['public_name']} {e['version']}"


# ------------------------------------------------------------ availability ---
# Each runtime is probed at most every PROBE_TTL seconds. A failed call marks
# its runtime down immediately, so the next call goes straight to the other.
PROBE_TTL = 20.0
# "online": the endpoint answered at all. "ok": it can do work right now
# (a rate-limited or misconfigured runtime is online but not ok).
_state = {rt: {"ok": None, "online": None, "at": 0.0, "models": set()} for rt in RUNTIMES}


async def _probe(rt: str) -> tuple[bool, bool, set]:
    """-> (ok, online, model ids)"""
    cfg = RUNTIMES[rt]
    if rt == "hosted" and not key_configured():
        return False, False, set()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(f"{cfg['base_url']}/models",
                                 headers={"Authorization": f"Bearer {cfg['api_key']}"})
    except httpx.HTTPError:
        return False, False, set()
    if r.status_code != 200:
        return False, True, set()
    try:
        return True, True, {str(m.get("id", "")) for m in r.json().get("data", [])}
    except ValueError:
        return False, True, set()


async def refresh(force: bool = False) -> None:
    now = time.monotonic()
    due = [rt for rt, st in _state.items() if force or now - st["at"] > PROBE_TTL]
    if not due:
        return
    results = await asyncio.gather(*(_probe(rt) for rt in due))
    for rt, (ok, online, ids) in zip(due, results):
        _state[rt].update(ok=ok, online=online, at=time.monotonic(), models=ids)


def mark(rt: str, ok: bool, reachable: bool = True) -> None:
    _state[rt]["ok"] = ok
    _state[rt]["online"] = reachable
    _state[rt]["at"] = time.monotonic()


def local_candidates(tier: str) -> list[str]:
    """On-premise engines for a tier, strongest first."""
    return [resolve("local", tier)] + RUNTIMES["local"].get("fallbacks", {}).get(tier, [])


def _local_has(tier: str) -> bool:
    ids = _state["local"]["models"]
    return any(m in ids or f"{m}:latest" in ids for m in local_candidates(tier))


async def route(tier: str) -> list[str]:
    """Runtimes to try for this tier, in order."""
    await refresh()
    online = bool(_state["hosted"]["ok"])
    local_ok = bool(_state["local"]["ok"]) and _local_has(tier)
    order = ["hosted", "local"] if online else ["local", "hosted"]
    usable = [rt for rt in order
              if (rt == "hosted" and key_configured()) or (rt == "local" and local_ok)]
    # Probes can be stale; if nothing looks usable, still try whatever is configured.
    return usable or [rt for rt in order if rt == "local" or key_configured()]


async def offline() -> bool:
    """True when the hosted engine cannot be used, so work runs on this machine."""
    await refresh()
    return not _state["hosted"]["ok"]


async def runtime_status() -> dict:
    """What the top bar shows. No provider, model or endpoint."""
    await refresh()
    online = bool(_state["hosted"]["online"])
    hosted_ok = bool(_state["hosted"]["ok"])
    local_up = bool(_state["local"]["ok"])
    ready = local_up and _local_has("reasoning")
    if hosted_ok:
        await release_local()
    return {
        "active": "ready" if hosted_ok and online else ("on_premise" if ready else "none"),
        "online": online,
        "on_premise_ready": ready,
        "on_premise_vision": local_up and _local_has("vision"),
        "policy": "Works online and offline; switches automatically.",
    }


# ------------------------------------------------------ on-premise memory ---
# A laptop that starts swapping stops responding, so on-premise engines are
# managed: only one is kept in memory at a time, and one that will not fit in
# free memory (plus a little tolerated paging) is not loaded at all. The work
# then goes to the hosted engine, or fails with a clear reason when offline.
SWAP_TOLERANCE = float(os.getenv("LOCAL_SWAP_TOLERANCE_GB", "1.0")) * 2**30


def _native_base() -> str:
    return re.sub(r"/v1/?$", "", RUNTIMES["local"]["base_url"])


def _same_model(a: str, b: str) -> bool:
    return a.split(":")[0] == b.split(":")[0]


async def prepare_local(tier: str) -> tuple[str | None, str | None]:
    """
    Pick the on-premise engine for `tier` and make room for it.

    Idle on-premise engines are unloaded first, then the strongest engine that
    fits in free memory (plus a little tolerated paging) is chosen.
    Returns (model, None) when one can run, or (None, reason) when none fits.
    """
    wanted = local_candidates(tier)
    base = _native_base()
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            loaded = [m.get("name", "") for m in
                      (await client.get(f"{base}/api/ps")).json().get("models", [])]
            for want in wanted:                   # already in memory: use it as is
                if any(_same_model(n, want) for n in loaded):
                    return want, None
            freed = False
            for name in loaded:                   # free memory held by any idle model
                await client.post(f"{base}/api/generate", json={"model": name, "keep_alive": 0})
                freed = True
            sizes = {m.get("name", ""): m.get("size", 0) for m in
                     (await client.get(f"{base}/api/tags")).json().get("models", [])}
    except (httpx.HTTPError, ValueError):
        return wanted[0], None                    # not a managed local server
    if freed:
        await asyncio.sleep(1.5)                  # let the unloaded engine release its memory
    free = psutil.virtual_memory().available
    installed = []
    for want in wanted:
        size = next((v for k, v in sizes.items() if _same_model(k, want)), None)
        if size is None:
            continue                              # this engine is not installed
        installed.append(size)
        if size <= free + SWAP_TOLERANCE:
            return want, None
    if not installed:
        return None, "the offline engine is not installed on this machine"
    return None, (f"not enough free memory ({free / 2**30:.1f} GB free, the smallest offline "
                  f"engine needs about {min(installed) / 2**30:.1f} GB). Close some programs "
                  f"and try again")


_released_at = 0.0


async def release_local() -> None:
    """The hosted engine is working: unload the on-premise engines so they
    hold no memory. They run only while offline or when the hosted engine
    fails. Checked at most every 30 seconds."""
    global _released_at
    if time.monotonic() - _released_at < 30:
        return
    _released_at = time.monotonic()
    ours = [m for t in ENGINES for m in local_candidates(t)]
    base = _native_base()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            for m in (await client.get(f"{base}/api/ps")).json().get("models", []):
                name = m.get("name", "")
                if any(_same_model(name, o) for o in ours):
                    await client.post(f"{base}/api/generate", json={"model": name, "keep_alive": 0})
    except (httpx.HTTPError, ValueError):
        pass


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
    ID, no endpoint, no provider and no key. Live runtime state comes from
    runtime_status().
    """
    return {
        "configured": key_configured() or bool(RUNTIMES["local"]["base_url"]),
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
