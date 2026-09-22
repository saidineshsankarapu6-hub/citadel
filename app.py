"""
Citadel — Sovereign On-Premise Agentic AI Workbench.

Run:  uvicorn app:app --reload --port 8000
Open: http://localhost:8000
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import agent as core
import models
from sectors import (WORK_TYPES, ext_allowed, sector_key, sector_list, work_extensions,
                     work_type_key)

app = FastAPI(title="Citadel — Sovereign AI Workbench")

# Optional password for servers reachable by others. When CITADEL_PASSWORD is
# set, every page and API call needs it (the browser asks once; any username).
PASSWORD = os.getenv("CITADEL_PASSWORD", "")


@app.middleware("http")
async def require_password(request, call_next):
    if PASSWORD:
        ok = False
        header = request.headers.get("authorization", "")
        if header.lower().startswith("basic "):
            try:
                _, _, given = base64.b64decode(header[6:]).decode("utf-8").partition(":")
                ok = secrets.compare_digest(given, PASSWORD)
            except (ValueError, UnicodeDecodeError):
                ok = False
        if not ok:
            return Response(status_code=401,
                            headers={"WWW-Authenticate": 'Basic realm="Citadel"'})
    return await call_next(request)


ROOT = Path(__file__).parent
STATIC = ROOT / "static"


# ---------------------------------------------------------------- models ----
class ProposeIn(BaseModel):
    goal: str
    sector: str = "it"
    work_type: str = ""
    focus: str = ""          # selected folder or file, '' for the whole workspace


class RunIn(BaseModel):
    spec: dict


class ApproveIn(BaseModel):
    request_id: str
    approved: bool


# ------------------------------------------------------------------ meta ----
@app.get("/api/config")
def config():
    return {
        "provider": core.provider_info(),
        "tools": core.tool_catalog(),
        "sectors": sector_list(),
    }


# ----------------------------------------------------------- workspace ------
# Every workspace call names the organization. Each organization has its own
# folder, so a file uploaded in one organization is invisible to the others.
@app.get("/api/files")
def list_files(sector: str = "it"):
    return {"files": core.workspace_files(sector_key(sector))}


@app.post("/api/upload")
async def upload(sector: str = "it", work_type: str = "", folder: str = "",
                 files: list[UploadFile] = File(...), paths: list[str] = Form([])):
    """Upload files, or a whole folder (folder=<name>, paths=<relative paths>).

    A folder keeps its structure in the workspace, so it can be selected and
    worked on as one unit. A folder usually mixes file types, so files the work
    type does not accept are skipped and reported instead of failing the upload.
    """
    sector = sector_key(sector)
    wt = work_type_key(sector, work_type)
    skipped = []
    if wt:
        exts = work_extensions(wt)
        wrong = [f.filename for f in files if not ext_allowed(f.filename or "", exts)]
        if wrong and not folder:
            raise HTTPException(400, f"{', '.join(wrong)} not allowed for "
                                     f"{WORK_TYPES[wt]['label']}. Accepted: {', '.join(exts)}")
        skipped = wrong
    saved = []
    base = core.uploads_dir(sector)
    for i, f in enumerate(files):
        if f.filename in skipped:
            continue
        rel = core.clean_relpath(paths[i]) if folder and i < len(paths) else ""
        name = rel or Path(f.filename or "unnamed").name
        if not name or name.startswith("."):
            skipped.append(f.filename)
            continue
        try:
            dest = core._safe(base, name)
        except ValueError:
            skipped.append(f.filename)
            continue
        if dest.is_dir():
            skipped.append(f.filename)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(await f.read())
        saved.append(name)
    if folder and not saved:
        accepted = ", ".join(work_extensions(wt)) if wt else "supported files"
        raise HTTPException(400, f"No files in folder '{Path(folder).name}' match "
                                 f"{WORK_TYPES[wt]['label'] if wt else 'this work type'}. "
                                 f"Accepted: {accepted}")
    core.audit("workspace", "upload", sector=sector, files=saved,
               folder=Path(folder).name if folder else None, skipped=len(skipped))
    return {"saved": saved, "skipped": skipped, "files": core.workspace_files(sector)}


@app.get("/api/files/{name:path}/download")
def download_file(name: str, sector: str = "it"):
    path = core._safe(core.uploads_dir(sector_key(sector)), core.clean_relpath(name) or "_")
    if not path.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(path, filename=path.name)


@app.delete("/api/files/{name:path}")
def remove_file(name: str, sector: str = "it"):
    """Delete a file, or a whole uploaded folder."""
    sector = sector_key(sector)
    base = core.uploads_dir(sector)
    rel = core.clean_relpath(name)
    path = core._safe(base, rel or "_")
    if not rel or not path.exists() or path == base.resolve():
        raise HTTPException(404, "not found")
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
        # an emptied sub-folder is removed with its last file
        parent = path.parent
        while parent != base.resolve() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    core.audit("workspace", "manual_delete", sector=sector, file=name)
    return {"files": core.workspace_files(sector)}


# ---------------------------------------------------------- goal -> agent ---
@app.post("/api/propose")
async def propose(body: ProposeIn):
    if not body.goal.strip():
        raise HTTPException(400, "goal is required")
    try:
        return await core.propose_agent(body.goal.strip(), body.sector, body.work_type,
                                        body.focus)
    except core.WorkTypeError as exc:
        raise HTTPException(400, str(exc))
    except core.LLMError as exc:
        raise HTTPException(502, models.scrub(str(exc)))


# ------------------------------------------------------------------- run ----
@app.post("/api/run")
async def run(body: RunIn):
    async def stream():
        async for event in core.run_agent(body.spec):
            yield f"data: {json.dumps(event)}\n\n"
        yield "data: {\"type\": \"eof\"}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})


@app.post("/api/approve")
def approve(body: ApproveIn):
    ok = core.decide(body.request_id, body.approved)
    if not ok:
        raise HTTPException(410, "that approval request is no longer waiting")
    return {"ok": True}


# --------------------------------------------------------------- outputs ----
@app.get("/api/reports")
def reports(sector: str = "it"):
    out = []
    for p in sorted(core.reports_dir(sector_key(sector)).glob("*.md"), reverse=True):
        out.append({"name": p.name, "size": p.stat().st_size,
                    "title": p.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip()})
    return {"reports": out}


@app.get("/api/reports/{name}")
def report(name: str, sector: str = "it"):
    p = core.reports_dir(sector_key(sector)) / Path(name).name
    if not p.exists():
        raise HTTPException(404, "not found")
    return {"name": p.name, "markdown": p.read_text(encoding="utf-8")}


@app.get("/api/audit")
def audit(sector: str | None = None):
    """sector=<id> for one organization's trail; omit it for the whole system."""
    return {"records": core.read_audit(sector=sector_key(sector) if sector else None)}


@app.get("/api/runtime")
async def runtime():
    """Which runtime is active right now. Polled by the top bar."""
    return await models.runtime_status()


@app.get("/api/models")
async def models_health():
    """
    Diagnostic: pings each engine on each runtime. Reports only public engine
    names and runtime labels; model IDs, endpoints and providers stay private.
    """
    out = []
    status = await models.runtime_status()
    for rt in models.RUNTIMES:
        for tier in models.ENGINES:
            entry = {"runtime": models.RUNTIME_LABEL[rt], "engine": models.public_name(tier)}
            try:
                await core._call(rt, [{"role": "user", "content": "ping"}], None, tier, 0, False)
                entry["status"] = "OK"
            except core._Unavailable as exc:
                entry["status"] = f"UNAVAILABLE ({exc})"
            except core.LLMError as exc:
                entry["status"] = "FAIL"
                entry["error"] = models.scrub(str(exc))
            out.append(entry)
    return {"engines": out, "status": status}


@app.get("/preview/{run_id}/{path:path}")
def preview(run_id: str, path: str):
    base = (core.SANDBOX / Path(run_id).name).resolve()
    target = (base / path).resolve()
    if not str(target).startswith(str(base)) or not target.is_file():
        raise HTTPException(404, "not found")
    # Generated apps run in an isolated origin: their scripts work, but they
    # cannot call the workbench API as the signed-in operator.
    return FileResponse(target, headers={
        "Content-Security-Policy": "sandbox allow-scripts allow-forms allow-modals allow-popups",
        "X-Content-Type-Options": "nosniff",
    })


# -------------------------------------------------------------------- ui ----
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8"))
