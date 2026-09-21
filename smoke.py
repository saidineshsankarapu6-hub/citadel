"""
Behaviour smoke test for generated web apps.

Syntax checks catch broken code, not code that cannot work. This builds a
minimal DOM from the app's HTML, runs its JavaScript in node (in global scope,
as a browser would) against it and
clicks the controls:
  * a calculator must show 15 after 7 + 8 =
  * any other app must not crash, and clicking its buttons must change the page
The app's code runs only inside a locked-down node process (Node permission
model: no file, child-process or worker access; network and process objects
removed), never in the workbench itself.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path


class Collect(HTMLParser):
    def __init__(self, run: Path):
        super().__init__()
        self.run = run
        self.els, self.stack, self.scripts, self.in_script = [], [], [], False
        self.css = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and "stylesheet" in (a.get("rel") or "").lower() and a.get("href"):
            sheet = self.run / a["href"]
            if sheet.is_file():
                self.css.append(sheet.read_text(encoding="utf-8", errors="replace"))
        if tag == "script":
            self.in_script = True
            if a.get("src"):
                src = self.run / a["src"]
                if src.exists():
                    self.scripts.append(src.read_text(encoding="utf-8"))
            return
        el = {"i": len(self.els), "tag": tag, "attrs": a, "text": "",
              "parent": self.stack[-1] if self.stack else None, "pos": self.getpos()}
        self.els.append(el)
        if tag not in ("input", "br", "img", "meta", "link", "hr"):
            self.stack.append(el["i"])

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False
            return
        if self.stack and self.els[self.stack[-1]]["tag"] == tag:
            self.stack.pop()

    def handle_data(self, data):
        if self.in_script:
            self.scripts.append(data)
        elif self.stack and self.els[self.stack[-1]]["tag"] == "style":
            self.css.append(data)
        elif self.stack and self.els[self.stack[-1]]["tag"] not in ("style", "title"):
            self.els[self.stack[-1]]["text"] += data.strip()


HARNESS = r"""
const ELS = __ELEMENTS__;
const listeners = new Map();
function mk(e) {
  const el = {
    tagName: e.tag.toUpperCase(), id: e.attrs.id || '', className: e.attrs.class || '',
    textContent: e.text, innerText: e.text, value: e.attrs.value || '',
    dataset: {}, style: {}, children: [], parentElement: null, _i: e.i,
    getAttribute(k) { return k in e.attrs ? (e.attrs[k] ?? '') : null; }, setAttribute(k, v) { e.attrs[k] = v; },
    hasAttribute(k) { return k in e.attrs; }, removeAttribute(k) { delete e.attrs[k]; },
    addEventListener(t, f) { const k = el._i + ':' + t; (listeners.get(k) || listeners.set(k, []).get(k)).push(f); },
    appendChild(ch) { this.children.push(ch); return ch; }, removeChild() {}, focus() {}, blur() {},
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    querySelectorAll(sel) { return doc.querySelectorAll(sel); }, querySelector(sel) { return doc.querySelector(sel); },
  };
  for (const [k, v] of Object.entries(e.attrs)) if (k.startsWith('data-')) el.dataset[k.slice(5).replace(/-(\w)/g, (_, c) => c.toUpperCase())] = v;
  Object.defineProperty(el, 'innerHTML', { get() { return el.textContent; }, set(v) { el.textContent = String(v); } });
  return el;
}
const nodes = ELS.map(mk);
ELS.forEach((e, i) => { if (e.parent !== null) { nodes[i].parentElement = nodes[e.parent]; nodes[e.parent].children.push(nodes[i]); } });
function matches(n, sel) {
  sel = sel.trim().split(/\s+|>/).pop();
  const m = sel.match(/^([a-z0-9]*)(?:#([\w-]+))?((?:\.[\w-]+)*)(\[[^\]]+\])?$/i);
  if (!m) return false;
  const [, tag, id, cls, attr] = m;
  if (tag && n.tagName !== tag.toUpperCase()) return false;
  if (id && n.id !== id) return false;
  if (cls) for (const c of cls.split('.').filter(Boolean)) if (!n.className.split(/\s+/).includes(c)) return false;
  if (attr) { const k = attr.slice(1, -1).split('=')[0]; if (n.getAttribute(k) === null) return false; }
  return true;
}
const doc = {
  getElementById: (id) => nodes.find(n => n.id === id) || null,
  querySelectorAll: (sel) => nodes.filter(n => sel.split(',').some(s => matches(n, s))),
  querySelector: (sel) => doc.querySelectorAll(sel)[0] || null,
  getElementsByClassName: (c) => nodes.filter(n => n.className.split(/\s+/).includes(c)),
  getElementsByTagName: (t) => nodes.filter(n => n.tagName === t.toUpperCase()),
  createElement: (t) => mk({ i: nodes.length + 1000, tag: t, attrs: {}, text: '' }),
  addEventListener(t, f) { (listeners.get('doc:' + t) || listeners.set('doc:' + t, []).get('doc:' + t)).push(f); },
  body: null,
};
globalThis.document = doc;
globalThis.window = globalThis;
globalThis.window.addEventListener = (t, f) => doc.addEventListener(t, f);
function fire(key, ev) { for (const f of listeners.get(key) || []) f(ev); }
function click(n) {
  const ev = { target: n, currentTarget: n, preventDefault() {}, stopPropagation() {} };
  fire(n._i + ':click', ev);
  const inline = n.getAttribute('onclick');
  if (inline) new Function('event', inline).call(n, ev);
  let p = n.parentElement; while (p) { fire(p._i + ':click', ev); p = p.parentElement; }
  fire('doc:click', ev);
}
for (const k of ['fetch', 'process', 'Request', 'Response', 'Headers', 'WebSocket', 'EventSource',
                 'XMLHttpRequest', 'require', 'module', 'global']) { try { delete globalThis[k]; } catch (e) {} }
let SCRIPT_ERR = null;
try { require('vm').runInThisContext(__SCRIPTS__); } catch (e) { SCRIPT_ERR = e.message; }
try { fire('doc:DOMContentLoaded', {}); fire('doc:load', {}); } catch (e) { SCRIPT_ERR = SCRIPT_ERR || e.message; }
const HIDE_SELECTORS = __HIDDEN_SELECTORS__;
const hiddenSelf = (n) => (n.tagName === 'DIALOG' && !n.hasAttribute('open'))
  || n.hasAttribute('hidden')
  || /display\s*:\s*none|visibility\s*:\s*hidden/i.test(n.getAttribute('style') || '')
  || HIDE_SELECTORS.some(sel => matches(n, sel));
const visible = (n) => { for (let p = n; p; p = p.parentElement) if (hiddenSelf(p)) return false; return true; };
const hiddenButtons = nodes.filter(n => n.tagName === 'BUTTON' && !visible(n));
const btn = (label) => nodes.find(n => n.tagName === 'BUTTON' && visible(n) && [n.textContent.trim(), n.dataset.value, n.dataset.op, n.dataset.key, n.dataset.num, n.value].includes(label));
const inputs = nodes.filter(n => n.tagName === 'INPUT' && !['button', 'submit', 'hidden'].includes((n.getAttribute('type') || 'text').toLowerCase()) && !n.getAttribute('readonly'));
const errors = [];
const press = (b) => { try { click(b); } catch (e) { errors.push(`clicking "${b.textContent.trim()}": ${e.message}`); } };
const shown = () => nodes.filter(n => !['STYLE', 'SCRIPT', 'BUTTON'].includes(n.tagName)).map(n => [n.value, n.textContent]).flat().filter(x => x !== null && x !== undefined).map(String);
const report = [];
if (SCRIPT_ERR) report.push('FAIL the script crashes when the page loads: ' + SCRIPT_ERR);
if (hiddenButtons.length) report.push(`FAIL hidden controls: ${hiddenButtons.length} button(s) cannot be seen on the page (`
  + hiddenButtons.slice(0, 6).map(b => JSON.stringify(b.textContent.trim())).join(', ') + ')');
if (['7', '8', '='].every(k => btn(k)) && btn('+')) {
  ['7', '+', '8', '='].forEach(k => press(btn(k)));
  report.push(shown().some(s => /(^|\D)15(\.0+)?$/.test(s.trim())) ? 'PASS calculator: 7 + 8 = 15'
    : 'FAIL calculator: pressing 7 + 8 = does not show 15 (the display shows ' + JSON.stringify(shown().filter(s => /\d/.test(s)).slice(0, 3)) + ')');
} else if (inputs.length >= 2 && btn('+')) {
  inputs[0].value = '7'; inputs[1].value = '8'; press(btn('+')); if (btn('=')) press(btn('='));
  report.push(shown().some(s => /(^|\D)15(\.0+)?$/.test(s.trim())) ? 'PASS calculator: 7 + 8 = 15'
    : 'FAIL calculator: entering 7 and 8 and pressing + does not show 15');
} else {
  const before = JSON.stringify(shown());
  inputs.forEach((n, i) => { n.value = 'test ' + (i + 1); });
  nodes.filter(n => n.tagName === 'BUTTON' && visible(n)).forEach(press);
  if (!errors.length && JSON.stringify(shown()) === before && nodes.some(n => n.tagName === 'BUTTON'))
    report.push('FAIL clicking the buttons changes nothing on the page');
}
if (report.some(r => r.startsWith('PASS calculator')))
  nodes.filter(n => n.tagName === 'BUTTON' && visible(n)).forEach(press);
errors.slice(0, 3).forEach(e => report.push('FAIL ' + e));
if (!report.some(r => r.startsWith('FAIL'))) report.push(report.length ? '' : 'PASS clicking every control works without errors');
if (report.some(r => r.startsWith('FAIL'))) report.splice(0, report.length, ...report.filter(r => !r.startsWith('PASS')));
console.log(JSON.stringify(report.filter(Boolean)));
"""


def smoke_test(run_dir: Path) -> list[str]:
    """PASS/FAIL lines for the web app in run_dir; [] when not applicable."""
    node = shutil.which("node")
    pages = sorted(run_dir.glob("*.html"))
    if not node or not pages:
        return []
    c = Collect(run_dir)
    c.feed(chr(10).join(p.read_text(encoding="utf-8", errors="replace") for p in pages))
    if not any(e["tag"] in ("button", "input") for e in c.els) or not c.scripts:
        return []
    hidden = [sel.strip() for rule in re.findall(r"([^{}]+)\{([^}]*)\}", " ".join(c.css))
              if re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", rule[1], re.I)
              for sel in rule[0].split(",") if ":" not in sel]
    code = (HARNESS.replace("__ELEMENTS__", json.dumps(c.els), 1)
                   .replace("__HIDDEN_SELECTORS__", json.dumps(hidden), 1)
                   .replace("__SCRIPTS__", json.dumps(chr(10).join(c.scripts)), 1))
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fh:
        fh.write(code)
    try:
        # Locked down: no child processes, no workers, and no file access except
        # this one script. The generated code cannot touch the machine.
        r = subprocess.run([node, "--permission", f"--allow-fs-read={fh.name}", fh.name],
                           capture_output=True, text=True, timeout=20)
        lines = json.loads((r.stdout or "[]").strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return ["FAIL app: the app freezes (never finishes) while loading or when its buttons are clicked"]
    finally:
        Path(fh.name).unlink(missing_ok=True)
    return [("FAIL app: " + l[5:]) if l.startswith("FAIL") else ("PASS app: " + l[5:]) for l in lines]


# ------------------------------------------------------------------ layout ---
# A calculator whose keys run down one long column works but does not look like
# a calculator. The keys' container must be laid out as a grid (or the keys must
# already sit in rows); if not, it is given a 4-column grid.
_DIGITS = set("0123456789")
_KEYPAD_CSS = (
    "\n[data-keypad]{display:grid!important;grid-template-columns:repeat(4,minmax(0,1fr));"
    "gap:8px;width:100%;max-width:340px;margin:0 auto;box-sizing:border-box}"
    "\n[data-keypad]>button{width:auto!important;min-width:0;margin:0!important;"
    "height:56px;font-size:20px}"
    "\n[data-keypad-page] input{box-sizing:border-box}\n")


def _keypad_parent(c: "Collect"):
    """Index of the element that holds most of the digit keys, and whether the
    digits are already split across rows."""
    digits = [e for e in c.els if e["tag"] == "button" and e["text"].strip() in _DIGITS]
    if len(digits) < 8:
        return None, False
    parents = {}
    for e in digits:
        parents[e["parent"]] = parents.get(e["parent"], 0) + 1
    in_rows = len(parents) >= 3 and max(parents.values()) <= 5
    return max(parents, key=parents.get), in_rows


def _is_grid(c: "Collect", idx) -> bool:
    if idx is None:
        return False
    el = c.els[idx]
    style = (el["attrs"].get("style") or "").lower()
    if "grid" in style or "data-keypad" in el["attrs"]:
        return True
    ident = el["attrs"].get("id")
    classes = (el["attrs"].get("class") or "").split()
    names = ([f"#{ident}"] if ident else []) + [f".{k}" for k in classes] + [el["tag"]]
    for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", " ".join(c.css)):
        if not re.search(r"display\s*:\s*grid|grid-template-columns", body, re.I):
            continue
        for part in sel.split(","):
            last = part.strip().split()[-1] if part.strip() else ""
            if any(last == n or last.endswith(n) for n in names):
                return True
    return False


def layout_check(run_dir: Path) -> list[str]:
    for page in sorted(run_dir.glob("*.html")):
        c = Collect(run_dir)
        c.feed(page.read_text(encoding="utf-8", errors="replace"))
        idx, in_rows = _keypad_parent(c)
        if idx is not None and not in_rows and not _is_grid(c, idx):
            return ["FAIL app: keypad layout: the keys are not arranged in a calculator grid"]
    return []


def fix_keypad_layout(run_dir: Path) -> bool:
    """Give an un-gridded keypad a 4-column grid. True if anything changed."""
    changed = False
    for page in sorted(run_dir.glob("*.html")):
        text = page.read_text(encoding="utf-8", errors="replace")
        c = Collect(run_dir)
        c.feed(text)
        idx, in_rows = _keypad_parent(c)
        if idx is None or in_rows or _is_grid(c, idx):
            continue
        line, col = c.els[idx]["pos"]
        lines = text.split("\n")
        start = sum(len(l) + 1 for l in lines[:line - 1]) + col
        tag_end = text.index(">", start)
        text = text[:tag_end] + " data-keypad" + text[tag_end:]
        text = re.sub(r"<body\b", "<body data-keypad-page", text, count=1, flags=re.I)
        if re.search(r"</head>", text, re.I):
            text = re.sub(r"</head>", "<style>" + _KEYPAD_CSS + "</style>\n</head>", text, count=1, flags=re.I)
        else:
            text = "<style>" + _KEYPAD_CSS + "</style>\n" + text
        page.write_text(text, encoding="utf-8")
        changed = True
    return changed
