"""
Citadel agent core.

The execution loop:

    goal -> plan -> select tool -> check permission -> [approval gate]
         -> execute locally -> feed result back -> ... -> verify -> audit

The LLM supplies reasoning only. Every tool runs on this machine against local
files. Which runtime serves each call (hosted while online, on-premise while
offline, each covering for the other) is decided in models.py.
"""
from __future__ import annotations

import asyncio
import base64
import difflib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
import warnings
from datetime import datetime
from pathlib import Path

from contextvars import ContextVar

import httpx
from dotenv import load_dotenv

import editor
import models
import smoke
from sectors import (WORK_TYPES, get_sector, sector_key, sector_tools, system_prompt,
                     ext_allowed, work_extensions, work_prompt, work_tools, work_type_key)

load_dotenv()

# Every model binding lives in models.py. Nothing here names a vendor model.


def provider_info() -> dict:
    """What the browser is allowed to see. No model IDs, no endpoint, no key."""
    return models.public_manifest()


ROOT = Path(__file__).parent
ORGS = ROOT / "storage" / "orgs"          # one isolated folder per organization
SANDBOX = ROOT / "storage" / "sandbox"    # per run, keyed by unique run_id
AUDIT_LOG = ROOT / "storage" / "audit.jsonl"
SANDBOX.mkdir(parents=True, exist_ok=True)


def _org_dir(sector: str, kind: str) -> Path:
    d = ORGS / sector_key(sector) / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def uploads_dir(sector: str) -> Path:
    """This organization's private workspace. No other org can read it."""
    return _org_dir(sector, "uploads")


def reports_dir(sector: str) -> Path:
    return _org_dir(sector, "reports")


def prune_sandbox(days: int = 7) -> None:
    """Delete the app's own old build outputs. Uploads, reports and the audit
    log are never touched."""
    cutoff = time.time() - days * 86400
    for d in SANDBOX.iterdir():
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)


prune_sandbox()

DEMO_DATA = ROOT / "demo_data"


def seed_demo_data() -> None:
    """A fresh install (a new server, a new checkout) starts with the demo
    workspace. An organization that already has a workspace is never touched."""
    if not DEMO_DATA.is_dir():
        return
    for org in DEMO_DATA.iterdir():
        target = ORGS / org.name / "uploads"
        if org.is_dir() and not target.exists():
            shutil.copytree(org, target)


seed_demo_data()

MAX_DOC_CHARS = 14000
TEXT_EXT = {".txt", ".md", ".csv", ".json", ".py", ".js", ".ts", ".jsx", ".tsx",
            ".html", ".css", ".java", ".c", ".cpp", ".cs", ".go", ".rs", ".sql",
            ".yaml", ".yml", ".xml", ".sh", ".log", ".ini", ".cfg"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
DATA_EXT = {".csv", ".xlsx", ".xls"}


# --------------------------------------------------------------------------
# Audit trail (append-only)
# --------------------------------------------------------------------------
def audit(run_id: str, event: str, **fields) -> dict:
    rec = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "run_id": run_id,
        "event": event,
        **fields,
    }
    with AUDIT_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    return rec


def read_audit(limit: int = 300, sector: str | None = None) -> list:
    if not AUDIT_LOG.exists():
        return []
    lines = AUDIT_LOG.read_text(encoding="utf-8").strip().splitlines()
    out = []
    for ln in reversed(lines):
        try:
            rec = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if sector and rec.get("sector") != sector:
            continue
        out.append(rec)
        if len(out) >= limit:
            break
    return out


# --------------------------------------------------------------------------
# Safe path handling — the agent cannot escape the workspace
# --------------------------------------------------------------------------
def _safe(base: Path, name: str) -> Path:
    p = (base / name).resolve()
    if not str(p).startswith(str(base.resolve())):
        raise ValueError(f"path escapes workspace: {name}")
    return p


def workspace_files(sector: str) -> list:
    out = []
    for p in sorted(uploads_dir(sector).iterdir()):
        if not p.is_file() or p.name == ".gitkeep":
            continue
        ext = p.suffix.lower()
        kind = ("image" if ext in IMAGE_EXT else
                "data" if ext in DATA_EXT else
                "code" if ext in {".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".rs", ".c", ".cpp", ".cs", ".sql"} else
                "document")
        out.append({"name": p.name, "kind": kind, "size": p.stat().st_size,
                    "ext": ext.lstrip(".")})
    return out


# --------------------------------------------------------------------------
# LLM call
# --------------------------------------------------------------------------
class LLMError(RuntimeError):
    pass


class _Unavailable(Exception):
    """This runtime cannot serve the call right now; the next one should try.
    `tier_only` means only this engine is affected, not the whole runtime."""

    def __init__(self, reason: str, tier_only: bool = False):
        super().__init__(reason)
        self.tier_only = tier_only


# Which runtime served each model call in the current run (timeline + audit).
_RUN_TRACE: ContextVar[list | None] = ContextVar("run_trace", default=None)


async def _call(rt: str, messages: list, tools: list | None, tier: str,
                temperature: float, json_mode: bool) -> dict:
    cfg = models.RUNTIMES[rt]
    model = models.resolve(rt, tier)
    if rt == "local":
        model, blocked = await models.prepare_local(tier)
        if blocked:
            raise _Unavailable(blocked, tier_only=True)
    payload: dict = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    for attempt in range(3):
        try:
            async with httpx.AsyncClient(timeout=cfg["timeout"]) as client:
                r = await client.post(
                    f"{cfg['base_url']}/chat/completions",
                    headers={"Authorization": f"Bearer {cfg['api_key']}",
                             "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.TimeoutException:
            raise _Unavailable("timed out")
        except httpx.RequestError:
            raise _Unavailable("unreachable")
        if r.status_code == 429 and attempt < 2:
            # Rate limited: wait briefly and retry before handing over.
            try:
                wait = float(r.headers.get("retry-after") or 0)
            except ValueError:
                wait = 0
            await asyncio.sleep(min(wait or 2.0 * (attempt + 1), 8.0))
            continue
        break

    if r.status_code < 400:
        return r.json()

    reason = ""
    try:
        reason = (r.json().get("error") or {}).get("message", "") or ""
    except Exception:
        pass
    # Full detail goes to the local server log only, never to the operator.
    print(f"[citadel] {rt} runtime {r.status_code} on tier={tier}: {reason[:300]}", flush=True)
    # Only a lost connection hands work to the other runtime. A reachable
    # runtime that returns an error reports it plainly instead.
    if r.status_code == 429:
        raise LLMError("The engine is busy right now. Please try again in a moment.")
    if r.status_code in (401, 403):
        raise LLMError("The inference credential was rejected.")
    if r.status_code == 404:
        raise LLMError("The requested engine is not available on this runtime.")
    if r.status_code >= 500:
        raise LLMError(f"The engine returned an error ({r.status_code}). Please try again.")
    raise LLMError(f"Inference runtime error {r.status_code}"
                   + (f": {models.scrub(reason)[:180]}" if reason else "."))


async def llm(messages: list, tools: list | None = None, tier: str = "reasoning",
              temperature: float = 0.2, json_mode: bool = False) -> dict:
    """
    Call the engine bound to `tier` on whichever runtime is available: the
    hosted engine while online, the on-premise engine while offline, and each
    takes over automatically when the other fails. The caller never names a
    model or a runtime.
    """
    failed: list[tuple[str, str]] = []
    for rt in await models.route(tier):
        try:
            data = await _call(rt, messages, tools, tier, temperature, json_mode)
        except _Unavailable as exc:
            if not exc.tier_only:
                models.mark(rt, False, reachable=False)
            failed.append((rt, str(exc)))
            continue
        models.mark(rt, True)
        if rt == "hosted":
            await models.release_local()     # on-premise engines stay unloaded while online
        trace = _RUN_TRACE.get()
        if trace is not None:
            trace.append({"runtime": rt, "tier": tier, "failed": failed})
        # Reasoning-style engines emit chain-of-thought inline. Strip it so it
        # never reaches the operator's screen or a saved report.
        for choice in data.get("choices", []):
            msg = choice.get("message") or {}
            if isinstance(msg.get("content"), str):
                msg["content"] = _strip_reasoning(msg["content"])
        return data

    local_reason = next((why for rt, why in failed if rt == "local"), None)
    if local_reason:
        raise LLMError(f"The on-premise engine could not run this request: {local_reason}.")
    if failed:
        raise LLMError("There is no internet connection and the on-premise engine is not "
                       "available on this machine.")
    raise LLMError("No inference engine is configured.")


_THINK_RE = re.compile(
    r"<(think|thinking|reasoning|scratchpad)>.*?</\1>", re.S | re.I)


def _strip_reasoning(text: str) -> str:
    """Remove <think>...</think> blocks, including an unterminated trailing one."""
    text = _THINK_RE.sub("", text)
    # An unclosed opener means the model was cut off mid-thought.
    text = re.sub(r"<(think|thinking|reasoning|scratchpad)>.*$", "", text, flags=re.S | re.I)
    return text.strip()


# --------------------------------------------------------------------------
# Tool implementations — all local, all synchronous unless they need the model
# --------------------------------------------------------------------------
def tool_list_workspace_files(_sector: str = "it", _exts: list | None = None, **_) -> str:
    files = workspace_files(_sector)
    if _exts:
        files = [f for f in files if ext_allowed(f["name"], _exts)]
    if not files:
        return "The workspace is empty. No files have been uploaded."
    return "Files in the organization workspace:\n" + "\n".join(
        f"- {f['name']}  ({f['kind']}, {f['size']:,} bytes)" for f in files)


def tool_read_document(filename: str, _sector: str = "it", **_) -> str:
    path = _safe(uploads_dir(_sector), filename)
    if not path.exists():
        return f"ERROR: '{filename}' is not in the workspace. Call list_workspace_files first."
    ext = path.suffix.lower()

    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return "ERROR: pypdf is not installed. Run: pip install pypdf"
        reader = PdfReader(str(path))
        chunks = []
        for i, page in enumerate(reader.pages, 1):
            txt = (page.extract_text() or "").strip()
            if txt:
                chunks.append(f"--- page {i} ---\n{txt}")
        body = "\n\n".join(chunks) or "(no extractable text — this may be a scanned PDF)"
        head = f"[{filename}: {len(reader.pages)} pages]\n"
    elif ext == ".docx":
        try:
            import docx
        except ImportError:
            return "ERROR: python-docx is not installed. Run: pip install python-docx"
        d = docx.Document(str(path))
        paras = [p.text for p in d.paragraphs if p.text.strip()]
        for tbl in d.tables:
            for row in tbl.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    paras.append(" | ".join(cells))
        body = "\n".join(paras)
        head = f"[{filename}: docx]\n"
    elif ext in TEXT_EXT:
        body = path.read_text(encoding="utf-8", errors="replace")
        head = f"[{filename}: {ext.lstrip('.')} text]\n"
    elif ext in IMAGE_EXT:
        return f"'{filename}' is an image. Use analyze_image instead."
    else:
        return f"ERROR: cannot read '{ext}' files as text."

    if len(body) > MAX_DOC_CHARS:
        body = body[:MAX_DOC_CHARS] + f"\n\n[truncated — {len(body):,} chars total]"
    return head + body


async def tool_analyze_image(filename: str, question: str = "Describe this image in detail.",
                             _sector: str = "it", **_) -> str:
    path = _safe(uploads_dir(_sector), filename)
    if not path.exists():
        return f"ERROR: '{filename}' is not in the workspace."
    if path.suffix.lower() not in IMAGE_EXT:
        return f"ERROR: '{filename}' is not an image."

    mime = mimetypes.guess_type(str(path))[0] or "image/png"
    b64 = base64.b64encode(path.read_bytes()).decode()
    msgs = [{
        "role": "user",
        "content": [
            {"type": "text", "text":
                f"{question}\n\nDescribe only what is actually visible. "
                f"If something is unclear, say it is unclear."},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ],
    }]
    data = await llm(msgs, tier="vision", temperature=0.1)
    return f"[vision analysis of {filename}]\n" + data["choices"][0]["message"]["content"]


def tool_analyze_data(filename: str, _sector: str = "it", **_) -> str:
    path = _safe(uploads_dir(_sector), filename)
    if not path.exists():
        return f"ERROR: '{filename}' is not in the workspace."
    try:
        import pandas as pd
    except ImportError:
        return "ERROR: pandas is not installed. Run: pip install pandas"

    ext = path.suffix.lower()
    try:
        if ext == ".csv":
            df = pd.read_csv(path)
        elif ext in {".xlsx", ".xls"}:
            df = pd.read_excel(path)
        else:
            return f"ERROR: analyze_data handles .csv/.xlsx, not '{ext}'."
    except Exception as exc:
        return f"ERROR parsing {filename}: {exc}"

    parts = [
        f"[{filename}] {df.shape[0]:,} rows x {df.shape[1]} columns",
        "\nColumns and types:\n" + df.dtypes.astype(str).to_string(),
        "\nFirst 10 rows:\n" + df.head(10).to_string(),
    ]
    nums = df.select_dtypes("number")
    if not nums.empty:
        parts.append("\nNumeric summary:\n" + nums.describe().to_string())
    nulls = df.isnull().sum()
    nulls = nulls[nulls > 0]
    if not nulls.empty:
        parts.append("\nMissing values:\n" + nulls.to_string())

    # Date comparisons are computed here, not left to the model: small engines
    # get "which rows are before today" wrong far more often than code does.
    today = pd.Timestamp(datetime.now().date())
    key = df.columns[0]
    dated = []
    for col in df.columns[1:]:
        if pd.api.types.is_numeric_dtype(df[col]):
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            when = pd.to_datetime(df[col], errors="coerce")
        filled = df[col].notna() & df[col].astype(str).str.strip().ne("")
        if filled.sum() < 2 or when[filled].isna().mean() > 0.2:
            continue
        ids = lambda m: ", ".join(df.loc[m, key].astype(str)) or "none"
        dated.append(f"- {col}: before today -> {ids(when < today)}; today or later -> "
                     f"{ids(when >= today)}; blank -> {ids(~filled)}")
    if dated:
        parts.append(f"\nDates compared with today ({today.date()}), listed by {key}:\n"
                     + "\n".join(dated))
    out = "\n".join(parts)
    return out[:MAX_DOC_CHARS]


_FENCE_RE = re.compile(r"^\s*```[a-zA-Z0-9_+-]*\s*\n(.*?)\n?\s*```\s*$", re.S)


def _strip_fence(text: str) -> str:
    """Engines wrap file bodies in markdown fences even when told not to."""
    m = _FENCE_RE.match(text.strip())
    return (m.group(1) if m else text).strip("\n")


_COMMENTS_ASKED = re.compile(
    r"\b(comment|comments|commented|docstrings?|annotate|annotated|document the code|explain the code)\b",
    re.I)


def _comment_rule(goal: str) -> str:
    if _COMMENTS_ASKED.search(goal or ""):
        return "Include clear comments, as the operator asked for them."
    return "Do not write any comments or docstrings. Output code only."


async def tool_scaffold_project(files: list | None = None, project_brief: str = "",
                                _run_id: str = "", _goal: str = "", **_) -> str:
    """
    Build a multi-file project.

    The engine supplies only the file LIST here (small JSON). Each file body is
    then produced by its own plain completion that returns raw text. File
    contents never travel inside tool-call JSON, which is what breaks large
    code payloads.
    """
    if not isinstance(files, list) or not files:
        return ("ERROR: 'files' must be a non-empty list of objects like "
                '{"path": "index.html", "spec": "what this file must contain"}.')

    run_dir = SANDBOX / _run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    plan = [f for f in files if isinstance(f, dict) and f.get("path")][:10]
    if not plan:
        return "ERROR: no valid {path, spec} entries found in 'files'."

    # Markup first, then styles, then scripts: each file is generated with the
    # ones before it in view, so ids, classes and names line up across files.
    order = {".html": 0, ".htm": 0, ".css": 1, ".js": 2, ".mjs": 2}
    plan.sort(key=lambda f: order.get(Path(str(f["path"])).suffix.lower(), 3))
    manifest = "\n".join(f"- {f['path']}: {f.get('spec', '')}" for f in plan)
    written, failed = [], []
    sources: dict[str, str] = {}

    for f in plan:
        path, spec = str(f["path"]), str(f.get("spec", ""))
        prior = "".join(f"\n--- {p} ---\n{c[:6000]}" for p, c in sources.items())[:16000]
        try:
            data = await llm(
                [{"role": "system",
                  "content": "You emit raw file contents and nothing else. No markdown "
                             "fences, no commentary, no explanation before or after."},
                 {"role": "user",
                  "content": f"Operator's request: {_goal or '(not given)'}\n"
                             f"Project brief: {project_brief or '(none given)'}\n\n"
                             f"Every file in this project:\n{manifest}\n\n"
                             f"Files already written (match their ids, classes and names "
                             f"exactly):{prior or ' none yet'}\n\n"
                             f"Write the COMPLETE contents of `{path}`.\n"
                             f"This file must: {spec}\n\n"
                             f"Rules:\n"
                             f"- Output ONLY the file contents, starting at its first character.\n"
                             f"- Build the complete, polished, fully working thing a real user "
                             f"expects from the operator's request (for example, a calculator has "
                             f"a display and a clickable keypad with digits, operators, decimal "
                             f"point, clear and equals, laid out as a 4-column grid like a real "
                             f"calculator, plus keyboard support). Clean, modern, "
                             f"responsive UI.\n"
                             f"- No placeholders, no 'rest of code here'. Write it all.\n"
                             f"- Do not load anything from the internet (no CDNs, web fonts or "
                             f"remote images); the app must work fully offline.\n"
                             f"- Never use eval(), new Function() or innerHTML with user input. "
                             f"Parse and evaluate input explicitly.\n"
                             f"- Format the code normally with standard indentation and line "
                             f"breaks. Never minify.\n"
                             f"- Element ids, classes and function names must match the other "
                             f"files in this project exactly.\n"
                             f"- Link to the other files above with plain relative paths.\n"
                             f"- Keep styling self-consistent across the project.\n"
                             f"- {_comment_rule(_goal)}"}],
                temperature=0.25)
            body = _strip_fence(data["choices"][0]["message"]["content"] or "")
            if not body:
                failed.append(f"{path} (engine returned nothing)")
                continue
            target = _safe(run_dir, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
            written.append(f"{path} ({len(body):,} bytes)")
            sources[path] = body
        except LLMError as exc:
            failed.append(f"{path} ({exc})")

    out = ""
    if written:
        out += "Wrote to the sandbox:\n" + "\n".join(f"- {w}" for w in written)
    if failed:
        out += ("\nFailed:\n" if written else "ERROR: every file failed:\n") \
               + "\n".join(f"- {x}" for x in failed)
    return out


async def tool_fix_code(filename: str, _run_id: str = "", _sector: str = "it",
                        _goal: str = "", **_) -> str:
    """
    Correct a code file from the workspace. The fixed file goes to the sandbox;
    the operator's original upload is never modified.
    """
    src = _safe(uploads_dir(_sector), filename)
    if not src.exists():
        return f"ERROR: '{filename}' is not in the workspace. Call list_workspace_files first."
    if src.suffix.lower() not in TEXT_EXT:
        return f"ERROR: '{filename}' is not a source code file."
    source = src.read_text(encoding="utf-8", errors="replace")
    if len(source) > 60000:
        return f"ERROR: '{filename}' is too large to fix in one pass ({len(source):,} chars)."

    keep = ("Leave the operator's existing comments as they are unless the line "
            "they belong to is removed. Do not add new comments or docstrings."
            if not _COMMENTS_ASKED.search(_goal or "")
            else "Add clear comments where they help, as the operator asked.")
    data = await llm(
        [{"role": "system",
          "content": "You emit the raw contents of one corrected source file and nothing "
                     "else. No markdown fences, no explanation before or after."},
         {"role": "user",
          "content": f"Operator's request: {_goal}\n\n"
                     f"Fix every error in `{filename}`: syntax errors, runtime errors, logic "
                     f"bugs and security defects (for example injection, hardcoded secrets, "
                     f"weak hashing, unsafe eval, unclosed resources, unhandled division by zero).\n\n"
                     f"Rules:\n"
                     f"- Return ONLY the complete corrected file, from its first character.\n"
                     f"- Keep the same structure, names, formatting and behaviour except where "
                     f"a fix needs a change.\n"
                     f"- Secrets must come from environment variables, never literals.\n"
                     f"- {keep}\n\n"
                     f"FILE `{filename}`:\n{source}"}],
        temperature=0.1)
    fixed = _strip_fence(data["choices"][0]["message"]["content"] or "")
    if not fixed.strip():
        return "ERROR: the engine returned an empty file."

    out = _safe(SANDBOX / _run_id, filename)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(fixed + ("\n" if not fixed.endswith("\n") else ""), encoding="utf-8")

    changed = sum(1 for ln in difflib.unified_diff(source.splitlines(), fixed.splitlines(),
                                                   lineterm="", n=0)
                  if ln[:1] in "+-" and not ln.startswith(("+++", "---")))
    return (f"Corrected {filename}: {changed} line(s) changed. Written to the sandbox; "
            f"the original upload is unchanged.")


_EDITS: dict[str, list] = {}   # run_id -> files edited during that run


async def _ask(prompt: str, json_mode: bool = False) -> str:
    data = await llm([{"role": "user", "content": prompt}], temperature=0.1, json_mode=json_mode)
    return data["choices"][0]["message"]["content"] or ""


async def tool_edit_file(filename: str, instructions: str = "", _run_id: str = "",
                         _sector: str = "it", _goal: str = "", **_) -> str:
    """
    Edit a workspace file as the operator asked. The edited copy is saved next
    to the original, which is never modified.
    """
    src = _safe(uploads_dir(_sector), filename)
    if not src.exists():
        return f"ERROR: '{filename}' is not in the workspace. Call list_workspace_files first."
    try:
        info = await editor.edit_file(src, _goal or instructions, instructions, _ask)
    except editor.EditError as exc:
        return f"ERROR: {exc}"
    except Exception as exc:        # unreadable spreadsheet, corrupt docx, engine failure
        return f"ERROR: could not edit '{filename}' ({type(exc).__name__}: {exc})"
    info.update(source=filename, sector=_sector)
    _EDITS.setdefault(_run_id, []).append(info)
    return (f"Edited copy saved to the workspace as '{info['output_name']}' "
            f"(the original is unchanged): {info['summary']}")


_SCRIPT_RE = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)
# eval(...) / exec(...) / new Function(...), but not method calls like regex.exec(...)
_UNSAFE_RE = re.compile(r"(?<![.\w])(eval|exec)\s*\(|\bnew\s+Function\s*\(")


# Small offline engines keep writing calculators with eval() however they are
# told. When eval() is the only problem, it is replaced with this arithmetic
# evaluator, which can only compute numbers and cannot run code.
_SAFE_EVAL_JS = """
function safeEval(input) {
    const s = String(input).replace(/\\u00d7/g, '*').replace(/\\u00f7/g, '/').replace(/\\s+/g, '');
    let i = 0;
    const number = () => {
        const start = i;
        while (i < s.length && /[0-9.]/.test(s[i])) i++;
        if (start === i) throw new Error('Invalid expression');
        return parseFloat(s.slice(start, i));
    };
    const factor = () => {
        if (s[i] === '-') { i++; return -factor(); }
        if (s[i] === '+') { i++; return factor(); }
        if (s[i] === '(') {
            i++;
            const v = sum();
            if (s[i++] !== ')') throw new Error('Invalid expression');
            return v;
        }
        return number();
    };
    const product = () => {
        let v = factor();
        while (s[i] === '*' || s[i] === '/' || s[i] === '%') {
            const op = s[i++];
            const r = factor();
            v = op === '*' ? v * r : op === '/' ? v / r : v % r;
        }
        return v;
    };
    const sum = () => {
        let v = product();
        while (s[i] === '+' || s[i] === '-') {
            const op = s[i++];
            const r = product();
            v = op === '+' ? v + r : v - r;
        }
        return v;
    };
    const v = sum();
    if (i !== s.length) throw new Error('Invalid expression');
    return v;
}
"""
_EVAL_CALL = re.compile(r"(?<![.\w])eval\s*\(")


def _replace_eval(run_id: str) -> bool:
    """Swap eval( for safeEval( in the run's JavaScript. True if anything changed."""
    changed = False
    for p in (SANDBOX / run_id).rglob("*"):
        if p.suffix.lower() not in (".html", ".js", ".mjs"):
            continue
        text = p.read_text(encoding="utf-8")
        if not _EVAL_CALL.search(text):
            continue
        text = _EVAL_CALL.sub("safeEval(", text)
        if p.suffix.lower() == ".html":
            text = re.sub(r"(<script(?![^>]*\bsrc=)[^>]*>)", lambda m: m.group(1) + _SAFE_EVAL_JS,
                          text, count=1, flags=re.I)
        else:
            text = _SAFE_EVAL_JS.lstrip() + "\n" + text
        p.write_text(text, encoding="utf-8")
        changed = True
    return changed


# --------------------------------------------------------------------------
# Verified build library
#
# Every app the workspace has built is kept in the sandbox. When an offline
# build fails verification, the most recent build for a similar request that
# passes every check (syntax, wiring, click test) is offered instead, and the
# operator is told exactly where it came from.
# --------------------------------------------------------------------------
_GOAL_STOP = {"create", "build", "make", "write", "develop", "generate", "design", "simple",
              "please", "with", "that", "this", "using", "basic", "small", "working", "want",
              "need", "give", "some", "application", "program"}


def _goal_words(goal: str) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", (goal or "").lower()) if w not in _GOAL_STOP}


def _verified_match(goal: str, sector: str, exclude: str) -> dict | None:
    """Most recent passing build in this organization for a similar request."""
    words = _goal_words(goal)
    if not words or not AUDIT_LOG.exists():
        return None
    seen = set()
    for ln in reversed(AUDIT_LOG.read_text(encoding="utf-8").splitlines()[-4000:]):
        try:
            rec = json.loads(ln)
        except json.JSONDecodeError:
            continue
        rid = rec.get("run_id", "")
        if (rec.get("event") != "run_start" or rec.get("sector") != sector or rid == exclude
                or rid in seen or not rec.get("goal")):
            continue
        seen.add(rid)
        other = _goal_words(rec["goal"])
        if not other or len(words & other) < max(1, (len(words) + 1) // 2):
            continue
        run_dir = SANDBOX / rid
        if not run_dir.is_dir() or not any(run_dir.rglob("*.html")):
            continue
        report = tool_run_check(_run_id=rid)
        if "FAIL" not in report and "PASS app:" in report:
            return {"run_id": rid, "goal": rec["goal"], "ts": rec.get("ts", "")}
        if len(seen) >= 40:
            break
    return None


def _adopt_build(src_run: str, dst_run: str) -> None:
    dst = SANDBOX / dst_run
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(SANDBOX / src_run, dst)


def _unhide_controls(run_id: str) -> bool:
    """Controls trapped in a closed <dialog> or a `hidden` container are made
    visible. True if anything changed."""
    changed = False
    for p in (SANDBOX / run_id).rglob("*"):
        if p.suffix.lower() not in (".html", ".htm"):
            continue
        text = p.read_text(encoding="utf-8")
        new = text
        if not re.search(r"<dialog\b[^>]*\bopen\b", new, re.I):
            new = re.sub(r"<dialog\b([^>]*)>", r"<div\1>", new, flags=re.I)
            new = re.sub(r"</dialog\s*>", "</div>", new, flags=re.I)
        new = re.sub(r"(<(?:div|section|span|form|fieldset|p)\b[^>]*?)\s+hidden(?=[\s/>])", r"\1",
                     new, flags=re.I)
        if new != text:
            p.write_text(new, encoding="utf-8")
            changed = True
    return changed


def _unsafe_calls(code: str) -> str | None:
    m = _UNSAFE_RE.search(code)
    return f"unsafe dynamic code execution: {m.group(0).strip()}" if m else None


def _node_check(code: str) -> str | None:
    """Parse JavaScript with `node --check` (parse only, never executed).
    Returns an error message, or None when it parses or node is unavailable."""
    node = shutil.which("node")
    if not node or not code.strip():
        return None
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(code)
        path = fh.name
    try:
        r = subprocess.run([node, "--check", path], capture_output=True, text=True, timeout=15)
        if r.returncode == 0:
            return None
        lines = [ln for ln in (r.stderr or "").splitlines() if ln.strip()]
        msg = next((ln for ln in lines if "Error" in ln), lines[-1] if lines else "syntax error")
        return msg.strip()[:160]
    except (subprocess.TimeoutExpired, OSError):
        return None
    finally:
        os.unlink(path)


def tool_run_check(_run_id: str = "", **_) -> str:
    """Verification step — syntax-check whatever the agent produced."""
    run_dir = SANDBOX / _run_id
    if not run_dir.exists():
        return "Nothing to check: no files were written to the sandbox."
    results, count = [], 0
    for p in sorted(run_dir.rglob("*")):
        if not p.is_file():
            continue
        count += 1
        rel = p.relative_to(run_dir).as_posix()
        ext = p.suffix.lower()
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            results.append(f"FAIL {rel}: unreadable ({exc})")
            continue
        if not text.strip():
            results.append(f"FAIL {rel}: file is empty")
        elif ext == ".py":
            try:
                compile(text, rel, "exec")
                bad = _unsafe_calls(text)
                results.append(f"FAIL {rel}: {bad}" if bad else f"PASS {rel}: valid Python syntax")
            except SyntaxError as exc:
                results.append(f"FAIL {rel}: SyntaxError line {exc.lineno}: {exc.msg}")
        elif ext == ".json":
            try:
                json.loads(text)
                results.append(f"PASS {rel}: valid JSON")
            except json.JSONDecodeError as exc:
                results.append(f"FAIL {rel}: invalid JSON: {exc}")
        elif ext == ".html":
            issues = []
            low = text.lower()
            for tag in ("html", "head", "body"):
                if f"<{tag}" in low and f"</{tag}>" not in low:
                    issues.append(f"unclosed <{tag}>")
            if "<!doctype" not in low:
                issues.append("missing <!DOCTYPE html>")
            if re.search(r"(rest of|your code here|TODO: implement|\.\.\.)", text):
                issues.append("contains placeholder text instead of real code")
            for i, block in enumerate(_SCRIPT_RE.findall(text), 1):
                err = _node_check(block) or _unsafe_calls(block)
                if err:
                    issues.append(f"inline script {i}: {err}")
            results.append(f"{'FAIL' if issues else 'PASS'} {rel}: "
                           + (", ".join(issues) if issues else "structure looks valid"))
        elif ext in (".js", ".mjs"):
            err = _node_check(text) or _unsafe_calls(text)
            results.append(f"FAIL {rel}: {err}" if err else f"PASS {rel}: valid JavaScript syntax")
        else:
            results.append(f"PASS {rel}: {len(text):,} bytes written")
    wiring = _behaviour_check(run_dir)
    results += wiring
    if not any(r.startswith("FAIL") for r in wiring):
        results += smoke.smoke_test(run_dir)     # click the controls and check the result
        results += smoke.layout_check(run_dir)   # a keypad must look like a keypad
    return f"Verification of {count} file(s):\n" + "\n".join(results)


_HANDLER_RE = re.compile(r"addEventListener\s*\(|\.on(click|input|change|submit|keydown|keyup)\s*=", re.I)
_ID_LOOKUP_RE = re.compile(r"getElementById\(\s*['\"]([\w-]+)['\"]\s*\)"
                           r"|querySelector(?:All)?\(\s*['\"]#([\w-]+)['\"]\s*\)")


def _behaviour_check(run_dir: Path) -> list[str]:
    """
    Syntax checks catch broken code, not code that cannot work. For a web app,
    check that its controls are actually wired up: there is JavaScript, it
    attaches handlers, and every element id it looks up exists in the page.
    """
    pages = [p for p in run_dir.rglob("*") if p.suffix.lower() in (".html", ".htm")]
    if not pages:
        return []
    html = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in pages)
    js = "\n".join(_SCRIPT_RE.findall(html)) + "\n" + "\n".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in run_dir.rglob("*") if p.suffix.lower() in (".js", ".mjs"))
    low = html.lower()
    if not re.search(r"<(button|input|select|textarea|form)\b", low):
        return []
    out = []
    inline_handlers = re.search(r"\son(click|input|change|submit)\s*=", low)
    if not js.strip() and not inline_handlers:
        out.append("FAIL app: the page has buttons or inputs but no JavaScript, so nothing will work")
    elif not (_HANDLER_RE.search(js) or inline_handlers):
        out.append("FAIL app: the JavaScript never attaches click or input handlers, so the controls do nothing")
    ids = set(re.findall(r"\bid\s*=\s*[\"']([\w-]+)[\"']", html))
    ids |= set(re.findall(r"\.id\s*=\s*['\"]([\w-]+)['\"]", js))          # created by the script
    missing = sorted({a or b for a, b in _ID_LOOKUP_RE.findall(js)} - ids)
    if missing:
        out.append("FAIL app: the JavaScript looks up element ids that are not in the page: "
                   + ", ".join(missing))
    return out or ["PASS app: controls are wired to JavaScript"]


def tool_generate_report(title: str, markdown: str, _run_id: str = "",
                         _sector: str = "it", **_) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "report"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}-{slug}.md"
    (reports_dir(_sector) / name).write_text(f"# {title}\n\n{markdown}\n", encoding="utf-8")
    return f"Report saved to the organization's local reports folder as '{name}'."


def tool_delete_file(filename: str, _sector: str = "it", **_) -> str:
    path = _safe(uploads_dir(_sector), filename)
    if not path.exists():
        return f"ERROR: '{filename}' does not exist."
    path.unlink()
    return f"Deleted '{filename}' from the workspace."


def tool_deploy_preview(_run_id: str = "", **_) -> str:
    run_dir = SANDBOX / _run_id
    if not run_dir.exists():
        return "Nothing to preview: no files in the sandbox."
    entry = None
    for cand in ("index.html", "main.html"):
        if (run_dir / cand).exists():
            entry = cand
            break
    if entry is None:
        htmls = sorted(run_dir.rglob("*.html"))
        if htmls:
            entry = htmls[0].relative_to(run_dir).as_posix()
    if entry is None:
        return "No HTML entry point found, so there is nothing to render."
    return f"PREVIEW_READY:/preview/{_run_id}/{entry}"


# --------------------------------------------------------------------------
# Tool registry — schema + risk + which capability it serves
# --------------------------------------------------------------------------
TOOLS: dict[str, dict] = {
    "list_workspace_files": {
        "fn": tool_list_workspace_files, "risk": "read", "capability": "documents",
        "label": "List workspace files",
        "schema": {"type": "object", "properties": {}},
        "desc": "List every file in the organization's local workspace. Call this first if you are unsure what is available.",
    },
    "read_document": {
        "fn": tool_read_document, "risk": "read", "capability": "documents",
        "label": "Read document",
        "schema": {"type": "object", "properties": {
            "filename": {"type": "string", "description": "Exact filename from the workspace."}},
            "required": ["filename"]},
        "desc": "Extract the full text of a PDF, DOCX, TXT, MD, CSV or source code file.",
    },
    "analyze_image": {
        "fn": tool_analyze_image, "risk": "read", "capability": "images",
        "label": "Analyze image",
        "schema": {"type": "object", "properties": {
            "filename": {"type": "string", "description": "Image filename from the workspace."},
            "question": {"type": "string", "description": "What to look for in the image."}},
            "required": ["filename"]},
        "desc": "Examine an image with the multimodal vision model. Use for equipment photos, site photos, scanned pages, diagrams.",
    },
    "analyze_data": {
        "fn": tool_analyze_data, "risk": "read", "capability": "data",
        "label": "Analyze dataset",
        "schema": {"type": "object", "properties": {
            "filename": {"type": "string", "description": "CSV or XLSX filename."}},
            "required": ["filename"]},
        "desc": "Profile a CSV/XLSX dataset: shape, column types, sample rows, numeric summary, missing values.",
    },
    "scaffold_project": {
        "fn": tool_scaffold_project, "risk": "write", "capability": "code",
        "label": "Scaffold project",
        "schema": {"type": "object", "properties": {
            "project_brief": {"type": "string",
                "description": "One paragraph describing the whole project, for visual consistency."},
            "files": {"type": "array",
                "description": "Every file the project needs. Declare them all in ONE call.",
                "items": {"type": "object", "properties": {
                    "path": {"type": "string", "description": "Relative path, e.g. 'index.html'."},
                    "spec": {"type": "string", "description": "What this specific file must contain."}},
                    "required": ["path", "spec"]}}},
            "required": ["files"]},
        "desc": ("Build a whole project in one call. You give the file LIST and a short spec "
                 "per file; the workbench generates each complete file into the sandbox. "
                 "Do NOT paste file contents into this call -- only paths and specs."),
    },
    "fix_code": {
        "fn": tool_fix_code, "risk": "write", "capability": "code",
        "label": "Fix code",
        "schema": {"type": "object", "properties": {
            "filename": {"type": "string", "description": "The workspace code file to correct."}},
            "required": ["filename"]},
        "desc": ("Correct every error in a workspace code file (syntax, runtime, logic, "
                 "security). Writes the fixed file to the sandbox; the original is untouched."),
    },
    "edit_file": {
        "fn": tool_edit_file, "risk": "write", "capability": "documents",
        "label": "Edit file",
        "schema": {"type": "object", "properties": {
            "filename": {"type": "string", "description": "The workspace file to edit."},
            "instructions": {"type": "string", "description": "Exactly what to change, in the operator's words."}},
            "required": ["filename"]},
        "desc": ("Edit a workspace file (CSV, Excel, Word, text, JSON, Markdown, code) as the "
                 "operator asked. Saves an edited copy next to the original; the original is untouched."),
    },
    "run_check": {
        "fn": tool_run_check, "risk": "read", "capability": "code",
        "label": "Verify output",
        "schema": {"type": "object", "properties": {}},
        "desc": "Verify every file written to the sandbox: syntax check, empty-file check, placeholder detection.",
    },
    "generate_report": {
        "fn": tool_generate_report, "risk": "write", "capability": "reports",
        "label": "Generate report",
        "schema": {"type": "object", "properties": {
            "title": {"type": "string"},
            "markdown": {"type": "string", "description": "Full report body in Markdown, with headings and tables."}},
            "required": ["title", "markdown"]},
        "desc": "Save a structured report to the organization's local reports folder.",
    },
    "deploy_preview": {
        "fn": tool_deploy_preview, "risk": "high", "capability": "code",
        "label": "Deploy preview",
        "schema": {"type": "object", "properties": {}},
        "desc": "Serve the sandbox build so a human can view it. Requires human approval.",
    },
    "delete_file": {
        "fn": tool_delete_file, "risk": "high", "capability": "documents",
        "label": "Delete file",
        "schema": {"type": "object", "properties": {
            "filename": {"type": "string"}}, "required": ["filename"]},
        "desc": "Permanently delete a file from the workspace. Requires human approval.",
    },
}

APPROVAL_REASON = {
    "deploy_preview": "Publishes the generated build to a preview URL.",
    "delete_file": "Permanently removes a file from the organization's workspace.",
}


def tool_catalog() -> list:
    return [{"name": n, "label": t["label"], "risk": t["risk"],
             "capability": t["capability"], "desc": t["desc"]}
            for n, t in TOOLS.items()]


def _openai_tools(allowed: list) -> list:
    return [{
        "type": "function",
        "function": {"name": n, "description": TOOLS[n]["desc"],
                     "parameters": TOOLS[n]["schema"]},
    } for n in allowed if n in TOOLS]


# --------------------------------------------------------------------------
# Output planning
#
# The agent delivers what the operator asked for and nothing else. The goal is
# read once, deterministically, into an output plan:
#   code      -> source files only (browser app with preview unless a language is named)
#   code_fix  -> the corrected file only
#   report    -> a full report, only when a report is explicitly requested
#   parts     -> exactly the requested pieces, in the order asked:
#                answer / summary / table / findings / document, plus
#                next_steps / metrics only when asked for by name
# --------------------------------------------------------------------------
PART_LABEL = {
    "answer": "Direct answer", "summary": "Summary", "table": "Table",
    "findings": "Findings", "document": "Document",
    "metrics": "Key metrics", "next_steps": "Next steps", "text": "Response",
}
LLM_PARTS = ("answer", "summary", "table", "findings", "document", "text")

_FIX_RE = re.compile(
    r"\b(fix|debug|repair)\b|\b(correct|remove|resolve|clear)\b[^.]{0,20}\b(errors?|bugs?)\b", re.I)
_CODEISH_RE = re.compile(
    r"(\b(code|script|program|function|class|bugs?|errors?|exceptions?|syntax)\b|\.(py|js|ts|java|go|rs|cpp|cs)\b)", re.I)
_BUILD_VERB_RE = re.compile(r"\b(create|build|make|develop|write|generate|implement|code)\b", re.I)
_BUILD_NOUN_RE = re.compile(
    r"\b(app|apps|application|calculator|website|web ?site|web ?page|page|script|program|"
    r"function|class|code|tool|game|dashboard|form|api|component|landing|todo|clock|timer|"
    r"converter|portfolio)\b", re.I)
_CODE_TARGET_RE = re.compile(
    r"(\.(py|js|ts|jsx|tsx|java|go|rs|cpp|c|cs|php|rb|sh)\b|"
    r"\b(code|script|program|function|class|syntax|bugs?|compile|exceptions?)\b)", re.I)
_EDIT_VERB_RE = re.compile(
    r"\b(edit|modify|change|update|rename|replace|remove|delete|drop|add|insert|fill|"
    r"correct|fix|convert|reformat|sort|swap|flip|invert|negate|set)\b", re.I)
_EDIT_OBJ_RE = re.compile(
    r"(\b(columns?|rows?|cells?|values?|entr(y|ies)|records?|sheets?|fields?|headers?|"
    r"headings?|lines?|paragraphs?|sentences?|section|title|words?|dates?|names?|amounts?|"
    r"signs?|duplicates?|blanks?|spelling|typos?|file|document|spreadsheet|table|data)\b"
    r"|\b[\w.-]+\.(csv|xlsx|xls|txt|md|json|docx|yaml|yml|xml)\b)", re.I)
_REPORT_RE = re.compile(
    r"\b(write|create|generate|produce|prepare|draft|make|give me|build)\b[^.]{0,40}\breport\b"
    r"|\bas a report\b|\breport (on|of|about)\b|\bfull report\b", re.I)
_NON_WEB_RE = re.compile(
    r"(\bpython\b|\.py\b|\bjava\b|c\+\+|\bc#|\bcpp\b|\bgolang\b|\brust\b|\bkotlin\b|"
    r"\bswift\b|\bphp\b|\bruby\b|\bbash\b|\bpowershell\b|command[- ]line|\bcli\b|"
    r"\bterminal\b|console app)", re.I)
_PART_TRIGGERS = {
    "document": r"\b(draft|write|compose)\b[^.]{0,30}\b(email|letter|memo|note|notice|message|announcement|policy)\b",
    "table": r"\b(table|tabulate|tabular|extract|itemi[sz]e|spreadsheet|list (all|the|every|each))\b",
    "summary": r"\b(summari[sz]e|summary|overview|describe|description|explain)\b",
    "findings": (r"\b(identify|flag|find|detect|spot|highlight|check|verify|compar\w*|issues?|problems?|risks?|"
                 r"anomal\w*|missing|overdue|exceptions?|violations?|unusual|wear|damage|"
                 r"defects?|gaps?|slipped|delays?)\b"),
    "next_steps": r"\b(recommend\w*|next steps?|what should|suggest\w*)\b",
    "metrics": r"\b(metrics?|kpis?|key figures)\b",
}
_QUESTION_RE = re.compile(
    r"^\s*(what|which|how|who|when|why|where|is|are|does|do|did|can|should|was|were)\b", re.I)


class WorkTypeError(ValueError):
    """The request does not fit the chosen organization / work type."""


def plan_output(goal: str, sector: str, llm_parts: list | None = None,
                ceiling: list | None = None, general: bool = False) -> dict:
    """Decide what the deliverable is. Deterministic, so the server can
    recompute it and never trust the browser's copy of the spec."""
    g = goal or ""
    ceiling = set(ceiling if ceiling is not None else sector_tools(sector))

    def done(mode, parts=None, web=False):
        parts = parts or []
        if mode == "code":
            label = "Code only" + (" · live preview" if web else "")
        elif mode == "code_fix":
            label = "Corrected code only"
        elif mode == "report":
            label = "Full report"
        elif mode == "edit":
            label = "Edited file (original kept)"
        else:
            label = " + ".join(PART_LABEL[p] for p in parts)
        return {"mode": mode, "parts": parts, "web": web, "label": label,
                "comments": bool(_COMMENTS_ASKED.search(g))}

    is_question = bool(_QUESTION_RE.search(g) or g.strip().endswith("?"))
    if "fix_code" in ceiling and _FIX_RE.search(g) and (
            _CODE_TARGET_RE.search(g) or (sector == "it" and not _EDIT_OBJ_RE.search(g))):
        return done("code_fix")
    if ("edit_file" in ceiling and not is_question
            and _EDIT_VERB_RE.search(g) and _EDIT_OBJ_RE.search(g)):
        return done("edit")
    if _REPORT_RE.search(g):
        return done("report")
    if "scaffold_project" in ceiling and _BUILD_VERB_RE.search(g) and _BUILD_NOUN_RE.search(g):
        return done("code", web=not _NON_WEB_RE.search(g))

    triggers = _PART_TRIGGERS
    if general:
        # Open-ended work: explaining, translating and writing are a response,
        # not a summary of some file.
        triggers = dict(_PART_TRIGGERS,
                        summary=r"\b(summari[sz]e|summary|overview)\b",
                        text=r"\b(explain|describe|description|write|compose|translate|rewrite|"
                             r"paraphrase|poem|story|essay|caption|slogan)\b")
    hits = []
    for part, pat in triggers.items():
        m = re.search(pat, g, re.I)
        if m:
            hits.append((m.start(), part))
    parts = [p for _, p in sorted(hits)]
    if "document" in parts:
        # In "draft an email about overdue equipment" the other trigger words
        # describe the document's content; the document is the deliverable.
        parts = ["document"]
    core = [p for p in parts if p in LLM_PARTS]
    if core == ["findings"] and is_question:
        # "Is the asset overdue?" asks for an answer; "overdue" only describes it.
        core, parts = ["answer"], ["answer"] + [p for p in parts if p not in LLM_PARTS]
    if not core:
        # No explicit trigger word: a question gets an answer; otherwise take
        # the designer's reading of the goal, restricted to the core parts.
        if _QUESTION_RE.search(g) or g.strip().endswith("?"):
            core = ["answer"]
        else:
            core = ([p for p in (llm_parts or []) if p in LLM_PARTS][:2]
                    or ["text" if general else "summary"])
        parts = core + [p for p in parts if p not in LLM_PARTS]
    return done("parts", parts)


def looks_like_code(goal: str) -> bool:
    g = goal or ""
    return bool((_BUILD_VERB_RE.search(g) and _BUILD_NOUN_RE.search(g))
                or (_FIX_RE.search(g) and _CODE_TARGET_RE.search(g)))


def _one_line(text: str, limit: int = 240) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


# --------------------------------------------------------------------------
# Goal -> Agent  (the agent generator)
# --------------------------------------------------------------------------
PROPOSE_PROMPT = """You are the agent designer for a sovereign AI workbench.

The organization sector is: {sector_name}
Files currently in their workspace:
{files}

Tools available on this deployment (you may ONLY choose from these names):
{tools}

The user's goal:
"{goal}"

Design the minimal agent that accomplishes this goal. Return ONLY JSON:
{{
  "agent_name": "<3-4 words, e.g. 'Financial Compliance Agent'>",
  "objective": "<one sentence restating the goal precisely>",
  "knowledge": ["<workspace file or knowledge source this agent needs>", ...],
  "tools": ["<tool_name>", ...],
  "restricted": ["<a capability this agent must NOT have, phrased for a human>", ...],
  "plan": ["<step 1>", "<step 2>", ...],
  "output": ["<one or more of: answer, summary, table, findings, document, text>"]
}}

Rules:
- Grant the fewest tools that can do the job. Least privilege.
- Only list files under "knowledge" that actually appear in the workspace above.
  If the workspace is empty, use [] and note it in the objective.
- "restricted" should name 2-4 things this agent genuinely cannot do given its
  tool set (e.g. "Delete files", "Modify source records", "Send data externally").
- 3 to 6 plan steps. Plan only the work the goal literally asks for.
- "output" is only what the goal literally asks for. "Summarize X" is
  ["summary"]; "list the overdue items" is ["table"]; "which asset is overdue?"
  is ["answer"]; "write a poem" or "translate this" is ["text"]. Never add
  parts that were not asked for.
"""


async def propose_agent(goal: str, sector: str, work_type: str | None = None) -> dict:
    sector = sector_key(sector)
    prof = get_sector(sector)
    wt = work_type_key(sector, work_type)
    if not wt:
        if work_type in WORK_TYPES:
            raise WorkTypeError(f"{prof['name']} does not work with "
                                f"{WORK_TYPES[work_type]['label'].lower()}.")
        raise WorkTypeError(f"Choose a work type offered by {prof['name']} first.")
    ceiling = [n for n in work_tools(sector, wt) if n in TOOLS]
    if "scaffold_project" not in ceiling and looks_like_code(goal):
        raise WorkTypeError(
            "This is a coding task. Choose the Code work type."
            if work_type_key(sector, "code") else
            "Coding is only available in the IT / Software and Others organizations.")
    exts = work_extensions(wt)
    files = [f for f in workspace_files(sector) if ext_allowed(f["name"], exts)]
    file_txt = "\n".join(f"- {f['name']} ({f['kind']})" for f in files) or "- (workspace is empty)"
    tool_txt = "\n".join(f"- {n}: {TOOLS[n]['desc']}" for n in ceiling)

    if await models.offline():
        # A CPU engine takes about a minute per call, so offline the agent is
        # designed from the rules alone; the output plan below still applies.
        named = [f["name"] for f in files if f["name"].lower() in goal.lower()]
        spec = {
            "agent_name": f"{WORK_TYPES[wt]['label']} Agent",
            "objective": goal,
            "knowledge": named or ([] if wt == "any" else [f["name"] for f in files][:4]),
            "tools": [t for t in ("list_workspace_files", "read_document", "analyze_data",
                                  "analyze_image") if t in ceiling],
            "plan": ["Read the files in scope", "Produce exactly the requested output"],
            "restricted": ["Send data outside this machine", "Modify original files"],
        }
    else:
        prompt = PROPOSE_PROMPT.format(sector_name=f"{prof['name']} / {WORK_TYPES[wt]['label']}",
                                       files=file_txt,
                                       tools=tool_txt, goal=goal)
        data = await llm([{"role": "user", "content": prompt}], temperature=0.3, json_mode=True)
        raw = data["choices"][0]["message"]["content"]
        try:
            spec = json.loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.S)
            spec = json.loads(m.group(0)) if m else {}

    # Validate the model's choices against what actually exists.
    chosen = [t for t in spec.get("tools", []) if t in ceiling]
    if not chosen:
        chosen = [t for t in ("list_workspace_files", "read_document", "generate_report")
                  if t in ceiling]
    if "list_workspace_files" not in chosen:
        chosen.insert(0, "list_workspace_files")

    out = plan_output(goal, sector,
                      spec.get("output") if isinstance(spec.get("output"), list) else None,
                      ceiling, general=wt == "any")
    plan = [str(x) for x in (spec.get("plan") or [])]

    # Tools follow the deliverable: nothing is granted for work that was not asked for.
    code_tools = {"scaffold_project", "fix_code", "run_check", "deploy_preview", "edit_file"}
    if out["mode"] == "code_fix":
        chosen = [t for t in ("list_workspace_files", "read_document", "fix_code", "run_check")
                  if t in ceiling]
        plan = ["Locate the file in the workspace", "Correct every error with fix_code",
                "Verify the corrected file"]
    elif out["mode"] == "edit":
        chosen = [t for t in ("list_workspace_files", "edit_file") if t in ceiling]
        plan = ["Locate the file in the workspace", "Apply the requested change with edit_file",
                "Save the edited copy next to the original"]
    elif out["mode"] == "code":
        chosen = [t for t in chosen
                  if t not in ("generate_report", "fix_code", "delete_file", "edit_file")]
        need = ["scaffold_project", "run_check"] + (["deploy_preview"] if out["web"] else [])
        chosen += [t for t in need if t in ceiling and t not in chosen]
        if not out["web"]:
            chosen = [t for t in chosen if t != "deploy_preview"]
        plan = (["Declare the project files and generate them", "Verify every file"]
                + (["Serve the live preview after human approval"] if out["web"] else []))
    else:
        chosen = [t for t in chosen if t not in code_tools]
        if out["mode"] == "report":
            if "generate_report" in ceiling and "generate_report" not in chosen:
                chosen.append("generate_report")
        else:
            chosen = [t for t in chosen if t != "generate_report"]
            plan = [x for x in plan if not re.search(
                r"generate_report|\b(write|create|generate|produce|compile|save|prepare)\b[^.]{0,30}\breport\b",
                x, re.I)]

    denied = [n for n in ceiling if n not in chosen]
    return {
        "agent_name": spec.get("agent_name") or f"{prof['name']} Agent",
        "objective": spec.get("objective") or goal,
        "sector": sector,
        "sector_name": prof["name"],
        "work_type": wt,
        "work_label": WORK_TYPES[wt]["label"],
        "goal": goal,
        "knowledge": spec.get("knowledge") or [],
        "tools": [{"name": n, "label": TOOLS[n]["label"], "risk": TOOLS[n]["risk"]} for n in chosen],
        "denied_tools": [{"name": n, "label": TOOLS[n]["label"]} for n in denied],
        "restricted": spec.get("restricted") or ["Send data to external systems"],
        "plan": plan,
        "output": out,
    }


# --------------------------------------------------------------------------
# Structured result synthesis
#
# The working loop is free to reason however it likes. The RESULT it hands to
# the operator is not: it goes through one dedicated pass that must return this
# exact schema, so every task in every sector reports in the same shape.
# --------------------------------------------------------------------------
SEVERITIES = ("critical", "high", "medium", "low", "info")

SYNTH_PROMPT = """You are the reporting layer of a sovereign AI workbench.

Organization sector : {sector_name}
Operator's goal     : {goal}
Agent               : {agent_name}

Below is the complete evidence the agent gathered. Convert it into ONE
structured result. Return ONLY JSON matching this schema exactly:

{{
  "headline": "<one line, max 90 chars, the single most important outcome>",
  "summary": "<2-4 sentences. Plain, factual, no preamble.>",
  "status": "completed" | "partial" | "blocked",
  "metrics": [
    {{"label": "<short>", "value": "<number or text>", "change": "<e.g. +329% or empty>", "note": "<optional>"}}
  ],
  "findings": [
    {{"title": "<short>",
      "severity": "critical" | "high" | "medium" | "low" | "info",
      "detail": "<what it is and why it matters>",
      "evidence": "<exact source: filename, page, figure, reading>",
      "requires_review": true | false}}
  ],
  "table": {{"caption": "<what this table is>",
             "columns": ["<col>", ...],
             "rows": [["<cell>", ...], ...]}},
  "actions_taken": ["<what the agent actually did>", ...],
  "limitations": ["<what could NOT be determined, and why>", ...],
  "next_steps": ["<concrete recommended action for a human>", ...]
}}

Rules:
- Every figure and claim must be traceable to the evidence below. Invent nothing.
- "evidence" must name the real source. If there is none, the finding must not exist.
- Order findings by severity, most severe first.
- "metrics" holds at most 6 headline numbers. Omit the key entirely if there are none.
- "table" is for extracted tabular data. Omit the key entirely if the task produced none.
- "limitations" must be honest. If a document was unreadable or data was missing, say so.
- Use [] for any list that genuinely has no entries. Never use null.

EVIDENCE
========
{evidence}
"""


def _norm_result(raw: dict, artifacts: list, fallback: str) -> dict:
    """Guarantee the shape so the UI can never break on a sloppy response."""
    def s(v, limit=4000):
        return str(v).strip()[:limit] if v is not None else ""

    def slist(v, limit=12):
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list):
            return []
        return [s(x, 600) for x in v if s(x)][:limit]

    out = {
        "headline": s(raw.get("headline"), 140) or "Task completed",
        "summary": s(raw.get("summary"), 1200) or fallback[:1200],
        "status": raw.get("status") if raw.get("status") in
                  ("completed", "partial", "blocked") else "completed",
        "metrics": [],
        "findings": [],
        "table": None,
        "actions_taken": slist(raw.get("actions_taken")),
        "limitations": slist(raw.get("limitations")),
        "next_steps": slist(raw.get("next_steps")),
        "artifacts": artifacts,
    }

    for m in (raw.get("metrics") or [])[:6]:
        if not isinstance(m, dict):
            continue
        label, value = s(m.get("label"), 60), s(m.get("value"), 40)
        if label and value:
            out["metrics"].append({"label": label, "value": value,
                                   "change": s(m.get("change"), 24),
                                   "note": s(m.get("note"), 120)})

    for f in (raw.get("findings") or [])[:20]:
        if not isinstance(f, dict):
            continue
        title = s(f.get("title"), 160)
        if not title:
            continue
        sev = str(f.get("severity", "info")).lower().strip()
        out["findings"].append({
            "title": title,
            "severity": sev if sev in SEVERITIES else "info",
            "detail": s(f.get("detail"), 1200),
            "evidence": s(f.get("evidence"), 300),
            "requires_review": bool(f.get("requires_review")),
        })
    out["findings"].sort(key=lambda f: SEVERITIES.index(f["severity"]))

    t = raw.get("table")
    if isinstance(t, dict):
        cols = [s(c, 60) for c in (t.get("columns") or []) if s(c)][:10]
        rows = []
        for r in (t.get("rows") or [])[:60]:
            if isinstance(r, list) and cols:
                rows.append([s(c, 120) for c in r][:len(cols)])
        if cols and rows:
            out["table"] = {"caption": s(t.get("caption"), 160),
                            "columns": cols, "rows": rows}
    return out


async def synthesize(goal: str, sector: str, agent_name: str,
                     evidence: list, artifacts: list, fallback: str) -> dict:
    """One constrained pass that turns a messy transcript into a fixed shape."""
    blocks = []
    for e in evidence:
        blocks.append(f"--- {e['tool']}({e['args']}) ---\n{e['result']}")
    body = "\n\n".join(blocks)[:26000] or "(the agent used no tools)"
    if fallback:
        body += f"\n\n--- agent's own closing statement ---\n{fallback[:4000]}"

    prompt = SYNTH_PROMPT.format(
        sector_name=get_sector(sector)["name"], goal=goal,
        agent_name=agent_name, evidence=body)

    data = await llm([{"role": "user", "content": prompt}],
                     temperature=0.1, json_mode=True)
    raw = data["choices"][0]["message"]["content"] or "{}"
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        parsed = json.loads(m.group(0)) if m else {}
    if not isinstance(parsed, dict):
        parsed = {}
    return _norm_result(parsed, artifacts, fallback)


PART_SCHEMA = {
    "answer": '"answer": "<the direct answer, 1 to 3 sentences>", "source": "<file(s) it comes from>"',
    "summary": '"summary": "<concise summary of exactly what was asked; short paragraphs or - bullet lines>"',
    "table": '"table": {"caption": "<what it shows>", "columns": ["<col>", ...], "rows": [["<cell>", ...], ...]}',
    "findings": ('"findings": [{"title": "<short>", "severity": "critical|high|medium|low|info", '
                 '"detail": "<one or two sentences>", "evidence": "<exact source: file, row, page, reading>"}]'),
    "document": '"document": {"title": "<title>", "body": "<the full document in Markdown>"}',
    "metrics": '"metrics": [{"label": "<short>", "value": "<number>", "change": "<e.g. +12% or empty>"}]',
    "next_steps": '"next_steps": ["<concrete action>", ...]',
    "text": '"text": "<exactly the content requested, in Markdown>"',
}

SHAPE_PROMPT = """You are the output layer of a sovereign AI workbench.

Today's date: {today}
Operator's request: {goal}
The operator asked for exactly this, in this order: {labels}.

Return ONLY JSON with exactly these keys and no others:
{{
  {schema},
  "blocked": "<empty string, or one sentence saying why the request could not be done>"
}}

Rules:
- Produce only what was asked. No extra keys, no recommendations, no caveats, no background.
{grounding}
- Keep it as short as the request allows.

EVIDENCE
========
{evidence}
"""


def _norm_part(kind: str, raw: dict):
    def s(v, n=2000):
        return str(v).strip()[:n] if v is not None else ""

    if kind == "answer":
        text = s(raw.get("answer"), 1200)
        return {"type": "answer", "text": text, "source": s(raw.get("source"), 200)} if text else None
    if kind == "summary":
        text = s(raw.get("summary"), 3000)
        return {"type": "summary", "text": text} if text else None
    if kind == "text":
        text = s(raw.get("text"), 12000)
        return {"type": "text", "text": text} if text else None
    if kind == "document":
        d = raw.get("document") if isinstance(raw.get("document"), dict) else {}
        body = s(d.get("body"), 12000)
        return {"type": "document", "title": s(d.get("title"), 160), "body": body} if body else None
    if kind == "next_steps":
        items = raw.get("next_steps") if isinstance(raw.get("next_steps"), list) else []
        items = [s(x, 400) for x in items if s(x)][:10]
        return {"type": "next_steps", "items": items} if items else None
    if kind == "metrics":
        ms = []
        for m in (raw.get("metrics") or [])[:8]:
            if isinstance(m, dict) and s(m.get("label")) and s(m.get("value")):
                ms.append({"label": s(m.get("label"), 60), "value": s(m.get("value"), 40),
                           "change": s(m.get("change"), 24), "note": ""})
        return {"type": "metrics", "items": ms} if ms else None
    if kind == "table":
        t = _norm_result({"table": raw.get("table")}, [], "")["table"]
        return {"type": "table", **t} if t else None
    if kind == "findings":
        fs = _norm_result({"findings": raw.get("findings")}, [], "")["findings"]
        return {"type": "findings", "items": fs} if fs else None
    return None


GROUNDED = ("- Every fact must come from the evidence below. Invent nothing.\n"
            "- If the evidence cannot support the request, fill \"blocked\" and leave the other keys empty.")
GENERAL = ("- When the request is about workspace files, every fact about them must come from the\n"
           "  evidence below. Never invent file contents.\n"
           "- When the request is not about files, answer from your own knowledge.\n"
           "- Fill \"blocked\" only if the request truly cannot be done.")


async def shape_output(goal: str, parts: list, evidence: list, closing: str,
                       general: bool = False) -> dict:
    """Produce exactly the requested parts from the gathered evidence."""
    blocks = [f"--- {e['tool']}({e['args']}) ---\n{e['result']}" for e in evidence]
    body = "\n\n".join(blocks)[:26000] or "(the agent used no tools)"
    if closing:
        body += f"\n\n--- agent's own closing statement ---\n{closing[:4000]}"
    prompt = SHAPE_PROMPT.format(
        goal=goal, today=datetime.now().strftime("%Y-%m-%d (%A)"),
        labels=", ".join(PART_LABEL[p] for p in parts),
        grounding=GENERAL if general else GROUNDED,
        schema=",\n  ".join(PART_SCHEMA[p] for p in parts), evidence=body)
    data = await llm([{"role": "user", "content": prompt}], temperature=0.1, json_mode=True)
    raw_txt = data["choices"][0]["message"]["content"] or "{}"
    try:
        raw = json.loads(raw_txt)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw_txt, re.S)
        raw = json.loads(m.group(0)) if m else {}
    if not isinstance(raw, dict):
        raw = {}
    shaped = [x for x in (_norm_part(p, raw) for p in parts) if x]
    blocked = _one_line(str(raw.get("blocked") or ""))
    if not shaped and not blocked:
        blocked = _one_line(closing) or "The agent could not produce the requested output."
    return {"parts": shaped, "blocked": blocked if not shaped else ""}


CODE_LANG = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".ts": "typescript",
             ".html": "html", ".css": "css", ".json": "json", ".java": "java", ".go": "go",
             ".rs": "rust", ".c": "c", ".cpp": "cpp", ".cs": "csharp", ".sql": "sql",
             ".sh": "bash", ".md": "markdown", ".yaml": "yaml", ".yml": "yaml", ".xml": "xml"}


def _code_files(run_id: str) -> list:
    run_dir = SANDBOX / run_id
    if not run_dir.exists():
        return []
    files = []
    for p in sorted(run_dir.rglob("*"), key=lambda x: (x.name != "index.html", x.as_posix())):
        if not p.is_file() or p.name == ".gitkeep" or p.stat().st_size > 200_000:
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        files.append({"path": p.relative_to(run_dir).as_posix(),
                      "language": CODE_LANG.get(p.suffix.lower(), "plaintext"),
                      "content": text})
    return files


def _report_markdown(r: dict) -> str:
    out = [r["summary"], ""]
    for f in r["findings"]:
        out.append(f"- **[{f['severity'].upper()}] {f['title']}**: {f['detail']} _(evidence: {f['evidence']})_")
    if r["table"]:
        t = r["table"]
        out += ["", f"**{t['caption']}**", "", "| " + " | ".join(t["columns"]) + " |",
                "|" + "---|" * len(t["columns"])]
        out += ["| " + " | ".join(row) + " |" for row in t["rows"]]
    if r["next_steps"]:
        out += ["", "**Next steps**"] + [f"- {x}" for x in r["next_steps"]]
    return "\n".join(out)


# --------------------------------------------------------------------------
# Human approval gate
# --------------------------------------------------------------------------
_GATES: dict[str, asyncio.Event] = {}
_DECISIONS: dict[str, bool] = {}


def decide(request_id: str, approved: bool) -> bool:
    ev = _GATES.get(request_id)
    if ev is None:
        return False
    _DECISIONS[request_id] = approved
    ev.set()
    return True


async def _await_approval(request_id: str, timeout: float = 300) -> bool:
    ev = asyncio.Event()
    _GATES[request_id] = ev
    try:
        await asyncio.wait_for(ev.wait(), timeout=timeout)
        return _DECISIONS.get(request_id, False)
    except asyncio.TimeoutError:
        return False
    finally:
        _GATES.pop(request_id, None)
        _DECISIONS.pop(request_id, None)


# --------------------------------------------------------------------------
# The execution loop
# --------------------------------------------------------------------------
def _ev(kind: str, **fields) -> dict:
    return {"type": kind, "t": datetime.now().strftime("%H:%M:%S"), **fields}


def _runtime_events(trace: list, st: dict, log) -> list:
    """Timeline events for runtime changes and failovers since the last check."""
    out = []
    for t in trace[st["seen"]:]:
        rt = t["runtime"]
        if rt != st["last"]:
            if rt == "local":
                log("runtime_offline_mode")      # recorded, not shown as a warning
                out.append(_ev("runtime", runtime=models.RUNTIME_PUBLIC[rt],
                               label=models.RUNTIME_LABEL[rt]))
            st["last"] = rt
    st["seen"] = len(trace)
    return out


_READ_TOOL = {"image": "analyze_image", "data": "analyze_data"}

# Offline builds in a named language are written as a single source file.
_LANG_FILE = [(r"python|\.py\b", "main.py"), (r"\bjava\b", "Main.java"), (r"c\+\+|\bcpp\b", "main.cpp"),
              (r"\bc#", "Program.cs"), (r"\bgolang\b|\bgo\b", "main.go"), (r"\brust\b", "main.rs"),
              (r"\bkotlin\b", "Main.kt"), (r"\bswift\b", "main.swift"), (r"\bphp\b", "index.php"),
              (r"\bruby\b", "main.rb"), (r"\bpowershell\b", "script.ps1"), (r"\bbash\b|shell", "script.sh")]


def _tool_start(tool: str, args: dict) -> dict:
    meta = TOOLS[tool]
    route = models.classify_work(tool=tool, filenames=[str(args.get("filename", ""))])
    return _ev("tool_start", tool=tool, label=meta["label"], args=args,
               capability=meta["capability"], engine=route["engine"], modality=route["modality"])


async def _tool_exec(tool: str, args: dict, ctx: dict) -> tuple[str, bool]:
    fn = TOOLS[tool]["fn"]
    kwargs = {**args, **ctx}
    try:
        result = str(await fn(**kwargs) if asyncio.iscoroutinefunction(fn) else fn(**kwargs))
        return result, not result.startswith("ERROR")
    except Exception as exc:
        return f"ERROR: {models.scrub(str(exc))}", False


def _target(goal: str, files: list, kinds: tuple | None = None) -> str | None:
    """The workspace file the operator named, or the only candidate."""
    pool = [f for f in files if not kinds or f["kind"] in kinds]
    named = [f["name"] for f in pool if f["name"].lower() in goal.lower()]
    if named:
        return max(named, key=len)
    return pool[0]["name"] if len(pool) == 1 else None


async def _offline_fast(run_id, sector, wt, goal, spec, out, allowed_set, exts,
                        log, trace, rstate):
    """
    Offline work on a CPU engine, which takes about a minute per call.

    Instead of a multi-step tool-calling loop (which small engines handle
    poorly), the steps are fixed and the engine only writes the content:
      parts     read the files in scope, then one call for the output
      code      one self-contained file, verify, one repair if needed,
                human approval, preview
      code_fix  fix the named file, verify
      edit      edit the named file
    """
    yield _ev("runtime", runtime="on_premise", label=models.RUNTIME_LABEL["local"])
    rstate["last"] = "local"
    log("runtime_offline_mode")
    ctx = {"_run_id": run_id, "_sector": sector, "_goal": goal, "_exts": exts}
    files = [f for f in workspace_files(sector) if ext_allowed(f["name"], exts)]
    payload = {"mode": out["mode"], "label": out["label"]}
    evidence = []

    async def step(tool, args):
        """Run one tool; returns the events to emit and its result."""
        result, ok = await _tool_exec(tool, args, ctx)
        evs = _runtime_events(trace, rstate, log)
        evs.append(_ev("tool_end", tool=tool, label=TOOLS[tool]["label"], ok=ok, summary=result[:400]))
        log("tool_call", tool=tool, ok=ok,
            args={k: v for k, v in args.items() if k in ("filename", "path")})
        return evs, result, ok

    if out["mode"] == "code":
        spec_line = (f"A complete, working single-file app for: {goal}. Put all CSS in one <style> "
                     f"tag and all JavaScript in one <script> tag at the end of <body>. The script "
                     f"must attach click handlers to every button so the app really works. Label "
                     f"every button with its exact symbol.")
        path = "index.html"
        if not out["web"]:
            path = next((f for pat, f in _LANG_FILE if re.search(pat, goal, re.I)), "main.py")
            spec_line = f"A complete, working program for: {goal}."
        args = {"files": [{"path": path, "spec": spec_line}], "project_brief": goal}
        yield _tool_start("scaffold_project", {"path": path})
        evs, _, ok = await step("scaffold_project", args)
        for e in evs:
            yield e
        yield _tool_start("run_check", {})
        evs, check, _ = await step("run_check", {})
        for e in evs:
            yield e
        failing = lambda text: [ln for ln in text.splitlines() if ln.startswith("FAIL")]

        def auto_fix(fails):
            """Instant, deterministic repairs for the mistakes small engines make most."""
            done = []
            if any("unsafe dynamic code execution: eval(" in f for f in fails) and _replace_eval(run_id):
                done.append("eval_replaced")
            if any("hidden controls:" in f for f in fails) and _unhide_controls(run_id):
                done.append("controls_unhidden")
            if any("keypad layout:" in f for f in fails) and smoke.fix_keypad_layout(SANDBOX / run_id):
                done.append("keypad_gridded")
            for d in done:
                log(d)
            return done

        fails = failing(check)
        if fails and auto_fix(fails):
            yield _tool_start("run_check", {})
            evs, check, _ = await step("run_check", {})
            for e in evs:
                yield e
            fails = failing(check)
        if fails:                                   # one repair attempt by the engine
            args["files"][0]["spec"] = (spec_line + " The previous attempt failed verification: "
                                        + "; ".join(fails) + ". Fix these problems.")
            yield _tool_start("scaffold_project", {"path": path})
            evs, _, ok = await step("scaffold_project", args)
            for e in evs:
                yield e
            yield _tool_start("run_check", {})
            evs, check, _ = await step("run_check", {})
            for e in evs:
                yield e
            fails = failing(check)
            if fails and auto_fix(fails):
                yield _tool_start("run_check", {})
                evs, check, _ = await step("run_check", {})
                for e in evs:
                    yield e
                fails = failing(check)
        if fails and out["web"]:
            match = _verified_match(goal, sector, run_id)
            if match:
                _adopt_build(match["run_id"], run_id)
                log("verified_build_reused", source=match["run_id"])
                yield _tool_start("run_check", {})
                evs, check, _ = await step("run_check", {})
                for e in evs:
                    yield e
                fails = failing(check)
                when = match["ts"].replace("T", " ")[:16]
                payload["note"] = (f"The offline engine's own build did not pass verification, so this "
                                   f"is the closest verified build from your workspace "
                                   f"(\"{match['goal']}\", built {when}).")
        if fails:
            payload["warning"] = ("Verification failed, so no preview was served: "
                                  + "; ".join(f.replace("FAIL ", "") for f in fails))
        preview = None
        if (not fails and out["web"] and "deploy_preview" in allowed_set
                and (SANDBOX / run_id / path).exists()):
            req = uuid.uuid4().hex[:10]
            yield _ev("approval_required", request_id=req, tool="deploy_preview",
                      label=TOOLS["deploy_preview"]["label"], args={},
                      reason=APPROVAL_REASON["deploy_preview"])
            log("approval_requested", tool="deploy_preview", request_id=req)
            approved = await _await_approval(req)
            yield _ev("approval_result", tool="deploy_preview", approved=approved)
            log("approval_" + ("granted" if approved else "denied"), tool="deploy_preview")
            if approved:
                yield _tool_start("deploy_preview", {})
                evs, result, _ = await step("deploy_preview", {})
                if result.startswith("PREVIEW_READY:"):
                    preview = result.split(":", 1)[1]
                    yield _ev("preview", url=preview)
                for e in evs:
                    yield e
        code = _code_files(run_id)
        if code:
            payload.update(files=code, preview_url=preview)
        else:
            payload["blocked"] = "The offline engine did not produce the code. Please try again."

    elif out["mode"] in ("code_fix", "edit"):
        tool = "fix_code" if out["mode"] == "code_fix" else "edit_file"
        name = _target(goal, files, ("code", "document") if tool == "fix_code" else None)
        if not name:
            payload["blocked"] = "Name the file to work on, for example: \"... in report.csv\"."
        else:
            args = {"filename": name}
            if tool == "edit_file":
                args["instructions"] = goal
            yield _tool_start(tool, args)
            evs, result, ok = await step(tool, args)
            for e in evs:
                yield e
            if tool == "fix_code" and ok:
                yield _tool_start("run_check", {})
                evs, _, _ = await step("run_check", {})
                for e in evs:
                    yield e
            if tool == "fix_code":
                code = _code_files(run_id)
                if code:
                    payload["files"] = code
                else:
                    payload["blocked"] = _one_line(result) or "The file could not be fixed."
            else:
                edits = _EDITS.get(run_id) or []
                if edits:
                    payload["edits"] = edits
                else:
                    payload["blocked"] = _one_line(result.replace("ERROR: ", "")) or "No file was edited."

    else:                                           # answer / summary / table / findings / text
        named = [f for f in files if f["name"].lower() in goal.lower()]
        known = set(spec.get("knowledge") or [])
        picks = named or ([] if wt == "any" else [f for f in files if f["name"] in known] or files[:4])
        for f in picks[:4]:
            tool = _READ_TOOL.get(f["kind"], "read_document")
            if tool not in allowed_set:
                tool = "read_document" if f["kind"] == "data" and "read_document" in allowed_set else None
            if not tool:
                continue
            args = {"filename": f["name"]}
            yield _tool_start(tool, args)
            evs, result, _ = await step(tool, args)
            for e in evs:
                yield e
            evidence.append({"tool": tool, "args": json.dumps(args), "result": result[:5000]})
        yield _ev("synthesizing", label=out["label"])
        payload.update(await shape_output(goal, out["parts"], evidence, "", wt == "any"))

    for e in _runtime_events(trace, rstate, log):
        yield e
    yield _ev("output", output=payload)
    log("output_delivered", mode=out["mode"], label=out["label"], blocked=bool(payload.get("blocked")))


async def run_agent(spec: dict, max_steps: int = 14):
    """Async generator of timeline events. Consumed by the SSE endpoint."""
    run_id = uuid.uuid4().hex[:12]
    sector = sector_key(spec.get("sector", "it"))
    goal = spec.get("goal", "")
    # The spec arrives from the browser, so it is untrusted. Intersect it with
    # the organization's ceiling again rather than trusting what was proposed.
    wt = work_type_key(sector, spec.get("work_type"))
    if not wt:
        yield _ev("error", message="This agent has no valid work type. Design it again.")
        return
    ceiling = set(work_tools(sector, wt))
    exts = work_extensions(wt)
    allowed = [t["name"] for t in spec.get("tools", [])
               if isinstance(t, dict) and t.get("name") in ceiling and t.get("name") in TOOLS]
    allowed_set = set(allowed)

    def log(event: str, **fields) -> None:
        audit(run_id, event, sector=sector, **fields)

    yield _ev("run_start", run_id=run_id, agent=spec.get("agent_name"),
              sector=sector, allowed=allowed)
    log("run_start", agent=spec.get("agent_name"),
          goal=goal, granted_tools=allowed)

    # Modality classification. Scoped to the files this agent was actually
    # granted and to whether it even holds an image-capable tool, so an
    # unrelated image sitting in the folder cannot drag a text task onto the
    # vision engine.
    scope = [str(k) for k in spec.get("knowledge") or []]
    can_see = bool(allowed_set & models.VISION_TOOLS)
    route = models.classify_work(goal, scope, vision_available=can_see)
    yield _ev("route", **route)
    log("modality_routed", tier=route["tier"], reason=route["reason"])

    # Recomputed here: the browser's copy of the spec is not trusted.
    llm_parts = ((spec.get("output") or {}).get("parts") if isinstance(spec.get("output"), dict) else None)
    general = wt == "any"
    out = plan_output(goal, sector, llm_parts, list(ceiling), general=general)
    if out["mode"] == "code":
        contract = ("Deliver working code files only. "
                    + ("Build it as a browser app (index.html, style.css, script.js) so it runs "
                       "in the preview. " if out["web"] else "")
                    + "Use scaffold_project once, then run_check"
                    + (", then deploy_preview" if out["web"] else "")
                    + ". Do not write a report. When finished, reply with one short line.")
    elif out["mode"] == "code_fix":
        contract = ("Deliver only the corrected code: call fix_code on the file, then run_check. "
                    "Do not write a report or an explanation. When finished, reply with one short line.")
    elif out["mode"] == "edit":
        contract = ("Deliver only the edited file: call edit_file on the file the operator means, "
                    "passing their instruction. Do not analyze, summarize or report. "
                    "When finished, reply with one short line.")
    elif out["mode"] == "report":
        contract = ("The operator asked for a full report. Gather the evidence, then save the "
                    "report with generate_report.")
    else:
        contract = (f"The operator asked for exactly: {out['label']}. Gather only the evidence "
                    f"needed for that. Do not add anything that was not requested.")
        if general:
            contract += (" If the request does not involve workspace files, answer from your "
                         "own knowledge without calling tools.")

    plan_txt = "\n".join(f"{i}. {s}" for i, s in enumerate(spec.get("plan", []), 1))
    know = ", ".join(spec.get("knowledge", [])) or "none listed"
    messages = [
        {"role": "system", "content": system_prompt(sector)},
        {"role": "system", "content":
            f"Today's date: {datetime.now().strftime('%Y-%m-%d (%A)')}\n"
            f"You are '{spec.get('agent_name')}'.\n"
            f"Objective: {spec.get('objective')}\n"
            f"Knowledge sources: {know}\n"
            f"Approved plan:\n{plan_txt or '(devise your own)'}\n\n"
            f"You have exactly these tools: {', '.join(allowed)}. Any other tool "
            f"is blocked by the organization's permission policy.\n"
            f"{work_prompt(wt)}\n"
            f"OUTPUT CONTRACT: {contract}\n"
            f"Work through the plan with tool calls. When you are finished, reply "
            f"without further tool calls."},
        {"role": "user", "content": goal},
    ]

    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    preview_url = None
    evidence: list[dict] = []   # feeds the structured synthesis pass
    started = time.time()
    trace: list = []
    _RUN_TRACE.set(trace)
    rstate = {"seen": 0, "last": None}
    fast = out["mode"] in ("parts", "code", "code_fix", "edit") and await models.offline()

    try:
        if fast:
            async for e in _offline_fast(run_id, sector, wt, goal, spec, out, allowed_set,
                                         exts, log, trace, rstate):
                yield e
        for step in range(0 if fast else max_steps):
            yield _ev("thinking", step=step + 1)
            data = await llm(messages, tools=_openai_tools(allowed))
            for e in _runtime_events(trace, rstate, log):
                yield e
            u = data.get("usage") or {}
            usage["prompt_tokens"] += u.get("prompt_tokens", 0)
            usage["completion_tokens"] += u.get("completion_tokens", 0)

            msg = data["choices"][0]["message"]
            calls = msg.get("tool_calls") or []

            if msg.get("content") and calls:
                yield _ev("plan", message=msg["content"].strip()[:700])

            if not calls:
                closing = msg.get("content") or ""
                payload = {"mode": out["mode"], "label": out["label"]}
                if out["mode"] in ("code", "code_fix"):
                    files = _code_files(run_id)
                    if files:
                        payload.update(files=files, preview_url=preview_url)
                    else:
                        payload["blocked"] = _one_line(closing) or "No code was produced."
                elif out["mode"] == "edit":
                    edits = _EDITS.get(run_id) or []
                    if edits:
                        payload["edits"] = edits
                    else:
                        payload["blocked"] = _one_line(closing) or "No file was edited."
                else:
                    yield _ev("synthesizing", label=out["label"])
                    try:
                        if out["mode"] == "report":
                            arts = [f["path"] for f in _code_files(run_id)]
                            rpt = await synthesize(goal, sector, spec.get("agent_name", "Agent"),
                                                    evidence, arts, closing)
                            payload["report"] = rpt
                            if not any(e["tool"] == "generate_report" for e in evidence):
                                tool_generate_report(rpt["headline"], _report_markdown(rpt),
                                                     _sector=sector)
                        else:
                            payload.update(await shape_output(goal, out["parts"], evidence,
                                                              closing, general))
                    except LLMError as exc:
                        # Never lose the work because formatting failed.
                        yield _ev("answer", content=closing or f"(output shaping failed: {exc})")
                        break
                for e in _runtime_events(trace, rstate, log):
                    yield e
                yield _ev("output", output=payload)
                log("output_delivered", mode=out["mode"], label=out["label"],
                    blocked=bool(payload.get("blocked")))
                break

            # Never echo the engine's raw tool_calls back. Re-serialize from our
            # own parse so the history is always canonical JSON, and replace big
            # file bodies with a stub -- the engine does not need to re-read what
            # it already wrote, and keeping them blows the context window.
            parsed: dict[str, dict] = {}
            broken: set[str] = set()
            safe_calls = []
            for call in calls:
                cid = call["id"]
                try:
                    args = json.loads(call["function"]["arguments"] or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("arguments must be an object")
                except (json.JSONDecodeError, ValueError):
                    args, _ = {}, broken.add(cid)
                parsed[cid] = args

                slim = dict(args)
                for big in ("content", "markdown"):
                    v = slim.get(big)
                    if isinstance(v, str) and len(v) > 160:
                        slim[big] = f"<{len(v):,} chars, already written>"
                safe_calls.append({
                    "id": cid, "type": "function",
                    "function": {"name": call["function"]["name"],
                                 "arguments": json.dumps(slim)},
                })

            messages.append({
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": safe_calls,
            })

            for call in calls:
                name = call["function"]["name"]
                args = parsed[call["id"]]

                if call["id"] in broken:
                    yield _ev("tool_end", tool=name, label=TOOLS.get(name, {}).get("label", name),
                              ok=False, summary="arguments were not valid JSON")
                    messages.append({"role": "tool", "tool_call_id": call["id"],
                                     "name": name,
                                     "content": "ERROR: your tool arguments were not valid "
                                                "JSON. Retry this call with properly escaped "
                                                "JSON (escape newlines and quotes)."})
                    continue

                # ---- permission enforcement ----
                if name not in allowed_set:
                    reason = f"'{name}' was not granted to this agent."
                    yield _ev("denied", tool=name, reason=reason)
                    log("permission_denied", tool=name)
                    messages.append({"role": "tool", "tool_call_id": call["id"],
                                     "name": name,
                                     "content": f"DENIED by permission policy: {reason}"})
                    continue

                meta = TOOLS[name]

                target = str(args.get("filename") or "")
                if target and not ext_allowed(target, exts):
                    reason = (f"'{target}' is not part of this {WORK_TYPES[wt]['label']} "
                              f"session (allowed: {', '.join(exts)}).")
                    yield _ev("denied", tool=name, reason=reason)
                    log("scope_denied", tool=name, file=target)
                    messages.append({"role": "tool", "tool_call_id": call["id"], "name": name,
                                     "content": f"DENIED: {reason}"})
                    continue

                # ---- human approval gate ----
                if meta["risk"] == "high":
                    req = uuid.uuid4().hex[:10]
                    yield _ev("approval_required", request_id=req, tool=name,
                              label=meta["label"], args=args,
                              reason=APPROVAL_REASON.get(name, "High-impact action."))
                    log("approval_requested", tool=name, request_id=req)
                    ok = await _await_approval(req)
                    yield _ev("approval_result", tool=name, approved=ok)
                    log("approval_" + ("granted" if ok else "denied"), tool=name)
                    if not ok:
                        messages.append({"role": "tool", "tool_call_id": call["id"],
                                         "name": name,
                                         "content": "REJECTED by the human operator. "
                                                    "Do not retry this action."})
                        continue

                # ---- execute locally ----
                troute = models.classify_work(
                    tool=name, filenames=[str(args.get("filename", ""))])
                yield _ev("tool_start", tool=name, label=meta["label"],
                          args=args, capability=meta["capability"],
                          engine=troute["engine"], modality=troute["modality"])
                try:
                    fn = meta["fn"]
                    kwargs = dict(args)
                    kwargs["_run_id"] = run_id
                    kwargs["_sector"] = sector
                    kwargs["_goal"] = goal
                    kwargs["_exts"] = exts
                    result = await fn(**kwargs) if asyncio.iscoroutinefunction(fn) else fn(**kwargs)
                    result = str(result)
                    ok = not result.startswith("ERROR")
                except Exception as exc:
                    result = f"ERROR: {type(exc).__name__}: {exc}"
                    ok = False

                if result.startswith("PREVIEW_READY:"):
                    preview_url = result.split(":", 1)[1]
                    result = f"Preview is live at {preview_url}"
                    yield _ev("preview", url=preview_url)

                for e in _runtime_events(trace, rstate, log):
                    yield e
                yield _ev("tool_end", tool=name, label=meta["label"], ok=ok,
                          summary=result[:400])
                log("tool_call", tool=name, ok=ok,
                      args={k: (v[:80] if isinstance(v, str) else v)
                            for k, v in args.items()})

                messages.append({"role": "tool", "tool_call_id": call["id"],
                                 "name": name, "content": result[:MAX_DOC_CHARS]})
                evidence.append({
                    "tool": name,
                    "args": json.dumps({k: v for k, v in args.items()
                                        if k not in ("content", "markdown", "files")})[:200],
                    "result": result[:6000],
                })
        else:
            if not fast:
                yield _ev("answer", content="Reached the step limit for this run.")

        _EDITS.pop(run_id, None)
        elapsed = round(time.time() - started, 1)
        arts = []
        run_dir = SANDBOX / run_id
        if run_dir.exists():
            arts = [p.relative_to(run_dir).as_posix() for p in run_dir.rglob("*") if p.is_file()]
        served = {"on_premise": sum(t["runtime"] == "local" for t in trace),
                  "hosted": sum(t["runtime"] == "hosted" for t in trace)}
        yield _ev("done", run_id=run_id, usage=usage, seconds=elapsed,
                  preview_url=preview_url, artifacts=arts, served=served)
        log("run_complete", seconds=elapsed, tokens=usage,
              artifacts=len(arts), calls=served)

    except LLMError as exc:
        yield _ev("error", message=models.scrub(str(exc)))
        log("run_error", message=models.scrub(str(exc)))
    except Exception as exc:
        msg = models.scrub(f"{type(exc).__name__}: {exc}")
        yield _ev("error", message=msg)
        log("run_error", message=msg)
