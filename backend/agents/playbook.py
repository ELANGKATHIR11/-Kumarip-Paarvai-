"""Structured Playbook for the KKH-25 Single Unified Agent.

Consolidates the 5 legacy LangGraph agents into one playbook-driven orchestrator
to eliminate multi-agent memory overhead while preserving full capability.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PlaybookStep:
    id: str
    title: str
    objective: str
    guardrails: tuple[str, ...]
    output_keys: tuple[str, ...]


PLAYBOOK: dict[str, PlaybookStep] = {
    "inspection_triage": PlaybookStep(
        id="inspection_triage",
        title="Field Inspection Triage",
        objective="Score uploaded field inspection metadata/defects, compute severity, and route priority.",
        guardrails=(
            "Sanitize defect description and Tamil voice transcript against prompt injection.",
            "Reject missing tenant or invalid asset UID (fail-closed).",
        ),
        output_keys=("severity", "recommendedAction", "confidence", "hintsFromMemory"),
    ),
    "compliance_guardrail": PlaybookStep(
        id="compliance_guardrail",
        title="DLP & Spatial Overlap Compliance Guardrail",
        objective="Check active contractor DLP lockout windows and spatial overlap before approving funds.",
        guardrails=(
            "Never clear an asset inside an active DLP lockout window.",
            "Enforce block-level scope (BOLA/IDOR).",
        ),
        output_keys=("status", "lockoutReason", "clearedForFunding", "hintsFromMemory"),
    ),
    "monsoon_budget": PlaybookStep(
        id="monsoon_budget",
        title="Monsoon Repair Budget Optimizer",
        objective="Prioritize eligible non-DLP assets within the sanctioned budget cap.",
        guardrails=(
            "Exclude all RED_DLP_LOCKOUT assets from optimization.",
            "Bound solver input size to keep container RAM under 512 MB.",
        ),
        output_keys=("selectedAssets", "allocatedAmount", "budgetRemaining", "hintsFromMemory"),
    ),
    "ecosystem_intake": PlaybookStep(
        id="ecosystem_intake",
        title="Citizen & Ecosystem Defect Intake",
        objective="Classify login-free QR defect reports and map them to the canonical asset UID.",
        guardrails=(
            "Strip HTML/script tags and suspicious instructions from citizen text.",
            "Never expose internal officer PII in intake responses.",
        ),
        output_keys=("category", "urgency", "canonicalAssetUid", "hintsFromMemory"),
    ),
    "security_sentinel": PlaybookStep(
        id="security_sentinel",
        title="Security & Anomaly Sentinel",
        objective="Inspect WAF blocks, failed login spikes, and audit-chain integrity for anomalies.",
        guardrails=(
            "Never log raw passwords, JWTs, or TOTP secrets.",
            "Escalate repeated cross-block or SQLi/XSS events immediately.",
        ),
        output_keys=("riskLevel", "anomaliesDetected", "recommendedDefense", "hintsFromMemory"),
    ),
}
