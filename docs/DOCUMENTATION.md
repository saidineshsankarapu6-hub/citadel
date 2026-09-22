# Citadel — Agentic AI Workbench

**Hackathon Submission Documentation**

*Revised for hackathon submission with clarified AI architecture, local model
processing terminology, and explicit separation between the self-developed
orchestration framework and the Ollama model runtime.*

### Submission Architecture Summary

| | |
|---|---|
| **Architecture** | Self-developed agentic AI orchestration framework |
| **AI Runtime** | Ollama |
| **Model Hosting** | Locally hosted models |
| **Backend** | FastAPI |
| **Deployment** | Docker-based local/controlled environment |
| **Client** | Browser-based Citadel workbench |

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

Citadel is an agentic AI workbench for organizations that need to work with
confidential material such as refinery operating logs and permits, financial
statements, inspection packages, project documents, equipment records, source code, images and spreadsheets.

Instead of operating as a conventional chatbot, Citadel provides a controlled
AI workbench in which a user selects an organization, selects the work/data
type, describes a goal in natural language, reviews a proposed agent, and
deploys it only after reviewing its permissions and expected output.

Citadel then executes the task through its backend agent framework, verifies
the generated result, requests human approval for high-impact operations, and
records important execution events in an append-only audit trail.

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

Organizations want AI to perform useful work, but confidential environments
require stronger control over how AI accesses and processes information.

The main challenges addressed by Citadel are confidentiality, least-privilege
access, trust, accountability, mixed data types, output precision,
verification, and local processing.

| Challenge | Why it matters |
|---|---|
| **Confidentiality** | Financial, medical, engineering and legal data must remain within the organization's controlled environment. |
| **Control** | AI agents that can read, write or modify files must be restricted to what the task requires. |
| **Trust** | Users need visibility into what the AI did and what it produced. |
| **Accountability** | Regulated and sensitive environments require a record of important actions. |
| **Mixed data** | Real-world work combines PDFs, spreadsheets, photographs, source code and structured data. |
| **Output precision** | Users often need a specific result such as a table, corrected file, source code or extracted information rather than a generic conversational response. |
| **Verification** | AI-generated code and file modifications need automated validation before being presented as completed work. |
| **Local processing** | Sensitive information should be processed without requiring the data to be sent to an external AI provider. |

Citadel is designed around the principle that an AI agent should receive only
the files and tools required for the requested task, while important actions
remain visible and controllable by the operator.

---

## 3. Our Solution

Citadel treats AI as a controlled digital workforce operated by the organization.

The core workflow is: **Organization → Work Type → Goal → Agent Design →
Knowledge/Tools/Permissions → Execution → Verification and Repair → Human
Approval when required → Requested Output → Audit Record.**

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

The AI processing layer runs in the backend environment. The browser is
treated as an untrusted client, while permissions, file scope and important
security checks are enforced server-side.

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

---

## 4. Walkthrough

### Step 1 — Choose the Organization

The user selects a workspace such as Oil Refinery, IT / Software, Financial
Services, Manufacturing, Construction, Healthcare or Others.

![The organization sidebar](images/organizations.png)

*The organization sidebar. Each organization has its own colour, status and
isolated workspace; the workspace list shows only files for the chosen work
type, with the accepted file types on the upload area.*

### Step 2 — Choose the Data Type

The user selects Code, Documents, Data, Images, Multimodal Package or
Anything. The selected work type controls permitted file types and available
tools.

![Work types in IT / Software](images/work-types-it.png)

*Choosing the data type in IT / Software. Each card lists exactly which file
types the agent may work on.*

![Work types in Financial Services](images/work-types-financial.png)

*The same step in Financial Services. Code is available only in IT / Software
and Others, so it is shown as unavailable with a shortcut; uploads stay locked
until a work type is chosen.*

### Step 3 — Provide a Goal

The user describes the required task in natural language, for example
creating a calculator or analyzing an inspection package for potential issues.

![Workflow, tools and goal](images/goal-and-workflow.png)

*The organization banner shows the work type's workflow (Plan → Write / fix
code → Verify → Human approval → Preview → Result) and the tools it permits;
tools marked **gated** need human approval. Suggested goals are specific to
the organization and work type.*

### Step 4 — Review the Agent

Before execution, Citadel presents the agent name, objective, knowledge
sources, files in scope, granted tools, restricted capabilities, execution
plan and exact expected output.

![The proposed agent](images/agent-card.png)

*The proposed agent: objective, the exact output it will deliver, knowledge
sources, granted tools, restricted capabilities and the execution plan.
Nothing runs until **Deploy Agent** is pressed.*

### Step 5 — Execute and Monitor

After deployment, the backend runs the agent and displays a live execution
timeline including task routing, file analysis, tool execution, verification,
approval and output generation.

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

![Run: timeline, preview and code](images/run-preview-timeline.png)

*A completed run: verification passed, the agent waited for human approval
before serving the preview, and the calculator is live in the isolated sandbox
preview. The generated code is shown file by file with Copy and Download, and
the timeline records every step with a timestamp.*

---

## 5. Key Features

- **Agentic Workbench** — Converts a user goal into an agent with controlled
  tools, execution stages, verification and a defined result.
- **Organization Isolation** — Each organization has its own workspace,
  domain-specific instructions and guardrails.
- **Work-Type Isolation** — The selected work type determines permitted file
  types, available tools, accessible workspace files, workflow stages and
  suggested goals.
- **Local AI Processing** — AI inference is designed to run through locally
  hosted models using Ollama inside the backend environment rather than
  requiring an external AI provider for inference.
- **Live Activity Timeline** — Major execution steps are displayed in real time.
- **Verification** — Generated applications and file modifications are checked
  before delivery.
- **Automatic Repair** — Known defects can be repaired and verified again where
  possible.
- **Human Approval** — High-impact operations such as deployment and deletion
  require explicit approval.
- **Audit Trail** — Important actions are recorded in an append-only audit log.

```
Goal → Agent → Tools → Execution → Verification → Result
```

---

## 6. System Architecture

The system is organized into a browser-based workbench, a FastAPI backend, an
agent core, an AI orchestration layer, Ollama, and locally hosted AI models.

**Browser → HTTP/SSE → Citadel Backend → Agent Core → Self-developed AI
Orchestration Layer → Ollama → Locally Hosted Reasoning/Vision Models.**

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

The browser does not communicate directly with the AI models. The backend
controls model access, file processing, tool execution, verification and
security enforcement.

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

Citadel separates the agent intelligence/orchestration layer from the model
runtime.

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

The self-developed AI orchestration layer determines the capability required
by a task, such as reasoning or vision, and routes the request to an
appropriate locally available model through Ollama.

This means Citadel's original contribution is the agentic orchestration,
policy, tooling, verification and workflow layer; Ollama provides the local
runtime for the selected AI models.

Model names are deployment-configurable. The documentation intentionally does
not claim that Citadel trained a foundation model from scratch.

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

Organizations supported by the documented workflow include Oil Refinery,
IT / Software, Financial Services, Manufacturing, Construction, Healthcare and Others.

Each organization has its own workspace, domain-specific instructions and
guardrails.

| Organization | Focus |
|---|---|
| **Oil Refinery** | Process unit logs, safe operating limits, inspections, permits-to-work and HSE records |
| **IT / Software** | Build, fix and review software |
| **Financial Services** | Report analysis and internal review |
| **Manufacturing** | Inspection packages and specification analysis |
| **Construction** | Project documents and site information |
| **Healthcare** | Equipment records and maintenance information |
| **Others** | General-purpose tasks |

**Oil Refinery** is listed first in the workbench. It supports Documents, Data,
Images, Multimodal package and Anything; Code is not available. Its demo
workspace contains a crude distillation unit operating log, the unit's safe
operating limits, a tank inspection report, a permit register, shift handover
notes and a pipe corrosion photograph. The refinery agent compares readings
against documented limits, flags expired or unsigned permits and reports
inspection results with evidence. It never advises bypassing a safety system
and never declares equipment safe to operate; every safety-relevant finding is
presented for a qualified engineer or shift supervisor to verify.

Work types include Code, Documents, Data, Images, Multimodal Package and
Anything. Work-type restrictions are enforced on the server.

| Work Type | Files |
|---|---|
| **Code** | Source code, HTML, CSS, JSON, YAML, Markdown |
| **Documents** | PDF, DOCX, TXT, Markdown |
| **Data** | CSV, XLSX, XLS, JSON |
| **Images** | PNG, JPG, WEBP, GIF, BMP |
| **Multimodal Package** | Documents, data and images |
| **Anything** | Any supported file |

Universal rules include working only within the organization's workspace, not
inventing findings, citing source files where applicable, and producing
exactly the requested output.

---

## 10. Agent Toolset

The documented toolset includes workspace file listing, document reading,
image analysis, data analysis, project scaffolding, code fixing, file editing,
application checks, report generation, deployment preview and file deletion.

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

Read tools retrieve or analyze information; write tools create or modify
outputs; high-risk tools such as deployment and deletion are gated for
approval.

Least privilege is enforced by the backend, so an agent cannot expand its
permissions simply by modifying a request sent from the browser.

---

## 11. Output Planning

Citadel determines the required output before execution rather than producing
unnecessary artifacts.

Examples include code files with a live preview for a calculator, a Python
source file for a Python calculator, a corrected source file after repair, an
edited CSV copy, an evidence-backed answer, a structured summary, a table, an
email, or a technical report.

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

The system aims to deliver exactly the requested output rather than adding
unrelated reports, metrics or recommendations.

---

## 12. Verification and Automatic Repair

Generated applications pass through automated verification before being
presented as completed work.

Documented checks include syntax, JSON validity, JavaScript parsing, HTML
structure, dangerous dynamic execution, placeholders, button wiring, element
IDs, application behaviour, visibility and layout.

Known defects can be automatically repaired and verified again. Generated
applications are tested inside a restricted sandbox.

---

## 13. File Editing Engine

Citadel does not overwrite the original file when performing supported edits.
For example, `transactions.csv` can produce `transactions_edited.csv`.

```
transactions.csv
        ↓
transactions_edited.csv
```

For structured data, the model produces explicit editing operations and the
backend applies those operations.

Supported operations include renaming columns, dropping columns, adding
columns, setting columns, replacing values, changing text case, filling
missing values, dropping or keeping rows, removing duplicates, sorting,
reordering columns and setting individual cells.

This design reduces the risk of the model arbitrarily rewriting an entire
dataset.

---

## 14. Security Model

- **Organization isolation** — Separate workspace for each organization.
- **Work-type scope** — File access is restricted to the selected work type.
- **Tool ceilings** — Server-side permission enforcement limits what an agent
  can execute.
- **Path safety** — File paths are confined to approved workspace locations.
- **Human approval** — High-impact operations require explicit approval.
- **Code sandbox** — Generated applications run in a restricted environment.
- **Isolated previews** — Preview applications are isolated from the workbench.
- **Output sanitization** — Model-generated Markdown is sanitized before display.
- **AI isolation** — AI models are accessed through the backend rather than
  directly from the browser.
- **Credential protection** — Sensitive configuration remains inside the
  backend environment.
- **Audit trail** — Important actions are recorded in an append-only log.

---

## 15. User Interface

The workbench UI contains an organization selector, workspace file browser,
work-type selector, goal input, agent card, activity timeline, result viewer,
application preview, Control Center, reports and audit log.

The browser is treated as an untrusted client. Important permissions and
validation checks are performed again by the backend.

The [Walkthrough](#4-walkthrough) shows these areas in screenshots.

---

## 16. API Reference

The documented application API includes endpoints for the workbench UI,
configuration, runtime status, file listing, upload/download/delete
operations, agent proposal, agent execution, approval, reports, audit records
and AI runtime status.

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

The API layer communicates with the local AI runtime through the backend. The
browser does not communicate directly with Ollama.

---

## 17. Data and Storage

The documented storage layout separates organization uploads and reports,
isolated sandbox runs, audit records and demo data.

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

Generated applications are stored in isolated sandbox directories. Temporary
sandbox data can be removed according to deployment configuration.

---

## 18. Configuration

Citadel's AI configuration is maintained in the backend environment.

The primary configuration identifies the local Ollama runtime and the locally
installed models available to Citadel.

Conceptually, the deployment uses `OLLAMA_HOST`, `REASONING_MODEL` and
`VISION_MODEL` configuration values, along with the application port and
optional backend password.

```
OLLAMA_HOST=<local-ollama-service>
REASONING_MODEL=<locally-installed-reasoning-model>
VISION_MODEL=<locally-installed-vision-model>

CITADEL_PASSWORD=<optional>
PORT=8000
```

The exact model names can be selected according to the organization's
hardware and deployment requirements.

Sensitive configuration is not exposed to the browser.

---

## 19. Deployment

Citadel can be packaged as a Docker-based application containing the Citadel
backend and Ollama runtime.

The backend contains FastAPI, the agent engine, file processing, verification
and audit functionality. Ollama provides the local model runtime.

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

The backend communicates with Ollama through the internal deployment network.
The browser communicates only with Citadel.

The deployment boundary is therefore: **User Interface → Citadel Backend →
Ollama → Local AI Models → Organization Data.**

```
User Interface
      ↓
Citadel Backend
      ↓
Ollama
      ↓
Local AI Models
      ↓
Organization Data
```

---

## 20. Demo Scenarios

- **Oil Refinery / Data** — Find expired or unsigned permits and close the
  expired ones: demonstrates date-aware analysis and controlled data editing.
- **Oil Refinery / Multimodal** — Compare the operating log with safe limits
  and the pipe photograph: demonstrates integrity-risk analysis with evidence.
- **IT / Code** — Create a calculator: demonstrates code generation,
  verification and preview.
- **IT / Code** — Fix errors in user_service.py: demonstrates automated code
  repair.
- **Financial / Data** — Change transaction signs: demonstrates controlled data
  editing.
- **Financial / Images** — Compare receipt total: demonstrates local vision
  analysis.
- **Manufacturing / Multimodal** — Analyze inspection package: demonstrates
  document, image and sensor analysis.
- **Construction / Multimodal** — Analyze project information: demonstrates
  document and image analysis.
- **Healthcare / Data** — Identify overdue assets: demonstrates date-aware data
  analysis.
- **Others / Anything** — Explain process vs thread: demonstrates a
  general-purpose AI response.

---

## 21. Testing and Results

End-to-end testing covers organization isolation, work-type restrictions,
file-type validation, agent proposal, code generation, code repair, image
analysis, multimodal analysis, data editing, approval workflows, application
preview, sandbox security, audit logging and concurrent execution.

Testing also verifies that sensitive AI runtime configuration is not exposed
to the browser.

The documented results establish that the major workflow components are
exercised end to end; performance will depend on the deployment hardware and
selected local models.

---

## 22. How We Built It

Citadel was developed iteratively, with each stage tested end to end.

Major development stages included the core workbench, agentic platform,
self-developed AI orchestration layer, Ollama-based local model integration,
code generation, structured results, organization isolation, exact output
planning, file editing, multimodal processing, verification, security
hardening and Docker deployment.

Original engineering contributions are concentrated in the agent framework,
orchestration and routing layer, policy and permissions, tool execution,
output planning, verification/repair, file editing, human approval and audit
workflow.

---

## 23. Limitations and Future Work

Current limitations include dependence on deployment hardware, significant
RAM/GPU requirements for large local models, variation in reasoning and vision
quality between Ollama models, deeper verification for calculators than
arbitrary applications, and additional infrastructure requirements for
high-concurrency workloads.

Planned improvements include GPU-optimized local inference, additional locally
hosted models, user accounts and roles, operator/approver/administrator
permissions, tamper-evident audit logs, voice input, organization-specific
policy search, PDF and Word result export, improved multimodal reasoning and
distributed inference for larger deployments.

---

## 24. Codebase Reference

- **agent.py** — Agent designer, output planner, execution loop, tools,
  verification, approvals and audit.
- **static/index.html** — Complete single-page UI.
- **editor.py** — Table, DOCX and text editing.
- **sectors.py** — Organizations, work types, tools, workflows and goals.
- **smoke.py** — Sandbox testing and layout verification.
- **app.py** — FastAPI server and application API.
- **models.py** — Local AI model integration, routing and model availability.
- **Dockerfile** — Backend container configuration.
- **docker-compose.yml** — Backend and Ollama service orchestration.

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
