# Citadel — Sovereign Agentic AI Workbench

**Project documentation**

Problem statement: *Sovereign On-Premise Agentic AI Workbench using Open-Weight
Multimodal LLMs for Confidential Industrial Work*

Live deployment: https://citadel-o92s.onrender.com
Repository: https://github.com/saidineshsankarapu6-hub/citadel

---

## Contents

1. [Overview](#1-overview)
2. [The problem](#2-the-problem)
3. [Our solution](#3-our-solution)
4. [Walkthrough](#4-walkthrough)
5. [Key features](#5-key-features)
6. [System architecture](#6-system-architecture)
7. [How a request flows](#7-how-a-request-flows)
8. [Organizations and work types](#8-organizations-and-work-types)
9. [The agent toolset](#9-the-agent-toolset)
10. [Output planning: exactly what was asked](#10-output-planning-exactly-what-was-asked)
11. [Verification and automatic repair](#11-verification-and-automatic-repair)
12. [File editing engine](#12-file-editing-engine)
13. [Security model](#13-security-model)
14. [User interface](#14-user-interface)
15. [API reference](#15-api-reference)
16. [Data and storage](#16-data-and-storage)
17. [Configuration](#17-configuration)
18. [Deployment](#18-deployment)
19. [Demo scenarios](#19-demo-scenarios)
20. [Testing and results](#20-testing-and-results)
21. [How we built it](#21-how-we-built-it)
22. [Limitations and future work](#22-limitations-and-future-work)
23. [Codebase reference](#23-codebase-reference)

---

## 1. Overview

Citadel is an **agentic AI workbench** for organizations that must work with
confidential material: financial statements, inspection packages, project
documents, equipment records and source code.

Instead of a chatbot, Citadel gives each organization a workbench where a user:

1. chooses their **organization** (IT, Financial Services, Manufacturing,
   Construction, Healthcare, or Others),
2. chooses the **type of data** they are working on (Code, Documents, Data,
   Images, Multimodal package, or Anything),
3. states a **goal** in plain language.

Citadel then **designs a least-privilege AI agent** for that goal, shows the
user exactly what it will be allowed to do and what it will deliver, runs it
with a live activity timeline, **verifies** its work, asks a **human for
approval** before any high-impact action, and records every step in an
**append-only audit trail**.

The AI engine is **open-weight and multimodal**: it reads text, tables and
images. It is reached through a single model layer, so the same workbench can
run against any compatible inference server.

---

## 2. The problem

Organizations want AI to help with real work, but:

| Challenge | Why it matters |
|---|---|
| **Confidentiality** | Financial, medical, engineering and legal data cannot be handed to an uncontrolled system. |
| **Control** | An AI that can read, write and delete must be limited to what the task needs. |
| **Trust** | People need to see what the AI did, and why, before relying on it. |
| **Accountability** | Regulated sectors need a record of every action. |
| **Mixed data** | Real work combines PDFs, spreadsheets, photos and code, not only text. |
| **Wrong output format** | Generic chatbots answer with long, padded text when the user asked for a table, a fix or an edited file. |
| **Unverified output** | AI-generated code and edits can look right and still not work. |

---

## 3. Our solution

Citadel treats AI as a **workforce that the organization controls**, not a
chat window:

```
        ORGANIZATION  →  WORK TYPE  →  GOAL
                              │
                        Agent Designer
                              │
          ┌───────────────────┼───────────────────┐
      Knowledge             Tools             Permissions
     (scoped files)   (least privilege)   (enforced on server)
          └───────────────────┼───────────────────┘
                              │
                     Agent execution loop
                              │
                 Verification + automatic repair
                              │
                       Human approval gate
                              │
                  Exactly the requested output
                              │
                         Audit record
```

---

## 4. Walkthrough

One task from start to finish: building a calculator in the IT / Software
organization.

### Step 1 · Choose the organization

![The organization sidebar](images/organizations.png)

*The six organizations. Each has its own colour, isolated workspace
and status (✓ means its last run completed). Below, the workspace lists only
the files that belong to the chosen work type, with the accepted file types
on the upload area.*

### Step 2 · Choose the type of data

![Work types in IT / Software](images/work-types-it.png)

*Step 2 in IT / Software: Code, Documents, Data and Images. Each
card shows exactly which file types the agent will be allowed to work on.*

![Work types in Financial Services](images/work-types-financial.png)

*The same step in Financial Services. Code is shown as unavailable,
with a shortcut to IT / Software, because coding exists only in IT and Others.
Uploads stay locked until a work type is chosen.*

### Step 3 · Give a goal

![Workflow, tools and goal](images/goal-and-workflow.png)

*The organization banner shows the work type's workflow (all six
stages completed after this run: Plan → Write / fix code → Verify → Human
approval → Preview → Result) and the tools the work type permits. Tools marked
**gated** need human approval. Suggested goals are specific to the
organization and work type.*

### Step 4 · Review the agent before it runs

![The proposed agent](images/agent-card.png)

*The proposed agent: its objective, the **exact output** it will
deliver ("Code only · live preview"), the files it may use, the tools it is
granted, the capabilities it is denied, and its execution plan. Nothing runs
until **Deploy Agent** is pressed.*

### Step 5 · Watch it work

![Run: timeline, preview and code](images/run-preview-timeline.png)

*The run. The activity timeline records every step with a timestamp:
verification passed, the agent **waited for human approval** before serving
the preview, and the calculator is live in the isolated sandbox preview
(8 + 6 = 14). Below, the generated code is shown file by file with Copy and
Download. The whole task took 13.3 seconds.*

---

## 5. Key features

**Workbench and agents**
- **Goal → Agent designer.** Converts a plain-language goal into an agent
  card: name, objective, knowledge sources, granted tools, restrictions,
  plan, and the exact output it will deliver.
- **Six organizations**, each with its own isolated workspace, domain
  expertise, guardrails and tool ceiling.
- **Six work types** that scope which files the agent can see, which tools it
  receives, the suggested goals and the workflow shown.
- **Live activity timeline** streaming every step as it happens.
- **Agent Control Center** showing every agent across all organizations with
  live progress.

**Output**
- **Output planning.** A question gets an answer; "summarize" gets a summary;
  "extract into a table" gets a table; "create an app" gets code with a live
  preview; "fix the errors" gets the corrected file; "change X in file Y" gets
  an edited copy. Reports are produced only when asked for.
- **Structured results**: answers, summaries, tables, severity-ranked findings
  with evidence, documents, and code in a viewer with copy and download.

**Multimodal**
- Reads **PDF, DOCX, TXT, Markdown, CSV, Excel, JSON, source code and images**.
- **Automatic text/vision routing**: each task is classified and sent to the
  reasoning engine or the vision engine, and the decision is shown.
- **Multimodal packages** combine documents, sensor data and photographs in
  one analysis (e.g. an inspection report + a pump photo + a sensor log).

**Quality**
- **Verification** of every generated app: syntax, wiring, a real click test,
  and layout.
- **Automatic repair** of common defects, then re-verification.
- **Date-aware data analysis**: date comparisons are computed by code, not
  guessed by the model.

**Control and safety**
- **Permissions enforced on the server**, not only in the UI.
- **Human approval gate** for high-impact actions (deploy, delete).
- **Isolated sandbox** for generated code; previews served in an isolated
  origin.
- **Append-only audit trail**, filterable by organization.
- **No model, endpoint or credential ever reaches the browser**; errors are
  scrubbed.

---

## 6. System architecture

```
┌──────────────────────────────── Browser (static/index.html) ───────────────────────────────┐
│  Organization picker · Work-type picker · Goal · Agent card · Timeline · Results · Preview │
│  Control Center · Reports · Audit          (Tailwind, marked, DOMPurify, highlight.js)      │
└───────────────────────────────────────────────┬────────────────────────────────────────────┘
                                                │ JSON + Server-Sent Events
┌───────────────────────────────────── app.py (FastAPI) ─────────────────────────────────────┐
│  REST API · SSE run stream · approvals · file upload/download · previews · audit            │
└───────────────────────────────────────────────┬────────────────────────────────────────────┘
                                                │
┌──────────────────────────────────── agent.py (core) ───────────────────────────────────────┐
│  Agent designer · Output planner · Execution loop · Tool registry · Permission checks      │
│  Approval gate · Verification + repair · Output shaping · Audit trail                      │
├──────────────┬──────────────┬──────────────┬──────────────┬────────────────────────────────┤
│  sectors.py  │  editor.py   │  smoke.py    │  models.py   │  storage/orgs/<org>/            │
│  orgs, work  │  file edits  │  click test, │  model layer │  per-organization workspace,   │
│  types,      │  (tables,    │  layout      │  (text/vision│  reports; sandbox; audit log   │
│  guardrails  │  DOCX, text) │  check       │  engines)    │                                │
└──────────────┴──────────────┴──────────────┴──────┬───────┴────────────────────────────────┘
                                                    │ OpenAI-compatible API
                                        ┌───────────┴────────────┐
                                        │   Inference engine      │
                                        │   open-weight models:   │
                                        │   reasoning + vision    │
                                        └─────────────────────────┘
```

### Components

| Component | Responsibility |
|---|---|
| **UI** (`static/index.html`) | Single-page workbench. All libraries are bundled in `static/vendor`, so it loads without external assets. |
| **API server** (`app.py`) | FastAPI application: REST endpoints, Server-Sent Events for live runs, file handling, isolated previews. |
| **Agent core** (`agent.py`) | Designs agents, plans the output, runs the tool-calling loop, enforces permissions and approvals, verifies and repairs builds, shapes results, writes the audit trail. |
| **Organization model** (`sectors.py`) | The six organizations, their prompts and guardrails, tool ceilings, work types, workflows and suggested goals. |
| **File editor** (`editor.py`) | Edits CSV/Excel through explicit operations, DOCX paragraph by paragraph, and text files, always writing a new copy. |
| **Behaviour checks** (`smoke.py`) | Runs generated web apps in a sandbox, clicks their controls, and checks results and keypad layout. |
| **Model layer** (`models.py`) | The only module that knows the engine: capability tiers, text/vision routing, availability, and scrubbing of engine details from any message. |

### Model layer

Everything in Citadel asks for a **capability tier**, never a concrete model:

| Tier | Public name | Handles |
|---|---|---|
| `reasoning` | Citadel Reasoning Engine v1 | documents, data, code, reports, agent planning |
| `vision` | Citadel Vision Engine v1 | photographs, scans, diagrams, drawings |

The endpoint and the model behind each tier are configured in the
environment (see [Configuration](#17-configuration)). Because the layer speaks
the widely used OpenAI-compatible protocol, the same code runs against any
compatible inference server serving open-weight models, without changes.

**Text/vision routing** (`classify_work`) decides per task, in this order:
1. the tool itself (image analysis always uses the vision engine),
2. whether the agent holds any image-capable tool,
3. image files in scope,
4. visual language in the goal,
5. otherwise the reasoning engine.

### Engine reliability

The model layer and agent loop handle the ways model calls go wrong:

| Situation | Handling |
|---|---|
| The engine writes its private reasoning into the answer (`<think>` blocks) | stripped before anything is shown or saved |
| Tool-call arguments come back as malformed JSON | history is rebuilt from the workbench's own parse, and the agent is asked to retry that call |
| Large file bodies inside tool calls break requests | code is never passed through tool calls: the agent sends only file paths and specs, and each file is generated separately |
| Conversation grows past the context window | file bodies already written are replaced with a short stub in the history |
| The engine is rate-limited | the call is retried with back-off (honouring `Retry-After`) before an error is reported |
| The engine is unreachable or returns an error | a plain message is shown; engine details are scrubbed |
| "Overdue", "before", "after" questions | today's date is given in every prompt, and data tools compute date comparisons in code |

---

## 7. How a request flows

```
 1. Operator picks organization + work type, types a goal
 2. POST /api/propose
      ├─ work type validated for the organization
      ├─ coding goals outside a Code-capable work type are refused with guidance
      ├─ Agent Designer (reasoning engine) proposes name, knowledge, tools, plan
      ├─ Output Planner decides the deliverable (answer, table, code, edit…)
      └─ tools trimmed to the least privilege that deliverable needs
 3. Agent card shown: knowledge · tools · restricted · plan · OUTPUT
 4. Operator clicks Deploy → POST /api/run (Server-Sent Events)
      ├─ server re-validates the spec (the browser is not trusted)
      ├─ modality routed (text or vision)
      └─ loop, up to 14 steps:
           reasoning engine chooses a tool
           → permission check (granted? inside the work type's file scope?)
           → approval gate if the tool is high-risk
           → tool runs on the server, result fed back
 5. Deliverable produced
      ├─ code / fix / edit  → files returned directly
      ├─ answer / summary / table / findings / document → one shaping pass
      └─ full report → structured report, saved to the organization's reports
 6. Timeline, result and preview update live; every step written to the audit log
```

The [Walkthrough](#4-walkthrough) screenshots show these steps in the UI: the goal, the agent card, and the run.

**Live timeline events**: `run_start`, `route`, `thinking`, `plan`,
`tool_start`, `tool_end`, `denied`, `approval_required`, `approval_result`,
`preview`, `synthesizing`, `output`, `answer`, `done`, `error`.

---

## 8. Organizations and work types

### Organizations

Each organization has its own workspace folder, domain prompt, guardrails and
**tool ceiling** (the maximum tools any of its agents may hold).

| Organization | Focus | Notable guardrail |
|---|---|---|
| 💻 **IT / Software** | build, fix and review software | builds browser apps unless another language is named |
| 💰 **Financial Services** | report analysis, variances, internal review flags | never gives investment advice or compliance conclusions |
| 🏭 **Manufacturing** | inspection packages, spec conformance | separates observed from inferred; cites image/page/reading |
| 🏗️ **Construction** | project documents, schedules, site photos | flags safety observations for a qualified officer; never certifies a site |
| 🏥 **Healthcare Organization** | equipment records, maintenance logs | administrative only; no clinical interpretation or diagnosis |
| 🌐 **Others** | any task, any file type | answers from general knowledge when the request is not about files |

Universal rules for every organization: work only on the organization's own
workspace, never invent a finding, cite the source file, deliver exactly what
was asked.

### Work types

| Work type | Files in scope | Tools | Available in |
|---|---|---|---|
| 💻 **Code** | source code, HTML/CSS, JSON, YAML, Markdown | read, scaffold, fix, verify, preview, edit, report | IT, Others |
| 📄 **Documents** | PDF, DOCX, TXT, MD | read, edit, report | all |
| 📊 **Data** | CSV, XLSX, XLS, JSON | analyze, read, edit, report | all |
| 🖼️ **Images** | PNG, JPG, WEBP, GIF, BMP | vision analysis, report | all |
| 🧩 **Multimodal package** | documents + data + images | read, vision, analyze, report | Manufacturing, Construction, Others |
| ✨ **Anything** | any file | every tool | Others |

The work type is enforced on the server: uploads of the wrong type are
rejected, the agent's file listing shows only in-scope files, and any attempt
to open an out-of-scope file is denied and logged.

Each work type has its own **workflow strip** (for example
*Find files → Read documents → Edit file → Result*). A stage lights up only
when its tool actually runs; unused stages end as "skipped".

The [Walkthrough](#4-walkthrough) shows the work-type choice in IT / Software and in
Financial Services, and a completed workflow strip.

---

## 9. The agent toolset

| Tool | Risk | What it does |
|---|---|---|
| `list_workspace_files` | read | Lists the files in scope for this session |
| `read_document` | read | Extracts text from PDF, DOCX, TXT, MD, CSV and source code |
| `analyze_image` | read | Vision-engine analysis of a photograph, scan or diagram |
| `analyze_data` | read | Profiles CSV/Excel: shape, types, sample, statistics, missing values, and date comparisons against today computed by code |
| `scaffold_project` | write | Builds a multi-file project: the agent declares file paths and specs; each file is generated separately in dependency order (HTML → CSS → JS) so IDs and names stay consistent |
| `fix_code` | write | Corrects syntax, runtime, logic and security defects in a code file; writes a fixed copy, the original is unchanged |
| `edit_file` | write | Edits a CSV, Excel, DOCX or text file as asked; writes `<name>_edited.<ext>` next to the original |
| `run_check` | read | Verifies the build and repairs known defects automatically |
| `generate_report` | write | Saves a structured Markdown report to the organization's reports |
| `deploy_preview` | **high** | Serves the built app for viewing: **requires human approval** |
| `delete_file` | **high** | Deletes a workspace file: **requires human approval** |

**Least privilege.** The designer grants only the tools the deliverable needs;
the server intersects them again with the organization's ceiling and the work
type's tool list at run time, so a tampered request cannot widen them.

---

## 10. Output planning: exactly what was asked

Before an agent runs, the **output planner** reads the goal and fixes the
deliverable. The agent card shows it ("Output: Summary + Findings") and the
agent is instructed to produce nothing else.

| Request | Deliverable |
|---|---|
| "Create a calculator" | code files only, with a live preview |
| "Create a calculator in Python" | a Python source file |
| "Fix the errors in user_service.py" | the corrected file only |
| "In transactions.csv change the sign column…" | an edited copy of the file |
| "Which expense claims have no receipt?" | a direct answer with its source |
| "Summarize these records and identify missing entries" | a summary, then findings |
| "Extract all figures into a table" | a table |
| "Draft an email to ward in-charges" | the email only |
| "Write a technical report" | a full structured report, saved |
| "Explain the difference between a process and a thread" (Others) | a free-form response |

Rules that keep output lean: next steps and metrics appear only when asked
for; "list the action items" means the items in the file, not
recommendations; yes/no questions get an answer, not a findings list.

---

## 11. Verification and automatic repair

Every generated application goes through `run_check`:

| Check | Catches |
|---|---|
| **Syntax** | Python compiles; JSON parses; JavaScript parses (`node --check`); HTML structure |
| **Safety** | `eval()`, `exec()`, `new Function()` |
| **Placeholders** | "rest of code here", "TODO: implement" |
| **Wiring** | buttons with no JavaScript; scripts that never attach handlers; element IDs looked up but missing from the page |
| **Behaviour (click test)** | the app runs against a simulated page and its visible controls are clicked: a calculator must show **15 after 7 + 8 =**; any other app must not crash and must react |
| **Visibility** | controls hidden in a closed `<dialog>`, `hidden`, `display:none`, `visibility:hidden` |
| **Layout** | a number keypad must be a grid or rows, not one long column |

**Automatic repair** (instant, no model call), then re-verification:

| Defect | Repair |
|---|---|
| `eval()` in a calculator | replaced with a built-in arithmetic evaluator that can only compute numbers |
| controls hidden in a closed dialog / hidden container | made visible |
| keypad in a single column | arranged as a 4-column grid |

Anything else is reported back to the agent to fix. Code that still fails is
delivered with a warning and **no preview**.

The run screenshot in the [Walkthrough](#4-walkthrough) shows a verified build: verification
passed, then human approval, then the live preview.

### Code-generation rules

Every file the agent writes follows the same rules:
- **Browser app by default.** "Create an app / tool / calculator" becomes a
  web app (HTML, CSS, JavaScript) that runs in the preview, unless the user
  names another language, e.g. "in Python" gives a `.py` file.
- **Complete and working.** No placeholders such as "rest of code here"; a
  calculator must have a display and a full keypad in a 4-column grid.
- **No comments or docstrings** unless the user asks for them.
- **Normal formatting.** Standard indentation and line breaks, never minified.
- **Consistent across files.** Files are generated in order (HTML, then CSS,
  then JavaScript), each seeing the ones before it, so IDs, classes and
  function names match.
- **Nothing from the internet.** No CDNs, web fonts or remote images; every
  generated app works offline.
- **No dynamic code execution.** No `eval()`, `new Function()` or `innerHTML`
  with user input.

---

## 12. File editing engine

`editor.py` never overwrites the original; it writes an edited copy beside it.

**Tables (CSV, Excel)**: the model does *not* rewrite the data. It plans
**explicit operations**, which the server applies with pandas, so rows the
user did not mention cannot change:

`rename_column` · `drop_columns` · `add_column` · `set_column` (with
conditions) · `replace_values` · `text_case` · `fill_missing` · `drop_rows` ·
`keep_rows` · `drop_duplicates` · `sort` · `reorder_columns` · `set_cells`

Formulas such as `-amount` or `round(amount * 1.18, 2)` are evaluated by a
small arithmetic parser, never executed as code. Whole numbers stay whole.

**DOCX**: paragraph and table-cell edits; styles and tables are preserved.
**Text / JSON / Markdown / code**: only the requested change; JSON is
re-validated. **PDF**: cannot be edited in place; the user is asked for the
DOCX or text version.

---

## 13. Security model

| Layer | Protection |
|---|---|
| **Organization isolation** | separate workspace per organization; a file in one is invisible to the others |
| **Work-type scope** | uploads, listings and file access limited to the work type's file types |
| **Tool ceilings** | per organization and per work type, re-checked on the server for every run |
| **Path safety** | every file path is resolved and confined to its workspace or sandbox |
| **Human approval** | deploy and delete pause the agent until a person approves or rejects |
| **Code sandbox** | generated code is tested only in a locked-down Node.js process (permission model: no file, child-process or worker access; network and process objects removed) |
| **Isolated previews** | previews are served with `Content-Security-Policy: sandbox`, so generated pages cannot act on the workbench |
| **Output sanitization** | all model-written Markdown is sanitized (DOMPurify) before display |
| **No engine exposure** | no model ID, endpoint, provider or credential is sent to the browser; error text is scrubbed |
| **Secrets** | credentials live only in the environment (`.env` locally, the host's secret settings when deployed), never in the repository |
| **Audit trail** | append-only JSON Lines log of runs, tool calls, denials, approvals, uploads and deletions |
| **Optional password** | `CITADEL_PASSWORD` enables HTTP authentication for the whole site |

---

## 14. User interface

| Area | Purpose |
|---|---|
| **Top bar** | engine status badge; engine names; tabs |
| **Organization sidebar** | pick an organization; shows running/completed status |
| **Workspace sidebar** | the organization's files for the chosen work type; upload, download, delete |
| **Organization banner** | identity, workflow strip, tools for this work type |
| **Step 2: work type** | choose the data type; Code shown as available only in IT / Others |
| **Goal** | goal box with suggested goals for the organization and work type |
| **Agent card** | objective, output, knowledge, tools, restrictions, plan; Deploy / Re-design |
| **Activity timeline** | live, time-stamped steps with a progress bar |
| **Results** | answer, summary, table, findings, document, edited file, or code viewer |
| **Preview** | the built app in an isolated frame |
| **Control Center** | every agent across organizations with status and progress |
| **Reports** | the organization's saved reports |
| **Audit** | the audit trail, for one organization or all |

Each organization has its own colour, and each organization + work type keeps
its own session (goal, agent, timeline, result) when the user switches.

The [Walkthrough](#4-walkthrough) shows each of these areas in a screenshot.

---

## 15. API reference

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | the workbench UI |
| GET | `/api/config` | engines (public names), tools, organizations and work types |
| GET | `/api/runtime` | engine status for the top bar |
| GET | `/api/files?sector=` | the organization's workspace files |
| POST | `/api/upload?sector=&work_type=` | upload files (type-checked against the work type) |
| GET | `/api/files/{name}/download?sector=` | download a workspace file |
| DELETE | `/api/files/{name}?sector=` | delete a workspace file |
| POST | `/api/propose` | `{goal, sector, work_type}` → agent card |
| POST | `/api/run` | `{spec}` → Server-Sent Events stream of the run |
| POST | `/api/approve` | `{request_id, approved}` answers an approval gate |
| GET | `/api/reports?sector=` | list reports |
| GET | `/api/reports/{name}?sector=` | read a report |
| GET | `/api/audit?sector=` | audit trail (omit `sector` for all) |
| GET | `/api/models` | engine health diagnostics (public names only) |
| GET | `/preview/{run_id}/{path}` | built app, served in an isolated origin |

---

## 16. Data and storage

```
storage/
├── orgs/<organization>/uploads/   workspace files (and *_edited copies)
├── orgs/<organization>/reports/   saved reports
├── sandbox/<run_id>/              generated apps, one folder per run (pruned after 7 days)
└── audit.jsonl                    append-only audit trail
demo_data/<organization>/          demo workspace, copied in on first start
```

A fresh installation starts with a realistic demo workspace for every
organization: financial statements, expense claims and a receipt image;
an inspection spec, sensor log and pump photograph; a project brief,
schedule, progress report and site photo; equipment service records, a
maintenance notice and an asset tag; service metrics, an error screenshot,
a vulnerable Python file and an incident postmortem; meeting notes, sales
data and a whiteboard photo.

---

## 17. Configuration

All settings come from the environment (`.env` locally; secret environment
variables when deployed). A template is provided in `.env.example`.

| Variable | Meaning |
|---|---|
| `LLM_BASE_URL` | the inference engine's OpenAI-compatible endpoint |
| `LLM_API_KEY` | the engine's access credential |
| `TEXT_MODEL` | model used for the reasoning tier |
| `VISION_MODEL` | model used for the vision tier |
| `CITADEL_PASSWORD` | optional: require a password for the whole site |
| `PORT` | port to listen on (set by hosting platforms; default 8000) |

---

## 18. Deployment

### Local

```
copy .env.example .env        # fill in the values
pip install -r requirements.txt
python -m uvicorn app:app --port 8000
```

### Docker

The workbench is packaged as a container (`Dockerfile`: Python 3.12 with
Node.js for code verification):

```
docker build -t citadel .
docker run -p 8000:8000 --env-file .env citadel
```

### Render (from GitHub)

`render.yaml` defines a Docker web service. In Render: **New → Blueprint →**
select the repository, enter the configuration values as secrets, **Apply**.
Every push to `main` redeploys.

---

## 19. Demo scenarios

| Organization / work type | Goal | What it shows |
|---|---|---|
| IT / Code | "Create a calculator." | build → verification (click test) → approval → live preview |
| IT / Code | "Fix the errors in user_service.py." | removes hard-coded secrets, SQL injection, weak hashing, `eval` |
| Financial / Data | "In transactions.csv change the sign column: + becomes CR and - becomes DR" | exact, explicit edit; original kept |
| Financial / Images | "Does the receipt total match the sum of its line items?" | vision reads a receipt and finds the mismatch |
| Manufacturing / Multimodal | "Analyze this inspection package and identify potential issues with supporting evidence." | spec + photo + sensor log correlated; critical vibration finding |
| Construction / Multimodal | "Analyze the project documents and identify potential project and safety issues." | missing edge protection seen in the site photo; slipped milestones |
| Healthcare / Data | "Which assets are overdue for service?" | date comparison computed exactly |
| Others / Anything | "Explain the difference between a process and a thread." | open-ended answer, no files needed |

---

## 20. Testing and results

**End-to-end regression (live server): 20 / 20 checks passed**, covering:
all six organizations and work types; Code limited to IT and Others;
refusal of coding outside those; wrong file types rejected; answer, edit,
free-form response, code fix, receipt vision, multimodal inspection, and
calculator build with approval and preview; and a scan of every response and
event confirming no engine or credential detail reaches the browser.

**Other verified behaviour**
- Organization isolation: a file uploaded to one organization is invisible
  to, and cannot be deleted from, another.
- Forged agent specs cannot gain tools beyond the organization and work type.
- Concurrent runs in two organizations never touch each other's files.
- Table edits checked cell by cell: only the requested cells change;
  originals stay byte-for-byte identical.
- Click test validated against known working and broken calculators;
  sandbox validated against a deliberately malicious app (no file written,
  no process started).
- Formula evaluator rejects code such as `__import__('os')`.

---

## 21. How we built it

Citadel was built in iterations. Each round was tested end to end, and every
problem found went back into the design.

| # | Stage | What was built | Problems found and fixed |
|---|---|---|---|
| 1 | **Core workbench** | FastAPI server, agent loop, 5 sector profiles, single-page UI, SSE timeline | — |
| 2 | **Agentic platform** | Goal → Agent designer, permission cards, approval gate, sandbox, Control Center, audit trail | Build agents were not granted the preview tool, so the approval gate never fired |
| 3 | **Model layer** | Capability tiers, text/vision routing, engine details kept off the browser | Routing scanned every workspace file, so an unrelated image pushed text tasks onto the vision engine; now scoped to the agent's own files and tools |
| 4 | **Robust code generation** | File-list scaffolding, dependency-ordered generation | Large HTML inside tool-call JSON broke requests; code no longer travels through tool calls |
| 5 | **Structured results** | Fixed result schema, findings with evidence, metrics, tables | Free-form answers varied every run |
| 6 | **Organization isolation** | Per-organization workspaces, tool ceilings, workflows, colours, sessions | Switching organization kept the previous organization's files and results |
| 7 | **Exactly the requested output** | Output planner, answer / summary / table / findings / document / code / fix modes | Every task was padded with metrics, next steps and reports nobody asked for |
| 8 | **File editing** | Explicit table operations, DOCX and text editing, downloads | Agents could not edit files at all; numbers turned into `-1800.0` |
| 9 | **Work types** | Documents, Data, Images, Code, Multimodal, Anything; server-side scope | — |
| 10 | **"Others" and images everywhere** | General-purpose organization; vision for every organization; general-knowledge answers | "Explain…" was treated as a summary; "action items" wrongly produced recommendations; yes/no questions produced findings |
| 11 | **Verification** | Wiring checks, sandboxed click test, visibility and layout checks, automatic repair | Generated calculators with no JavaScript, numbers hidden in a closed dialog, `eval()`, a keypad in one column, and a parser that froze the browser |
| 12 | **Security hardening** | Node permission-model sandbox, isolated preview origin, sanitized output, optional password | Generated code was able to run with full access during testing; now locked down and verified against a malicious app |
| 13 | **Deployment** | Bundled UI assets, Docker image, Render blueprint, demo-data seeding, secrets in the environment | Personal files in the workspace were excluded from the repository; engine defaults were removed from the code |

An on-device engine for fully offline operation was also prototyped. On the
available hardware (6 GB RAM, no GPU) it was too slow and memory-constrained
for a reliable demo, so it was removed from this submission and is listed
under future work.

---

## 22. Limitations and future work

**Current limitations**
- The free hosting plan sleeps when idle and resets uploaded files on each
  redeploy.
- The deployed site is open without a password unless `CITADEL_PASSWORD` is set.
- The click test deeply checks calculators; other apps are checked for
  crashes and reactions, not full correctness.

**Planned**
- Running the inference engine on the organization's own GPU server, so no
  data leaves the premises.
- User accounts and roles (operator / approver / administrator).
- Tamper-evident (hash-chained) audit log with a verification button.
- Voice notes as an input type.
- Search across the organization's own policy documents.
- Export of results to PDF and Word.

---

## 23. Codebase reference

| File | Lines | Contents |
|---|---|---|
| `agent.py` | 1,903 | agent designer, output planner, execution loop, tools, verification and repair, output shaping, approvals, audit |
| `static/index.html` | 1,539 | complete single-page UI |
| `editor.py` | 496 | table, DOCX and text editing |
| `sectors.py` | 481 | organizations, work types, tool ceilings, workflows, goals |
| `smoke.py` | 275 | sandboxed click test and layout check |
| `app.py` | 234 | FastAPI server and API |
| `models.py` | 212 | model layer, routing, availability, scrubbing |
| `Dockerfile`, `render.yaml` | 32 | container image and deployment |

**Technology**: Python 3.12, FastAPI, Uvicorn, httpx, pandas, openpyxl,
pypdf, python-docx, Pillow; Node.js (verification sandbox); Tailwind CSS,
marked, DOMPurify, highlight.js (bundled); Docker; Render.
