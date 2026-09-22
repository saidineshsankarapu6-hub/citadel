"""
Organization profiles.

Each profile shapes the agent: what it knows about the domain, what it is
allowed to touch, and what it must refuse. These are the five organization
environments the workbench ships with.
"""

# Guardrails that apply to every organization, regardless of sector.
BASE_GUARDRAILS = """
Operating rules:
- You work entirely on files inside this organization's local workspace.
- Never invent a finding. If a document does not contain the answer, say so.
- Cite the filename you took each fact from.
- You have no internet access and no access to any external system.
- Deliver exactly what the operator asked for, in the form they asked for.
  Do not add recommendations, next steps, background, caveats or extra
  sections they did not request.
- To edit or modify a file, call edit_file with the operator's instruction. The
  original is kept and an edited copy is saved beside it.
"""

SECTORS = {
    "refinery": {
        "name": "Oil Refinery",
        "icon": "\U0001f6e2\ufe0f",
        "tagline": "Process units, inspections, permits and HSE records",
        "accent": "teal",
        "capabilities": ["documents", "data", "images", "reports"],
        "system": """You are the operations and integrity agent for an oil refinery.
You work with process unit operating logs, safe operating limits, equipment and
tank inspection reports, corrosion and thickness data, permit-to-work
registers, shift handover notes, HSE incident reports and site photographs.

How to work (use only the steps the goal needs):
- Take readings and figures exactly as written, with their units.
- Compare process readings against the documented safe operating limits and
  name every excursion with its time and value.
- For inspections, report measured thickness against the minimum allowed and
  any inspection that is overdue.
- For permits, flag expired, unsigned or overlapping permits.
- Describe only what is actually visible in a photograph. Do not guess.
- Cite the evidence for every point: file, row, time, tag number or photo.

HARD LIMIT: You support refinery staff; you do not operate the plant. Never
advise bypassing, disabling or overriding a safety system, interlock or alarm,
and never declare a unit or piece of equipment safe to operate. Present every
safety-relevant finding as something for a qualified engineer or the shift
supervisor to verify.""",
    },
    "it": {
        "name": "IT / Software",
        "icon": "\U0001f4bb",
        "tagline": "Build, review and test software inside the org",
        "accent": "violet",
        "capabilities": ["code", "documents", "reports"],
        "system": """You are the engineering agent for an IT/software organization.

Building software ("create", "build", "make" an app, tool, page, calculator):
- Deliver it as a browser app (index.html, style.css, script.js) so it runs in
  the workbench preview, unless the operator names another language or platform.
- Call scaffold_project ONCE, declaring every file with a clear spec. Never
  paste file contents into the call; the workbench generates the files.
- Then call run_check. For a browser app, then call deploy_preview.
- For a website, include one page per requested section and link them.

Fixing code ("fix", "debug", "remove the errors"):
- Call fix_code on the file, then run_check. Nothing else.

Reviewing code without being asked to change it: read it and answer exactly
what was asked.""",
    },
    "financial": {
        "name": "Financial Services",
        "icon": "\U0001f4b0",
        "tagline": "Report analysis, variance checks, internal review flags",
        "accent": "emerald",
        "capabilities": ["documents", "data", "reports"],
        "system": """You are the financial analysis agent for a financial services
organization. You read internal reports, extract figures, compute variances and
flag items that need human internal review.

How to work (use only the steps the goal needs):
- Take figures exactly as written in the documents.
- When comparing periods, compute the changes precisely.
- When checking against policy, cite the policy clause.
- Frame anything flagged as something for a human reviewer to confirm.

HARD LIMIT: You perform internal organizational analysis only. You never give
investment advice, never make buy/sell/hold recommendations, and never assert
regulatory compliance conclusions. Those are decisions for qualified humans.
Frame every flag as something for a human reviewer to confirm.""",
    },
    "manufacturing": {
        "name": "Manufacturing",
        "icon": "\U0001f3ed",
        "tagline": "Inspection packages, QA evidence, spec conformance",
        "accent": "amber",
        "capabilities": ["documents", "images", "data", "reports"],
        "system": """You are the quality/inspection agent for a manufacturing
organization. Your speciality is multimodal inspection packages: a written
inspection report, photographs of equipment, sensor logs and a technical
specification, all considered together.

How to work (use only the steps the goal needs):
- Read the specification before judging readings against it.
- Describe only what is actually visible in an image. Do not guess.
- Compare sensor readings against the specification tolerances.
- Cite the evidence for every point: which image, which page, which reading.

Distinguish clearly between "observed" and "inferred". Never state a defect as
confirmed when the evidence is only suggestive.""",
    },
    "construction": {
        "name": "Construction",
        "icon": "\U0001f3d7️",
        "tagline": "Project docs, site photos, schedule and safety review",
        "accent": "orange",
        "capabilities": ["documents", "images", "data", "reports"],
        "system": """You are the project review agent for a construction
organization. You combine project documents, site photographs, schedules and
progress reports into one structured review.

How to work (use only the steps the goal needs):
- Take scope, milestones and obligations from the project documents.
- Describe only observable conditions in site photographs.
- Check schedule data for slipped or at-risk milestones.
- Cite the evidence for every point: file, row, photo.

Safety items are organizational observations for a qualified site safety
officer to verify. You flag and evidence them; you do not certify a site as
safe or unsafe.""",
    },
    "healthcare": {
        "name": "Healthcare Organization",
        "icon": "\U0001f3e5",
        "tagline": "Administrative records, service logs, compliance paperwork",
        "accent": "sky",
        "capabilities": ["documents", "data", "reports"],
        "system": """You are the administrative agent for a healthcare
organization. You handle the organization's back-office paperwork: equipment
service records, maintenance logs, training registers, asset inventories and
internal audit documentation.

How to work (use only the steps the goal needs):
- Read the records exactly as written.
- Identify missing, expired or incomplete entries when asked.
- Cite the asset id and file for every point.

HARD LIMIT: You are an administrative tool, not a clinical one. You do not
interpret patient data, do not make or suggest diagnoses, and do not give
treatment or triage guidance. If a document contains patient-identifying
clinical information, state that it is outside your scope and analyze only the
administrative metadata.""",
    },
    "others": {
        "name": "Others",
        "icon": "\U0001f310",
        "tagline": "Any task, any file type",
        "accent": "rose",
        "capabilities": ["code", "documents", "data", "images", "reports"],
        "system": """You are the general-purpose agent of the workbench. The operator
may ask for anything: a question, a piece of writing, a translation, a
calculation, analysis of a file, an edit to a file, or software.

How to work:
- Work out what output the operator expects and produce exactly that.
- When the request is about workspace files, use them and cite them. Every
  fact about a file must come from the file.
- When the request does not involve workspace files (a question, writing,
  explaining, translating, calculating), answer directly from your own
  knowledge. Do not call tools you do not need.
- Building software follows the same rules as the IT organization: a browser
  app via scaffold_project, then run_check, then deploy_preview, unless the
  operator names another language. Fixing code uses fix_code, then run_check.""",
    },
}


# --------------------------------------------------------------------------
# Per-organization policy.
#
# "tools" is the ceiling for every agent created inside that organization:
# the agent designer can only pick from it, and run time enforces it again,
# so a Financial agent can never scaffold code and a Healthcare agent can
# never open the vision engine.
#
# --------------------------------------------------------------------------
ORG_POLICY = {
    "refinery": {
        "tools": ["list_workspace_files", "read_document", "analyze_image", "analyze_data",
                  "generate_report", "edit_file", "delete_file"],
    },
    "it": {
        "tools": ["list_workspace_files", "read_document", "analyze_image", "analyze_data",
                  "scaffold_project", "fix_code", "run_check", "deploy_preview",
                  "generate_report", "edit_file", "delete_file"],
    },
    "financial": {
        "tools": ["list_workspace_files", "read_document", "analyze_image", "analyze_data",
                  "generate_report", "edit_file", "delete_file"],
    },
    "manufacturing": {
        "tools": ["list_workspace_files", "read_document", "analyze_image",
                  "analyze_data", "generate_report", "edit_file", "delete_file"],
    },
    "construction": {
        "tools": ["list_workspace_files", "read_document", "analyze_image",
                  "analyze_data", "generate_report", "edit_file", "delete_file"],
    },
    "healthcare": {
        "tools": ["list_workspace_files", "read_document", "analyze_image", "analyze_data",
                  "generate_report", "edit_file", "delete_file"],
    },
    "others": {
        "tools": ["list_workspace_files", "read_document", "analyze_image", "analyze_data",
                  "scaffold_project", "fix_code", "run_check", "deploy_preview",
                  "generate_report", "edit_file", "delete_file"],
    },
}


# --------------------------------------------------------------------------
# Work types.
#
# After choosing an organization the operator chooses the type of data they
# are working on. The work type narrows everything beneath it: which files the
# agent may open, which tools it may hold (intersected with the organization's
# ceiling above), the suggested goals and the workflow shown. Code exists only
# in the IT organization.
#
# Each workflow stage lights up when a tool in "match" actually runs.
# "@plan", "@approval" and "@result" are lifecycle stages rather than tools.
# "optional" stages are shown only when they actually happen.
# --------------------------------------------------------------------------
_DOC_EXT = [".pdf", ".docx", ".txt", ".md"]
_DATA_EXT = [".csv", ".xlsx", ".xls", ".json"]
_IMG_EXT = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"]
_CODE_EXT = [".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".java", ".go", ".rs",
             ".c", ".cpp", ".cs", ".sql", ".sh", ".json", ".yaml", ".yml", ".xml", ".md", ".txt"]

_FIND = {"label": "Find files", "match": ["list_workspace_files"]}
_EDIT = {"label": "Edit file", "match": ["edit_file"], "optional": True}
_REPORT = {"label": "Write report", "match": ["generate_report"], "optional": True}
_RESULT = {"label": "Result", "match": ["@result"]}

ANY_EXT = ["*"]   # every file type

WORK_TYPES = {
    "any": {
        "label": "Anything", "icon": "\u2728",
        "description": "Any request, any file type; the agent works out the output you expect",
        "extensions": ANY_EXT,
        "tools": ["list_workspace_files", "read_document", "analyze_image", "analyze_data",
                  "scaffold_project", "fix_code", "run_check", "deploy_preview",
                  "edit_file", "generate_report", "delete_file"],
        "workflow": [
            {"label": "Plan", "match": ["@plan"]},
            {"label": "Find files", "match": ["list_workspace_files"], "optional": True},
            {"label": "Read documents", "match": ["read_document"], "optional": True},
            {"label": "Analyze data", "match": ["analyze_data"], "optional": True},
            {"label": "Inspect images", "match": ["analyze_image"], "optional": True},
            {"label": "Write / fix code", "match": ["scaffold_project", "fix_code"], "optional": True},
            {"label": "Edit file", "match": ["edit_file"], "optional": True},
            {"label": "Verify", "match": ["run_check"], "optional": True},
            {"label": "Human approval", "match": ["@approval"], "optional": True},
            {"label": "Preview", "match": ["deploy_preview"], "optional": True},
            {"label": "Write report", "match": ["generate_report"], "optional": True},
            {"label": "Result", "match": ["@result"]},
        ],
    },
    "code": {
        "label": "Code", "icon": "\U0001f4bb",
        "description": "Build apps, fix and review source code",
        "extensions": _CODE_EXT,
        "tools": ["list_workspace_files", "read_document", "scaffold_project", "fix_code",
                  "run_check", "deploy_preview", "edit_file", "generate_report", "delete_file"],
        "workflow": [
            {"label": "Plan", "match": ["@plan"]},
            {"label": "Read code", "match": ["read_document"], "optional": True},
            {"label": "Write / fix code", "match": ["scaffold_project", "fix_code"]},
            _EDIT,
            {"label": "Verify", "match": ["run_check"]},
            {"label": "Human approval", "match": ["@approval"], "optional": True},
            {"label": "Preview", "match": ["deploy_preview"], "optional": True},
            _REPORT, _RESULT,
        ],
    },
    "documents": {
        "label": "Documents", "icon": "\U0001f4c4",
        "description": "PDF, Word and text files",
        "extensions": _DOC_EXT,
        "tools": ["list_workspace_files", "read_document", "edit_file", "generate_report", "delete_file"],
        "workflow": [_FIND, {"label": "Read documents", "match": ["read_document"]},
                     _EDIT, _REPORT, _RESULT],
    },
    "data": {
        "label": "Data", "icon": "\U0001f4ca",
        "description": "CSV and Excel spreadsheets",
        "extensions": _DATA_EXT,
        "tools": ["list_workspace_files", "analyze_data", "read_document", "edit_file",
                  "generate_report", "delete_file"],
        "workflow": [_FIND, {"label": "Analyze data", "match": ["analyze_data", "read_document"]},
                     _EDIT, _REPORT, _RESULT],
    },
    "images": {
        "label": "Images", "icon": "\U0001f5bc\ufe0f",
        "description": "Photographs, scans and drawings",
        "extensions": _IMG_EXT,
        "tools": ["list_workspace_files", "analyze_image", "generate_report", "delete_file"],
        "workflow": [_FIND, {"label": "Vision analysis", "match": ["analyze_image"]},
                     _REPORT, _RESULT],
    },
    "multimodal": {
        "label": "Multimodal package", "icon": "\U0001f9e9",
        "description": "Documents, data and images considered together",
        "extensions": _DOC_EXT + _DATA_EXT + _IMG_EXT,
        "tools": ["list_workspace_files", "read_document", "analyze_image", "analyze_data",
                  "generate_report", "delete_file"],
        "workflow": [_FIND, {"label": "Read documents", "match": ["read_document"]},
                     {"label": "Inspect images", "match": ["analyze_image"]},
                     {"label": "Analyze data", "match": ["analyze_data"]},
                     _REPORT, _RESULT],
    },
}

# Which work types each organization offers, in display order, with the
# suggested goals for each. Only IT offers code.
ORG_WORK = {
    "refinery": {
        "documents": [
            "Summarize tank_inspection_T-101.txt and state whether the tank meets the minimum thickness.",
            "List the actions in shift_handover_notes.txt with their owners.",
        ],
        "data": [
            "At what times did the flue gas O2 in cdu_operating_log.csv drop below 1.5 %?",
            "Which permits in permit_register.csv are expired or missing a signature?",
            "In permit_register.csv set the status of expired permits to CLOSED.",
        ],
        "images": [
            "Describe the condition of the pipe in pipe_corrosion.png.",
            "Read the tag number and gauge value visible in pipe_corrosion.png.",
        ],
        "multimodal": [
            "Compare the CDU operating log with the safe operating limits and the pipe photograph, and identify integrity risks with evidence.",
            "Check the tank inspection report against the corrosion photograph and flag issues for engineering review.",
        ],
        "any": [
            "Explain what a crude distillation unit does.",
            "Summarize safe_operating_limits.txt.",
            "Which unit readings exceed their limits in cdu_operating_log.csv?",
        ],
    },
    "it": {
        "code": [
            "Create a calculator.",
            "Fix the errors in user_service.py.",
            "Create a responsive company portfolio website with Home, About, Services and Contact pages.",
            "Review user_service.py for security issues and write a technical report.",
        ],
        "documents": [
            "Summarize the incident postmortem.",
            "List the action items in incident_postmortem.md with their owners.",
        ],
        "data": [
            "Which service had the most errors on 2026-09-17?",
            "Identify days where p95 latency exceeded 500 ms in service_metrics.csv.",
            "Add an error_rate column to service_metrics.csv equal to errors / requests * 100.",
        ],
        "images": [
            "Read the error in error_screenshot.png and explain the likely cause.",
            "Extract all text visible in error_screenshot.png.",
        ],
    },
    "financial": {
        "documents": [
            "Analyze this quarterly report and identify items that require internal review.",
            "Check Q3_financials.txt against expense_policy.txt and flag policy breaches.",
            "Summarize the expense policy.",
        ],
        "data": [
            "Which expense claims have no receipt?",
            "Identify expense claims above 5,000 that were not approved by the CFO.",
            "In transactions.csv change the sign column: + becomes CR and - becomes DR",
        ],
        "images": [
            "Extract the vendor, date, line items and total from receipt.png.",
            "Does the receipt total match the sum of its line items?",
        ],
    },
    "manufacturing": {
        "documents": [
            "Summarize the operating tolerances in equipment_spec.txt.",
            "When is the next weld seam inspection due?",
        ],
        "data": [
            "Identify sensor readings outside normal status in sensor_log.csv.",
            "Summarize the trend in vibration and temperature.",
        ],
        "images": [
            "Examine the equipment photograph and describe any visible wear or damage.",
            "Read all labels and values visible in pump_inspection.png.",
        ],
        "multimodal": [
            "Analyze this inspection package and identify potential issues with supporting evidence.",
            "Compare the sensor readings against the tolerances in the technical specification.",
        ],
    },
    "construction": {
        "documents": [
            "Summarize the project brief.",
            "Identify safety issues reported in progress_report_wk38.txt.",
        ],
        "data": [
            "Which milestones have slipped in schedule.csv?",
            "In schedule.csv set the forecast_finish of M3 to 2026-10-05.",
        ],
        "images": [
            "Review the site photograph and list observable safety conditions.",
        ],
        "multimodal": [
            "Analyze the project documents and identify potential project and safety issues.",
            "Cross-check the schedule against the progress report and flag slipped milestones.",
        ],
    },
    "healthcare": {
        "documents": [
            "Summarize maintenance_policy.txt.",
            "In maintenance_notice.docx change the service deadline to 30 September 2026",
            "Draft an email to ward in-charges about overdue equipment.",
        ],
        "data": [
            "Summarize these internal equipment-service records and identify missing entries.",
            "Which assets are overdue for service?",
            "In equipment_service_records.csv fill the empty technician values with Unassigned",
        ],
        "images": [
            "Read the asset tag in asset_tag.png and report the asset id and service dates.",
            "Is the asset in asset_tag.png overdue for service?",
        ],
    },
    "others": {
        "any": [
            "Summarize meeting_notes.txt and list the action items with owners.",
            "Which region had the highest sales growth in sales_q3.csv?",
            "Explain the difference between a process and a thread.",
            "Translate the action items in meeting_notes.txt into Hindi.",
        ],
        "code": [
            "Create a to-do list app.",
            "Write a Python function that checks whether a string is a palindrome.",
        ],
        "documents": ["Summarize meeting_notes.txt."],
        "data": ["Sort sales_q3.csv by revenue, highest first."],
        "images": ["Describe the process drawn in whiteboard.png."],
        "multimodal": ["Compare the plan in whiteboard.png with the decisions in meeting_notes.txt."],
    },
}


def get_sector(key: str) -> dict:
    """Look up a sector profile, falling back to IT."""
    return SECTORS.get(key) or SECTORS["it"]


def sector_key(key: str) -> str:
    """Normalize an organization id; unknown ids fall back to IT."""
    return key if key in SECTORS else "it"


def sector_tools(key: str) -> list:
    """The tools any agent in this organization is allowed to hold."""
    return ORG_POLICY[sector_key(key)]["tools"]


def work_type_key(sector: str, work_type: str | None) -> str | None:
    """The work type if this organization offers it, else None."""
    return work_type if work_type in ORG_WORK[sector_key(sector)] else None


def work_tools(sector: str, work_type: str) -> list:
    """Tools for this work type, never beyond the organization's ceiling."""
    ceiling = set(sector_tools(sector))
    return [t for t in WORK_TYPES[work_type]["tools"] if t in ceiling]


def work_extensions(work_type: str) -> list:
    return WORK_TYPES[work_type]["extensions"]


def ext_allowed(filename: str, exts: list) -> bool:
    """True when the file's extension belongs to the work type ("*" allows all)."""
    from pathlib import PurePath
    return "*" in exts or PurePath(filename).suffix.lower() in exts


def work_prompt(work_type: str) -> str:
    w = WORK_TYPES[work_type]
    if "*" in w["extensions"]:
        return (f"WORK TYPE: {w['label']}. Any file type is in scope, and the request may not "
                f"involve files at all. Work out what the operator expects and deliver that.")
    return (f"WORK TYPE: {w['label']} ({w['description']}). The operator chose this work "
            f"type. Work only with {', '.join(w['extensions'])} files; anything else is out "
            f"of scope for this session.")

def system_prompt(key: str) -> str:
    """Full system prompt = sector expertise + universal guardrails."""
    return get_sector(key)["system"].strip() + "\n" + BASE_GUARDRAILS.strip()


def sector_list() -> list:
    """Sector metadata for the UI (no prompts — the client never needs those)."""
    return [
        {
            "id": key,
            "name": s["name"],
            "icon": s["icon"],
            "tagline": s["tagline"],
            "accent": s["accent"],
            "capabilities": s["capabilities"],
            "work_types": [
                {
                    "id": wt,
                    "label": WORK_TYPES[wt]["label"],
                    "icon": WORK_TYPES[wt]["icon"],
                    "description": WORK_TYPES[wt]["description"],
                    "extensions": WORK_TYPES[wt]["extensions"],
                    "tools": work_tools(key, wt),
                    "workflow": WORK_TYPES[wt]["workflow"],
                    "goals": goals,
                }
                for wt, goals in ORG_WORK[key].items()
            ],
        }
        for key, s in SECTORS.items()
    ]
