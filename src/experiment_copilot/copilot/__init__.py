"""Tool Calling, JSON Pointer Evidence Verification, and Audited Chinese Rendering."""

from experiment_copilot.copilot.evidence import (
    EvidenceVerifier,
    build_verified_evidence,
    compute_evidence_digest,
    format_evidence_value,
    required_evidence_paths,
    resolve_json_pointer,
)
from experiment_copilot.copilot.render import render_decision_summary, render_warnings
from experiment_copilot.copilot.router import CopilotOrchestrator
from experiment_copilot.copilot.tools import (
    REGISTERED_TOOLS,
    ToolEnvelope,
    ToolRegistry,
    get_openai_tool_schemas,
)

__all__ = [
    "REGISTERED_TOOLS",
    "CopilotOrchestrator",
    "EvidenceVerifier",
    "ToolEnvelope",
    "ToolRegistry",
    "build_verified_evidence",
    "compute_evidence_digest",
    "format_evidence_value",
    "get_openai_tool_schemas",
    "render_decision_summary",
    "render_warnings",
    "required_evidence_paths",
    "resolve_json_pointer",
]
