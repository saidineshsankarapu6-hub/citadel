# Citadel — Agentic AI Workbench

**Project documentation**

---

## Contents

1. [Overview](#1-overview)
2. [The Problem](#2-the-problem)
3. [Our Solution](#3-our-solution)
4. [Walkthrough](#4-walkthrough)
5. [Key Features](#5-key-features)
6. [System Architecture](#6-system-architecture)
7. [AI Model Architecture](#7-ai-model-architecture)
8. [How a Request Flows](#8-how-a-request-flows)
9. [Organizations and Work Types](#9-organizations-and-work-types)
10. [Agent Toolset](#10-agent-toolset)
11. [Output Planning](#11-output-planning)
12. [Verification and Automatic Repair](#12-verification-and-automatic-repair)
13. [File Editing Engine](#13-file-editing-engine)
14. [Security Model](#14-security-model)
15. [User Interface](#15-user-interface)
16. [API Reference](#16-api-reference)
17. [Data and Storage](#17-data-and-storage)
18. [Configuration](#18-configuration)
19. [Deployment](#19-deployment)
20. [Demo Scenarios](#20-demo-scenarios)
21. [Testing and Results](#21-testing-and-results)
22. [How We Built It](#22-how-we-built-it)
23. [Limitations and Future Work](#23-limitations-and-future-work)
24. [Codebase Reference](#24-codebase-reference)

---

## 1. Overview

Citadel is an agentic AI workbench for organizations that must work with
confidential material: financial statements, inspection packages, project
documents, equipment records, source code, images, spreadsheets and other
sensitive information.

Instead of functioning as a conventional chatbot, Citadel provides each
organization with a controlled AI workbench where a user:

- chooses an **organization** such as IT, Financial Services, Manufacturing,
  Construction, Healthcare, or Others;
- chooses the **type of data** being handled, such as Code, Documents, Data,
  Images, Multimodal Package, or Anything;
- describes the required **goal** in plain language.

Citadel then designs a least-privilege AI agent for that task, shows the user
exactly what the agent is permitted to access and what it will deliver,
executes the task through the backend AI engine, verifies the result, requests
human approval before high-impact actions, and records the execution in an
append-only audit trail.

### Offline AI Architecture

Citadel uses a self-developed AI orchestration and agent framework with
Ollama-hosted AI models running locally in the backend environment.

The AI models are not accessed directly from the browser. The models run
inside the backend infrastructure, packaged and deployed with Docker. Citadel
communicates with the locally running Ollama service through the backend
application.

This architecture is designed so that confidential organizational data can
remain within the controlled deployment environment.

The browser communicates only with the Citadel backend. AI model execution,
file processing, tool execution, verification and security enforcement happen
on the server side.

---

## 2. The Problem

Organizations want AI to help with real work, but confidential environments
require stronger control over how AI accesses and processes information.

| Challenge | Why it matters |
|---|---|
| **Confidentiality** | Financial, medical, engineering and legal data must remain within the organization's controlled environment. |
| **Control** | AI agents that can read, write or modify files must be restricted to what the task requires. |
| **Trust** | Users need visibility into what the AI did and what it produced. |
| **Accountability** | Regulated and sensitive environments require a record of important actions. |
| **Mixed data** | Real-world work combines PDFs, spreadsheets, photographs, source code and structured data. |
| **Output precision** | Users often need a specific result such as a table, corrected file, source code or extracted information rather than a generic conversational response. |
| **Verification** | AI-generated code and file modifications need automated validation before being presented as completed work. |
| **Offline operation** | Sensitive information should be processed without requiring the data to be sent to an external AI provider. |

---

## 3. Our Solution

Citadel treats AI as a controlled digital workforce operated by the organization.

```
ORGANIZATION → WORK TYPE → GOAL
                     │
               Agent Designer
                     │
       ┌─────────────┼─────────────┐
   Knowledge       Tools       Permissions
  scoped files  least privilege  enforced
       └─────────────┼─────────────┘
                     │
             Agent execution loop
                     │
          Verification + repair
                     │
             Human approval
                     │
        Exactly requested output
                     │
                Audit record
```

The AI processing layer runs locally in the backend environment.

```
                    Browser
                       │
                       │ HTTP / SSE
                       ▼
                Citadel Backend
                    FastAPI
                       │
             Agent orchestration
                       │
                 AI model layer
                       │
                    Ollama
                       │
          ┌────────────┴────────────┐
          │                         │
     Reasoning Model           Vision Model
          │                         │
          └────────────┬────────────┘
                       │
                  Local Files
                       │
                Organization
                 Workspaces
```

All AI interactions are initiated by the backend. The browser never
communicates directly with the AI models.

---

## 4. Walkthrough

### Step 1 — Choose the Organization

The organization sidebar provides separate workspaces for:

- IT / Software
- Financial Services
- Manufacturing
- Construction
- Healthcare
- Others

Each organization has its own workspace, domain-specific guardrails, permitted
tools and session state.

![The organization sidebar](images/organizations.png)

*The organization sidebar. Each organization has its own colour, status and
isolated workspace; the workspace list shows only files for the chosen work
type, with the accepted file types on the upload area.*

### Step 2 — Choose the Data Type

The user selects the type of information involved in the task:

- Code
- Documents
- Data
- Images
- Multimodal Package
- Anything

The selected work type determines which files the agent can access and which
tools it can use.

![Work types in IT / Software](images/work-types-it.png)

*Choosing the data type in IT / Software. Each card lists exactly which file
types the agent may work on.*

![Work types in Financial Services](images/work-types-financial.png)

*The same step in Financial Services. Code is available only in IT / Software
and Others, so it is shown as unavailable with a shortcut; uploads stay locked
until a work type is chosen.*

### Step 3 — Provide a Goal

The user describes the desired task in natural language. For example:

> Create a calculator.

or:

> Analyze the inspection package and identify potential issues.

Citadel's agent designer converts the goal into a controlled execution plan.

![Workflow, tools and goal](images/goal-and-workflow.png)

*The organization banner shows the work type's workflow (Plan → Write / fix
code → Verify → Human approval → Preview → Result) and the tools it permits;
tools marked **gated** need human approval. Suggested goals are specific to
the organization and work type.*

### Step 4 — Review the Agent

Before execution, Citadel presents:

- Agent name
- Objective
- Knowledge sources
- Files in scope
- Granted tools
- Restricted capabilities
- Execution plan
- Exact expected output

Nothing executes until the user deploys the proposed agent.

![The proposed agent](images/agent-card.png)

*The proposed agent: objective, the exact output it will deliver, knowledge
sources, granted tools, restricted capabilities and the execution plan.
Nothing runs until **Deploy Agent** is pressed.*

### Step 5 — Execute and Monitor

The agent executes through the Citadel backend. The live timeline records
events such as:

```
Run started
↓
Task routed
↓
Files analyzed
↓
Tool executed
↓
Verification completed
↓
Approval requested
↓
Approval received
↓
Output generated
↓
Run completed
```

The AI models operate through the locally deployed Ollama service inside the
backend environment.

![Run: timeline, preview and code](images/run-preview-timeline.png)

*A completed run: verification passed, the agent waited for human approval
before serving the preview, and the calculator is live in the isolated sandbox
preview. The generated code is shown file by file with Copy and Download, and
the timeline records every step with a timestamp.*

---

## 5. Key Features

### Agentic Workbench

Citadel converts:

```
Goal → Agent → Tools → Execution → Verification → Result
```

The agent receives only the capabilities required for the requested task.

### Organization Isolation

Each organization has an isolated workspace and separate access boundaries.

### Work-Type Isolation

The selected work type determines:

- permitted file types;
- available tools;
- accessible workspace files;
- workflow stages;
- suggested goals.

### Offline AI Processing

Citadel uses locally hosted AI models through Ollama.

The AI models run in the backend environment rather than requiring an external
AI service for inference.

This allows sensitive files to remain inside the organization's controlled
deployment environment.

### Live Activity Timeline

Every major execution step is displayed in real time.

### Verification

Generated applications and file modifications are automatically checked
before being delivered.

### Automatic Repair

Known defects can be automatically repaired and verified again.

### Human Approval

High-impact operations such as deployment and deletion require explicit human
approval.

### Audit Trail

Important actions are recorded in an append-only audit log.

---

## 6. System Architecture

```
┌──────────────────────────── Browser ──────────────────────────────┐
│ Organization · Work Type · Goal · Agent · Timeline · Results       │
│ Preview · Control Center · Reports · Audit                         │
└──────────────────────────────┬────────────────────────────────────┘
                               │
                         HTTP + SSE
                               │
┌──────────────────────────────▼────────────────────────────────────┐
│                         Citadel Backend                            │
│                           FastAPI                                  │
│                                                                    │
│ REST API · File Management · SSE · Approvals · Audit              │
└──────────────────────────────┬────────────────────────────────────┘
                               │
┌──────────────────────────────▼────────────────────────────────────┐
│                         Agent Core                                 │
│                                                                    │
│ Agent Designer · Output Planner · Execution Loop                  │
│ Tool Registry · Permissions · Approval Gate                       │
│ Verification · Automatic Repair · Output Shaping                 │
└──────────────────────────────┬────────────────────────────────────┘
                               │
┌──────────────────────────────▼────────────────────────────────────┐
│                         AI Model Layer                             │
│                                                                    │
│ Self-developed AI orchestration layer                             │
│                                                                    │
│                 Ollama Local Model Runtime                         │
│                    ┌──────────┴──────────┐                         │
│                    │                     │                         │
│             Reasoning Model         Vision Model                  │
└────────────────────┬─────────────────────┬────────────────────────┘
                     │                     │
                     └──────────┬──────────┘
                                │
                         Local Docker
                          Environment
```

### Components

| Component | Responsibility |
|---|---|
| **UI** | Single-page Citadel workbench |
| **API server** | FastAPI REST API, SSE execution stream, approvals and file management |
| **Agent core** | Agent design, planning, tool execution, permissions and verification |
| **Organization model** | Organizations, work types, guardrails and workflows |
| **File editor** | CSV, Excel, DOCX and text editing |
| **Behaviour checks** | Application testing and layout verification |
| **AI model layer** | Connects Citadel's agent framework to locally running Ollama models |
| **Ollama** | Local runtime for the AI models |
| **Docker** | Packages and isolates the backend application and AI runtime environment |

---

## 7. AI Model Architecture

Citadel uses a self-developed AI orchestration layer rather than exposing an
external model provider directly to the application.

The architecture separates agent intelligence from the model runtime.

```
Citadel Agent Framework
        │
        ▼
Self-developed Model Layer
        │
        ▼
Ollama
        │
   ┌────┴─────┐
   ▼          ▼
Reasoning    Vision
Model        Model
```

The agent framework requests a capability such as **reasoning** or **vision**.

The model layer determines which locally available Ollama model should handle
the request.

The rest of Citadel does not need to know the internal implementation details
of the model.

This makes the AI architecture modular while keeping model execution inside the
backend environment.

---

## 8. How a Request Flows

1. The operator selects an organization and work type.
2. The operator enters a goal.
3. Citadel validates the organization and work type.
4. The Agent Designer creates an agent specification.
5. The Output Planner determines the required deliverable.
6. The system reduces the agent's tools to the minimum required set.
7. The user reviews the proposed agent.
8. The user deploys the agent.
9. The backend validates the agent specification again.
10. The task is routed to the appropriate locally hosted AI capability.
11. The agent executes its tool-calling loop.
12. Every tool call is checked against server-side permissions.
13. High-risk operations pause for human approval.
14. Generated results are verified.
15. Known defects are automatically repaired where possible.
16. The requested output is produced.
17. The result is returned to the browser.
18. The execution is recorded in the audit trail.

The [Walkthrough](#4-walkthrough) shows these steps in the user interface.

---

## 9. Organizations and Work Types

### Organizations

Each organization has its own workspace, domain-specific instructions and
guardrails.

| Organization | Focus |
|---|---|
| **IT / Software** | Build, fix and review software |
| **Financial Services** | Report analysis and internal review |
| **Manufacturing** | Inspection packages and specification analysis |
| **Construction** | Project documents and site information |
| **Healthcare** | Equipment records and maintenance information |
| **Others** | General-purpose tasks |

Universal rules include:

- work only within the organization's workspace;
- never invent findings;
- cite source files;
- provide exactly the requested output.

### Work Types

| Work Type | Files |
|---|---|
| **Code** | Source code, HTML, CSS, JSON, YAML, Markdown |
| **Documents** | PDF, DOCX, TXT, Markdown |
| **Data** | CSV, XLSX, XLS, JSON |
| **Images** | PNG, JPG, WEBP, GIF, BMP |
| **Multimodal Package** | Documents, data and images |
| **Anything** | Any supported file |

Work-type restrictions are enforced on the server.

---

## 10. Agent Toolset

| Tool | Risk | Function |
|---|---|---|
| `list_workspace_files` | Read | Lists files in scope |
| `read_document` | Read | Extracts document and source-code content |
| `analyze_image` | Read | Analyzes images using the local vision model |
| `analyze_data` | Read | Profiles CSV and Excel data |
| `scaffold_project` | Write | Creates multi-file projects |
| `fix_code` | Write | Fixes source-code defects |
| `edit_file` | Write | Modifies supported documents and data |
| `run_check` | Read | Verifies generated applications |
| `generate_report` | Write | Creates structured reports |
| `deploy_preview` | **High** | Serves an application preview |
| `delete_file` | **High** | Deletes a workspace file |

Least privilege is enforced by the backend.

The agent cannot expand its permissions simply by modifying a request sent from
the browser.

---

## 11. Output Planning

Citadel determines the required output before execution.

| Request | Output |
|---|---|
| Create a calculator | Code files with live preview |
| Create a calculator in Python | Python source file |
| Fix errors in a source file | Corrected file |
| Change values in a CSV | Edited copy |
| Which claims have no receipt? | Direct answer with evidence |
| Summarize records and identify missing entries | Summary and findings |
| Extract figures into a table | Table |
| Draft an email | Email |
| Write a technical report | Structured report |

The system avoids adding unnecessary reports, metrics or recommendations when
they were not requested.

---

## 12. Verification and Automatic Repair

Generated applications pass through automated verification. Checks include:

- syntax;
- JSON validity;
- JavaScript parsing;
- HTML structure;
- dangerous dynamic execution;
- placeholders;
- button wiring;
- element IDs;
- application behaviour;
- visibility;
- layout.

Known defects can be automatically repaired and verified again.

Generated applications are tested inside a restricted sandbox.

---

## 13. File Editing Engine

Citadel never overwrites the original file when performing supported edits.
For example:

```
transactions.csv
        ↓
transactions_edited.csv
```

For structured data, the model produces explicit editing operations and the
backend applies those operations. Supported operations include:

- rename column;
- drop columns;
- add column;
- set column;
- replace values;
- change text case;
- fill missing values;
- drop rows;
- keep rows;
- remove duplicates;
- sort;
- reorder columns;
- set individual cells.

This prevents the AI model from arbitrarily rewriting the entire dataset.

---

## 14. Security Model

| Layer | Protection |
|---|---|
| **Organization isolation** | Separate workspace for each organization |
| **Work-type scope** | File access restricted to selected work type |
| **Tool ceilings** | Server-side permission enforcement |
| **Path safety** | File paths confined to approved workspace locations |
| **Human approval** | High-impact operations require approval |
| **Code sandbox** | Generated applications run in a restricted environment |
| **Isolated previews** | Preview applications are isolated from the workbench |
| **Output sanitization** | Model-generated Markdown is sanitized before display |
| **AI isolation** | AI models run through the backend rather than directly in the browser |
| **Credential protection** | Sensitive configuration remains inside the backend environment |
| **Audit trail** | Important actions are recorded in an append-only log |

---

## 15. User Interface

The UI contains:

- organization selector;
- workspace file browser;
- work-type selector;
- goal input;
- agent card;
- activity timeline;
- result viewer;
- application preview;
- Control Center;
- reports;
- audit log.

The browser is treated as an untrusted client. Important permissions are
therefore validated again by the backend.

The [Walkthrough](#4-walkthrough) shows these areas in screenshots.

---

## 16. API Reference

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Workbench UI |
| GET | `/api/config` | Application configuration |
| GET | `/api/runtime` | Backend and AI runtime status |
| GET | `/api/files` | Workspace files |
| POST | `/api/upload` | Upload files |
| GET | `/api/files/{name}/download` | Download file |
| DELETE | `/api/files/{name}` | Delete file |
| POST | `/api/propose` | Generate an agent proposal |
| POST | `/api/run` | Execute an agent |
| POST | `/api/approve` | Approve or reject a high-impact action |
| GET | `/api/reports` | List reports |
| GET | `/api/reports/{name}` | Read report |
| GET | `/api/audit` | Read audit records |
| GET | `/api/models` | AI runtime status |

The API layer communicates with the local AI runtime through the backend.

The browser does not communicate directly with Ollama.

---

## 17. Data and Storage

```
storage/
├── orgs/
│   └── <organization>/
│       ├── uploads/
│       └── reports/
│
├── sandbox/
│   └── <run_id>/
│
└── audit.jsonl

demo_data/
└── <organization>/
```

Generated applications are stored in isolated sandbox directories.

Temporary sandbox data can be automatically removed according to the
deployment configuration.

---

## 18. Configuration

Citadel's configuration is maintained in the backend environment.

The primary AI configuration identifies the local Ollama runtime and the
models available to Citadel. Example configuration concept:

```
OLLAMA_HOST=<local-ollama-service>
REASONING_MODEL=<locally-installed-reasoning-model>
VISION_MODEL=<locally-installed-vision-model>

CITADEL_PASSWORD=<optional>
PORT=8000
```

The exact model names can be selected according to the organization's
hardware and deployment requirements.

The AI models are hosted locally through Ollama and are accessed by the
Citadel backend.

Sensitive configuration is never exposed to the browser.

---

## 19. Deployment

### Local Docker Deployment

Citadel can be packaged as a Docker-based application. The deployment contains:

```
Docker Environment
│
├── Citadel Backend
│   ├── FastAPI
│   ├── Agent Engine
│   ├── File Processing
│   ├── Verification
│   └── Audit
│
└── Ollama
    ├── Reasoning Model
    └── Vision Model
```

The backend communicates with Ollama through the internal Docker network.

The browser only communicates with Citadel.

This provides a clear separation between:

```
User Interface
      ↓
Citadel Backend
      ↓
Ollama
      ↓
Local AI Models
```

The architecture can therefore be deployed within an organization's controlled
infrastructure without requiring the application to send confidential files to
an external AI provider.

---

## 20. Demo Scenarios

| Organization / Work Type | Goal | Demonstrates |
|---|---|---|
| IT / Code | Create a calculator | Code generation, verification and preview |
| IT / Code | Fix errors in user_service.py | Automated code repair |
| Financial / Data | Change transaction signs | Controlled data editing |
| Financial / Images | Compare receipt total | Local vision analysis |
| Manufacturing / Multimodal | Analyze inspection package | Document, image and sensor analysis |
| Construction / Multimodal | Analyze project information | Document and image analysis |
| Healthcare / Data | Identify overdue assets | Date-aware data analysis |
| Others / Anything | Explain process vs thread | General-purpose AI response |

---

## 21. Testing and Results

End-to-end testing covers:

- organization isolation;
- work-type restrictions;
- file-type validation;
- agent proposal;
- code generation;
- code repair;
- image analysis;
- multimodal analysis;
- data editing;
- approval workflows;
- application preview;
- sandbox security;
- audit logging;
- concurrent execution.

Testing also verifies that sensitive AI runtime configuration is not exposed to
the browser.

---

## 22. How We Built It

Citadel was developed iteratively, with each stage tested end to end.

Major development stages included:

1. Core workbench
2. Agentic platform
3. Self-developed AI model orchestration layer
4. Ollama-based local model integration
5. Robust code generation
6. Structured results
7. Organization isolation
8. Exact output planning
9. File editing
10. Multimodal processing
11. Verification
12. Security hardening
13. Docker deployment

The AI architecture was designed around local model execution so that the
application can operate within a controlled backend environment.

---

## 23. Limitations and Future Work

### Current Limitations

- Model performance depends on the hardware available to the Docker deployment.
- Large AI models may require significant RAM or GPU resources.
- Different Ollama models may produce different levels of reasoning and vision quality.
- Application verification is deeper for calculators than for arbitrary applications.
- The current deployment may require additional infrastructure for high-concurrency workloads.

### Planned Improvements

- GPU-optimized local inference;
- additional locally hosted AI models;
- user accounts and roles;
- operator / approver / administrator permissions;
- tamper-evident audit logs;
- voice input;
- organization-specific policy search;
- PDF and Word result export;
- improved multimodal reasoning;
- distributed inference for larger deployments.

---

## 24. Codebase Reference

| File | Responsibility |
|---|---|
| `agent.py` | Agent designer, output planner, execution loop, tools, verification, approvals and audit |
| `static/index.html` | Complete single-page UI |
| `editor.py` | Table, DOCX and text editing |
| `sectors.py` | Organizations, work types, tools, workflows and goals |
| `smoke.py` | Sandbox testing and layout verification |
| `app.py` | FastAPI server and API |
| `models.py` | Local AI model integration, routing and model availability |
| `Dockerfile` | Backend container configuration |
| `docker-compose.yml` | Backend and Ollama service orchestration |

### Technology Stack

- Python 3.12
- FastAPI
- Uvicorn
- Ollama
- Locally hosted AI models
- httpx
- pandas
- openpyxl
- pypdf
- python-docx
- Pillow
- Node.js
- Tailwind CSS
- marked
- DOMPurify
- highlight.js
- Docker

---

## Final Architecture Summary

Citadel combines a self-developed agentic AI framework with locally hosted
Ollama models.

```
                    CITADEL
                       │
              Self-developed
               Agent Framework
                       │
             ┌─────────┴─────────┐
             │                   │
        Reasoning            Vision
             │                   │
             └─────────┬─────────┘
                       │
                     Ollama
                       │
                Local AI Models
                       │
                 Docker Backend
                       │
                Organization Data
```

The key architectural principle is:

> The browser interacts with Citadel, Citadel interacts with Ollama, and Ollama
> runs the AI models locally inside the controlled backend environment.
