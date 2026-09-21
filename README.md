# Citadel — Sovereign Agentic AI Workbench

An agentic AI workbench for an organization's confidential work. It runs on
open-weight multimodal models, and every action is permission-checked,
human-approved where risky, and audited. It can run on the organization's own
machine or be deployed as a web service.

## Run on this machine

```
copy .env.example .env        # then fill in the values
pip install -r requirements.txt
python -m uvicorn app:app --port 8000
```

Open http://localhost:8000.

## Deploy on Render (from GitHub)

1. Sign in at https://render.com with this GitHub account.
2. **New → Blueprint**, then select this repository. Render reads `render.yaml`.
3. Enter the four secret values when asked (`LLM_BASE_URL`, `LLM_API_KEY`,
   `TEXT_MODEL`, `VISION_MODEL`), the same values as your `.env`.
4. **Apply.** The first build takes a few minutes; Render then shows the
   public address (`https://citadel-….onrender.com`).

Every `git push` to `main` redeploys automatically.

Notes on the free plan:
- The service sleeps after 15 minutes without visitors; the next visit wakes
  it in about a minute.
- Its disk is temporary: uploads, builds and the audit log reset on each
  deploy or restart, and the demo workspace is restored.
- The site has no password, so anyone with the address can use it.

The same `Dockerfile` also runs on any other container host.

## How it works

**Organization → work type → goal.** Pick an organization (IT, Financial,
Manufacturing, Construction, Healthcare, Others). Then pick the type of data
(Code, Documents, Data, Images, Multimodal package, or Anything), then give a goal.
The work type decides which files the agent can see, which tools it gets and
what it is told to work on. Code is available only in IT and Others.

**Goal → agent.** The workbench designs a least-privilege agent (knowledge,
tools, restrictions, plan) and shows the output it will deliver before it runs.

**Exactly the requested output.** A question gets an answer, "summarize" gets
a summary, "create an app" gets code with a live preview, "fix the errors"
gets the corrected file, and "change X in a file" gets an edited copy. The
original is never overwritten. A full report is produced only when you ask
for one.

**Verified builds.** Every generated app is checked for valid code, buttons
wired to its script, working behaviour (a calculator must show 15 after
7 + 8 =) and a proper keypad layout. Common mistakes (`eval`, controls hidden
in a closed dialog, a keypad in one long column) are repaired automatically;
anything else goes back to the agent to fix.

**Controls.**
- Organizations and work types are isolated.
- Tool permissions are enforced on the server, not only in the UI.
- Human approval is required before deploy or delete.
- Generated code is tested only in a locked-down Node sandbox (no file,
  process or network access), and previews are served in an isolated origin.
- Model output is sanitized before it is shown.
- The audit log is append-only.
- The UI is served with all its assets; the browser never sees a model,
  provider, endpoint or key.

## Layout

| File | Role |
|---|---|
| `app.py` | HTTP API and UI server |
| `agent.py` | agent loop, tools, output planning, verification, approvals, audit |
| `models.py` | the only place the engine is named; configured from the environment |
| `sectors.py` | organizations, work types, tool ceilings, workflows |
| `editor.py` | file editing (tables through explicit operations, DOCX, text) |
| `smoke.py` | behaviour and layout checks for generated web apps |
| `static/` | single-page UI and its libraries |
| `demo_data/` | demo workspace copied in on first start |
| `Dockerfile`, `render.yaml` | container image and Render deployment |
