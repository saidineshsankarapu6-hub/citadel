# Citadel — Sovereign On-Premise Agentic AI Workbench

An agentic AI workbench that works on an organization's confidential files on
its own machines. It uses open-weight multimodal models, and every action is
permission-checked, human-approved where risky, and audited.

## Run on this machine

```
copy .env.example .env        # then fill in the values
pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File local_engine\setup.ps1   # once: offline engines
python -m uvicorn app:app --port 8000
```

Open http://localhost:8000.

## Deploy on a server (both engines)

Any Linux server or VM with at least 8 GB RAM and Docker: an organization's own
server, or a cloud VM.

```
git clone <this repository> citadel && cd citadel
cp .env.example .env          # fill in the values; add CITADEL_PASSWORD=<choose one>
docker compose up -d --build
```

The first start downloads the offline engines (about 6 GB), which takes a while.
The workbench is then on port 8000. `docker compose logs -f` shows progress.

- **Password.** Set `CITADEL_PASSWORD` in `.env` on any server others can
  reach. The browser then asks for it once (any username).
- **Engines.** While the server is online, the primary engine does the work.
  The offline engines take over when the server has no internet connection.
- **Data** is kept in the `citadel-data` volume and the engines in
  `ollama-models`, so both survive restarts and upgrades.

To serve only on your local network (e.g. to judges' phones on the same Wi-Fi),
run `python -m uvicorn app:app --host 0.0.0.0 --port 8000` and open
`http://<this laptop's IP>:8000` on the other device.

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

**Runtimes.** The hosted engine does the work while online. When there is no
internet connection, open-weight engines on this machine take over
automatically, with no warnings. Only one on-premise engine is kept in memory at a time, and one that
would not fit in free memory is not loaded. The browser never sees a model,
provider, endpoint or key.

**Controls.**
- Organizations and work types are isolated.
- Tool permissions are enforced on the server, not only in the UI.
- Human approval is required before deploy or delete.
- Generated code is syntax-checked and never executed; `eval` is rejected.
- Model output is sanitized before it is shown.
- The audit log is append-only.
- The UI works with no internet (all assets are served locally).

## Layout

| File | Role |
|---|---|
| `app.py` | HTTP API and UI server |
| `agent.py` | agent loop, tools, output planning, approvals, audit |
| `models.py` | the only place engines are named: routing, failover, memory guard |
| `sectors.py` | organizations, work types, tool ceilings, workflows |
| `editor.py` | file editing (tables through explicit operations, DOCX, text) |
| `static/` | single-page UI and locally served libraries |
| `local_engine/` | on-premise engine definitions and setup script |
| `storage/orgs/<org>/` | each organization's private uploads and reports |

## Hardware note

On-premise engines run on CPU. On a 6 GB laptop, text tasks take about 1–4
minutes each. The vision engine needs about 3 GB free, so close other apps
before an offline image demo. A GPU server brings this down to seconds with
no code changes.
