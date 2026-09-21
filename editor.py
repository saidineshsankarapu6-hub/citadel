"""
File editing for the workbench.

Tabular files (CSV / Excel) are never rewritten by the model. The model plans
a list of operations from a fixed vocabulary and this module applies them with
pandas, so every change is explicit, bounded and auditable, and rows the
operator did not mention cannot be altered by accident. Expressions are
evaluated by a small AST walker that only knows arithmetic, never eval().

Text files are rewritten in full with only the requested change. DOCX files
are edited paragraph by paragraph so their styles survive.

The original file is never modified: the edited copy is written next to it.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Awaitable, Callable

import pandas as pd

TABULAR = {".csv", ".xlsx", ".xls"}
TEXTUAL = {".txt", ".md", ".json", ".yaml", ".yml", ".xml", ".html", ".css", ".js",
           ".ts", ".py", ".sql", ".ini", ".cfg", ".log", ".sh", ".java", ".go", ".rs",
           ".c", ".cpp", ".cs"}
MAX_TEXT = 60_000
PREVIEW_ROWS = 50

Ask = Callable[[str, bool], Awaitable[str]]


class EditError(Exception):
    pass


def _json(raw: str) -> dict:
    try:
        out = json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        out = json.loads(m.group(0)) if m else {}
    return out if isinstance(out, dict) else {}


def _strip_fence(text: str) -> str:
    m = re.match(r"^\s*```[\w+-]*\s*\n(.*?)\n?\s*```\s*$", text.strip(), re.S)
    return m.group(1) if m else text


def output_path(src: Path) -> Path:
    """<name>_edited.<ext>, never overwriting an earlier edit."""
    stem = re.sub(r"_edited(_\d+)?$", "", src.stem)
    cand = src.with_name(f"{stem}_edited{src.suffix}")
    n = 2
    while cand.exists():
        cand = src.with_name(f"{stem}_edited_{n}{src.suffix}")
        n += 1
    return cand


# ═══════════════════════════════ tables ═══════════════════════════════
TABLE_PROMPT = """You edit a table by returning operations. Never return the data itself.

Table: {name} ({rows} rows x {cols} columns){sheet}
Columns: {columns}
Rows (the first {shown}, numbered from 1):
{sample}

Operator's request: {request}
{detail}
Return ONLY JSON, either
  {{"operations": [ ... ], "summary": "<one short line saying exactly what was changed>"}}
or
  {{"unsupported": "<why the request cannot be done with these operations>"}}

Operations (use the exact column names above):
  {{"op": "rename_column", "from": "<col>", "to": "<new name>"}}
  {{"op": "drop_columns", "columns": ["<col>", ...]}}
  {{"op": "add_column", "name": "<new>", "value": <constant>}}  or  "expression": "<expr>" instead of "value"
  {{"op": "set_column", "column": "<col>", "value": <constant>}}  or  "expression": "<expr>"; optional "where"
  {{"op": "replace_values", "column": "<col>", "from": <value>, "to": <value>}}  (omit "column" for every column)
  {{"op": "text_case", "column": "<col>", "case": "upper|lower|title|strip"}}
  {{"op": "fill_missing", "column": "<col>", "value": <value>}}
  {{"op": "drop_rows", "where": <condition>}}
  {{"op": "keep_rows", "where": <condition>}}
  {{"op": "drop_duplicates", "columns": ["<col>", ...]}}  (omit "columns" for whole-row duplicates)
  {{"op": "sort", "column": "<col>", "ascending": true}}
  {{"op": "reorder_columns", "columns": ["<col>", ...]}}
  {{"op": "set_cells", "changes": [{{"row": <row number as shown>, "column": "<col>", "value": <value>}}]}}

<condition> is {{"column": "<col>", "op": "==|!=|>|<|>=|<=|contains|startswith|is_empty|not_empty", "value": <value>}}
  or a list of such conditions that must all hold.
<expr> is arithmetic over columns: + - * / %, unary minus, numbers, abs(x), round(x, n).
  Refer to a column by name, or col("Name With Spaces") if it contains spaces.
  Example, flip the sign of amount: {{"op": "set_column", "column": "amount", "expression": "-amount"}}

Do only what the operator asked. Do not tidy, sort or rename anything else.
"""


def _resolve(df: pd.DataFrame, name) -> str:
    name = str(name)
    if name in df.columns:
        return name
    low = {str(c).lower().strip(): c for c in df.columns}
    if name.lower().strip() in low:
        return low[name.lower().strip()]
    cols = [str(c) for c in df.columns if c != "__row__"]
    raise EditError(f"there is no column '{name}'. Columns are: {', '.join(cols)}")


def _numeric(s: pd.Series) -> pd.Series:
    """Read a text column as numbers when it holds numbers ('1,200' included)."""
    if pd.api.types.is_numeric_dtype(s):
        return s
    num = pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.strip(), errors="coerce")
    filled = s.astype(str).str.strip().ne("") & s.notna()
    return num if filled.sum() and num[filled].notna().all() else s


def _tidy(v):
    """Whole-number floats go back to integers so 5 does not become 5.0."""
    if isinstance(v, pd.Series) and pd.api.types.is_float_dtype(v):
        fin = v.dropna()
        if len(fin) and (fin % 1 == 0).all():
            return v.astype("Int64")
    return v


def _plain(x):
    """1800.0 -> 1800, so edited numbers keep the file's integer style."""
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
        ast.Mod: lambda a, b: a % b}


def _expr(df: pd.DataFrame, text: str):
    if len(text) > 300:
        raise EditError("expression is too long")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        raise EditError(f"cannot parse expression '{text}'")

    def ev(n, depth=0):
        if depth > 20:
            raise EditError("expression is too deeply nested")
        if isinstance(n, ast.Expression):
            return ev(n.body, depth + 1)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, str)):
            return n.value
        if isinstance(n, ast.Name):
            return _numeric(df[_resolve(df, n.id)])
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand, depth + 1)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            return _BIN[type(n.op)](ev(n.left, depth + 1), ev(n.right, depth + 1))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords:
            args = [ev(a, depth + 1) for a in n.args]
            f = n.func.id
            if f == "col" and len(args) == 1 and isinstance(args[0], str):
                return _numeric(df[_resolve(df, args[0])])
            if f == "abs" and len(args) == 1:
                return args[0].abs() if hasattr(args[0], "abs") else abs(args[0])
            if f == "round" and 1 <= len(args) <= 2:
                nd = int(args[1]) if len(args) == 2 else 0
                return args[0].round(nd) if hasattr(args[0], "round") else round(args[0], nd)
        raise EditError(f"unsupported expression '{text}'")

    return ev(tree)


def _empty(s: pd.Series) -> pd.Series:
    return s.isna() | s.astype(str).str.strip().eq("")


def _mask(df: pd.DataFrame, where) -> pd.Series:
    if not where:
        return pd.Series(True, index=df.index)
    if isinstance(where, list):
        m = pd.Series(True, index=df.index)
        for w in where:
            m &= _mask(df, w)
        return m
    if not isinstance(where, dict):
        raise EditError("a condition must be an object")
    s = df[_resolve(df, where.get("column"))]
    op, val = str(where.get("op", "==")).strip(), where.get("value")
    if op == "is_empty":
        return _empty(s)
    if op == "not_empty":
        return ~_empty(s)
    text = s.astype(str).str.strip()
    if op in ("contains", "startswith"):
        v = str(val).lower()
        low = text.str.lower()
        return low.str.contains(v, regex=False) if op == "contains" else low.str.startswith(v)
    num, vnum = _numeric(s), pd.to_numeric(pd.Series([val]), errors="coerce")[0]
    if pd.api.types.is_numeric_dtype(num) and pd.notna(vnum):
        left, right = num, vnum
    else:
        left, right = text.str.lower(), str(val).strip().lower()
    table = {"==": left == right, "!=": left != right}
    if op in table:
        return table[op].fillna(False)
    if op in (">", "<", ">=", "<="):
        return {">": left > right, "<": left < right,
                ">=": left >= right, "<=": left <= right}[op].fillna(False)
    raise EditError(f"unknown condition operator '{op}'")


def apply_operations(df: pd.DataFrame, ops: list) -> tuple[pd.DataFrame, list[str]]:
    df = df.copy()
    df["__row__"] = range(1, len(df) + 1)          # stable row numbers for set_cells
    done: list[str] = []
    if not isinstance(ops, list) or not ops:
        raise EditError("no operations were planned")
    for op in ops[:40]:
        if not isinstance(op, dict):
            continue
        kind = op.get("op")
        if kind == "rename_column":
            a = _resolve(df, op.get("from"))
            df = df.rename(columns={a: str(op.get("to"))})
            done.append(f"renamed column '{a}' to '{op.get('to')}'")
        elif kind == "drop_columns":
            cols = [_resolve(df, c) for c in op.get("columns") or []]
            df = df.drop(columns=cols)
            done.append(f"removed column(s) {', '.join(cols)}")
        elif kind in ("add_column", "set_column"):
            col = str(op.get("name")) if kind == "add_column" else _resolve(df, op.get("column"))
            new = _expr(df, str(op["expression"])) if "expression" in op else op.get("value")
            m = _mask(df, op.get("where"))
            if kind == "add_column" and col in df.columns:
                raise EditError(f"column '{col}' already exists")
            if kind == "add_column":
                df[col] = None
            base = df[col].astype(object)
            if isinstance(new, pd.Series):
                upd = _tidy(new)
                take = m & upd.notna()          # blanks that could not be computed stay blank
                # Assign plain Python values: a Series here would be upcast to float.
                base.loc[take] = [_plain(x) for x in upd[take].tolist()]
            else:
                base[m] = new
            df[col] = base
            done.append(f"{'added' if kind == 'add_column' else 'updated'} column '{col}'"
                        + (f" on {int(m.sum())} row(s)" if op.get("where") else ""))
        elif kind == "replace_values":
            cols = [_resolve(df, op["column"])] if op.get("column") else \
                   [c for c in df.columns if c != "__row__"]
            src, dst, n = str(op.get("from")).strip(), op.get("to"), 0
            for c in cols:
                hit = df[c].astype(str).str.strip().eq(src)
                n += int(hit.sum())
                col = df[c].astype(object)
                col[hit] = dst
                df[c] = col
            done.append(f"replaced '{src}' with '{dst}' in {n} cell(s)")
        elif kind == "text_case":
            c = _resolve(df, op.get("column"))
            case = op.get("case", "strip")
            fn = {"upper": str.upper, "lower": str.lower, "title": str.title, "strip": str.strip}.get(case)
            if not fn:
                raise EditError(f"unknown case '{case}'")
            df[c] = df[c].map(lambda x: fn(x) if isinstance(x, str) else x)
            done.append(f"applied {case} to column '{c}'")
        elif kind == "fill_missing":
            c = _resolve(df, op.get("column"))
            m = _empty(df[c])
            col = df[c].astype(object)
            col[m] = op.get("value")
            df[c] = col
            done.append(f"filled {int(m.sum())} empty cell(s) in '{c}'")
        elif kind in ("drop_rows", "keep_rows"):
            m = _mask(df, op.get("where"))
            n0 = len(df)
            df = df[~m] if kind == "drop_rows" else df[m]
            done.append(f"removed {n0 - len(df)} row(s)")
        elif kind == "drop_duplicates":
            cols = [_resolve(df, c) for c in op.get("columns") or []] or \
                   [c for c in df.columns if c != "__row__"]
            n0 = len(df)
            df = df.drop_duplicates(subset=cols)
            done.append(f"removed {n0 - len(df)} duplicate row(s)")
        elif kind == "sort":
            c = _resolve(df, op.get("column"))
            key = _numeric(df[c])
            df = df.assign(__key__=key).sort_values("__key__", ascending=bool(op.get("ascending", True)),
                                                    kind="stable").drop(columns="__key__")
            done.append(f"sorted by '{c}'")
        elif kind == "reorder_columns":
            first = [_resolve(df, c) for c in op.get("columns") or []]
            rest = [c for c in df.columns if c not in first]
            df = df[first + rest]
            done.append("reordered columns")
        elif kind == "set_cells":
            n = 0
            for ch in (op.get("changes") or [])[:500]:
                c = _resolve(df, ch.get("column"))
                hit = df["__row__"] == int(ch.get("row", 0))
                if hit.any():
                    col = df[c].astype(object)
                    col[hit] = ch.get("value")
                    df[c] = col
                    n += 1
            done.append(f"changed {n} cell(s)")
        else:
            raise EditError(f"unknown operation '{kind}'")
    return df.drop(columns="__row__"), done


def _preview_table(df: pd.DataFrame) -> dict:
    head = df.head(PREVIEW_ROWS).astype(object).where(df.head(PREVIEW_ROWS).notna(), "")
    return {"columns": [str(c) for c in df.columns],
            "rows": [[str(v) for v in r] for r in head.values.tolist()],
            "total_rows": int(len(df))}


async def _edit_table(src: Path, request: str, detail: str, ask: Ask) -> dict:
    sheets = None
    target = None
    if src.suffix.lower() == ".csv":
        df = pd.read_csv(src, dtype=str, keep_default_na=False)
    else:
        sheets = pd.read_excel(src, sheet_name=None, dtype=object)
        names = list(sheets)
        target = next((n for n in names if n.lower() in request.lower()), names[0])
        df = sheets[target]

    view = df.head(25).copy()
    view.index = range(1, len(view) + 1)
    raw = await ask(TABLE_PROMPT.format(
        name=src.name, rows=len(df), cols=len(df.columns),
        sheet=f", sheet '{target}'" if target else "",
        columns=", ".join(f"{c} ({df[c].dtype})" for c in df.columns),
        shown=len(view), sample=view.to_string(), request=request,
        detail=f"Agent's note: {detail}\n" if detail and detail != request else ""), True)
    plan = _json(raw)
    if plan.get("unsupported"):
        raise EditError(str(plan["unsupported"]))
    edited, applied = apply_operations(df, plan.get("operations"))

    out = output_path(src)
    if src.suffix.lower() == ".csv":
        edited.to_csv(out, index=False)
    else:
        sheets[target] = edited
        out = out.with_suffix(".xlsx")
        with pd.ExcelWriter(out, engine="openpyxl") as xw:
            for name, frame in sheets.items():
                frame.to_excel(xw, sheet_name=name, index=False)
    return {"output_name": out.name, "kind": "table",
            "summary": str(plan.get("summary") or "; ".join(applied))[:300],
            "applied": applied, "preview": _preview_table(edited)}


# ═══════════════════════════════ text ═══════════════════════════════
TEXT_PROMPT = """Apply the operator's request to the file below.

Operator's request: {request}
{detail}
Rules:
- Return ONLY the complete edited file, from its first character. No fences, no commentary.
- Change only what the request asks for. Keep everything else exactly as it is,
  including formatting, spacing and line breaks.

FILE `{name}`:
{text}"""


async def _edit_text(src: Path, request: str, detail: str, ask: Ask) -> dict:
    text = src.read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_TEXT:
        raise EditError(f"'{src.name}' is too large to edit in one pass ({len(text):,} characters).")
    new = _strip_fence(await ask(TEXT_PROMPT.format(
        request=request, name=src.name, text=text,
        detail=f"Agent's note: {detail}\n" if detail and detail != request else ""), False))
    if not new.strip():
        raise EditError("the edit came back empty")
    if src.suffix.lower() == ".json":
        try:
            json.loads(new)
        except json.JSONDecodeError as exc:
            raise EditError(f"the edited JSON is invalid ({exc})")
    if new.strip() == text.strip():
        raise EditError("the request did not change anything in the file")
    out = output_path(src)
    out.write_text(new if new.endswith("\n") else new + "\n", encoding="utf-8")
    changed = sum(1 for a, b in zip(text.splitlines(), new.splitlines()) if a != b) \
        + abs(len(text.splitlines()) - len(new.splitlines()))
    return {"output_name": out.name, "kind": "text",
            "summary": f"{changed} line(s) changed", "applied": [],
            "preview": {"text": new[:12000]}}


# ═══════════════════════════════ docx ═══════════════════════════════
DOCX_PROMPT = """Edit a Word document. Return the changes only, never the whole document.

Paragraphs (P<n>) and table cells (T<t>R<r>C<c>):
{items}

Operator's request: {request}
{detail}
Return ONLY JSON:
{{"edits": [{{"target": "P3", "text": "<full new text of that paragraph or cell>"}}],
  "insert_after": [{{"after": "P2", "text": "<new paragraph>"}}],
  "delete": ["P5"],
  "summary": "<one short line saying exactly what was changed>"}}
Use [] for anything not needed. Change only what the request asks for.
"""


def _set_para_text(p, text: str) -> None:
    runs = p.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r.text = ""
    else:
        p.add_run(text)


async def _edit_docx(src: Path, request: str, detail: str, ask: Ask) -> dict:
    import docx

    d = docx.Document(str(src))
    paras = {f"P{i}": p for i, p in enumerate(d.paragraphs)}
    cells = {}
    for t, tbl in enumerate(d.tables):
        for r, row in enumerate(tbl.rows):
            for c, cell in enumerate(row.cells):
                cells[f"T{t}R{r}C{c}"] = cell
    items = [f"{k}: {p.text}" for k, p in paras.items() if p.text.strip()]
    items += [f"{k}: {c.text}" for k, c in cells.items() if c.text.strip()]
    listing = "\n".join(items)
    if len(listing) > 30_000:
        raise EditError(f"'{src.name}' is too large to edit in one pass.")

    plan = _json(await ask(DOCX_PROMPT.format(
        items=listing, request=request,
        detail=f"Agent's note: {detail}\n" if detail and detail != request else ""), True))
    n = 0
    for e in plan.get("edits") or []:
        key, text = str(e.get("target", "")), str(e.get("text", ""))
        if key in paras:
            _set_para_text(paras[key], text); n += 1
        elif key in cells:
            cell = cells[key]
            _set_para_text(cell.paragraphs[0], text)
            for extra in cell.paragraphs[1:]:
                extra._element.getparent().remove(extra._element)
            n += 1
    for ins in plan.get("insert_after") or []:
        anchor = paras.get(str(ins.get("after", "")))
        if anchor is not None:
            new = d.add_paragraph(str(ins.get("text", "")), style=anchor.style)
            anchor._element.addnext(new._element)
            n += 1
    for key in plan.get("delete") or []:
        p = paras.get(str(key))
        if p is not None and p._element.getparent() is not None:
            p._element.getparent().remove(p._element); n += 1
    if n == 0:
        raise EditError("the request did not change anything in the document")

    out = output_path(src)
    d.save(str(out))
    text = "\n\n".join(p.text for p in docx.Document(str(out)).paragraphs if p.text.strip())
    return {"output_name": out.name, "kind": "text",
            "summary": str(plan.get("summary") or f"{n} change(s)")[:300], "applied": [],
            "preview": {"text": text[:12000]}}


# ═══════════════════════════════ entry ═══════════════════════════════
async def edit_file(src: Path, request: str, detail: str, ask: Ask) -> dict:
    ext = src.suffix.lower()
    if ext in TABULAR:
        return await _edit_table(src, request, detail, ask)
    if ext == ".docx":
        return await _edit_docx(src, request, detail, ask)
    if ext in TEXTUAL:
        return await _edit_text(src, request, detail, ask)
    if ext == ".pdf":
        raise EditError("PDF files cannot be edited in place. Upload the Word (.docx) or "
                        "text version of the document and ask again.")
    raise EditError(f"'{ext}' files cannot be edited.")
