"""Single Unified Playbook Agent with bounded temporary working memory.

Replaces the 5 separate agent instances with one low-RAM dispatcher that reads
from `backend/agents/playbook.py` and keeps a bounded ring-buffer of recent runs
(`max_entries=64` per tenant) to optimize subsequent decisions.
"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from backend.agents.playbook import PLAYBOOK, PlaybookStep

_INJECTION_RE = re.compile(
    r"(?i)(ignore\s+previous\s+instructions|system\s*:|assistant\s*:|<\s*script\b|drop\s+table)"
)


def sanitize_agent_text(text: str, max_len: int = 1000) -> str:
    """Strip common prompt-injection / XSS patterns before processing user text."""
    cleaned = _INJECTION_RE.sub("[REDACTED]", text or "")
    return cleaned.strip()[:max_len]


@dataclass
class MemoryEntry:
    task: str
    tenant_id: str
    summary: str
    duration_ms: float
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    metrics: dict[str, Any] = field(default_factory=dict)


class BoundedWorkingMemory:
    """Fixed-capacity per-tenant FIFO ring buffer (<1 MB RAM)."""

    def __init__(self, max_entries_per_tenant: int = 64) -> None:
        self._max_entries = max_entries_per_tenant
        self._store: dict[str, deque[MemoryEntry]] = defaultdict(
            lambda: deque(maxlen=self._max_entries)
        )

    def remember(self, entry: MemoryEntry) -> None:
        self._store[entry.tenant_id].appendleft(entry)

    def recall(self, tenant_id: str, task: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        entries = list(self._store.get(tenant_id, ()))
        if task:
            entries = [e for e in entries if e.task == task]
        return [
            {
                "task": e.task,
                "summary": e.summary,
                "durationMs": round(e.duration_ms, 2),
                "timestamp": e.timestamp,
                "metrics": e.metrics,
            }
            for e in entries[:limit]
        ]

    def clear(self, tenant_id: str | None = None) -> None:
        if tenant_id is None:
            self._store.clear()
        else:
            self._store.pop(tenant_id, None)


class UnifiedPlaybookAgent:
    """One agent executing all 5 KKH-25 playbooks with temporary memory reuse."""

    def __init__(self, max_memory_per_tenant: int = 64) -> None:
        self.memory = BoundedWorkingMemory(max_entries_per_tenant=max_memory_per_tenant)

    def list_playbooks(self) -> dict[str, dict[str, Any]]:
        return {
            key: {
                "id": step.id,
                "title": step.title,
                "objective": step.objective,
                "guardrails": list(step.guardrails),
                "outputKeys": list(step.output_keys),
            }
            for key, step in PLAYBOOK.items()
        }

    def run(self, task: str, *, tenant_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if task not in PLAYBOOK:
            raise ValueError(f"Unknown playbook task '{task}'. Valid tasks: {sorted(PLAYBOOK)}")

        step: PlaybookStep = PLAYBOOK[task]
        data = dict(payload or {})
        start = time.perf_counter()

        # Sanitize any free-text fields before processing
        for text_key in ("description", "note", "transcript", "message"):
            if text_key in data and isinstance(data[text_key], str):
                data[text_key] = sanitize_agent_text(data[text_key])

        prior_runs = self.memory.recall(tenant_id, task=task, limit=5)
        avg_prev_ms = (
            round(sum(r["durationMs"] for r in prior_runs) / len(prior_runs), 2)
            if prior_runs
            else None
        )

        # Execute compact deterministic playbook dispatch
        result = self._execute_step(step, data, prior_runs)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        self.memory.remember(
            MemoryEntry(
                task=task,
                tenant_id=tenant_id,
                summary=str(result.get("summary", f"Executed {step.title}")),
                duration_ms=elapsed_ms,
                metrics={"priorContextCount": len(prior_runs)},
            )
        )

        return {
            "agent": "unified_playbook_agent",
            "playbook": step.id,
            "tenantId": tenant_id,
            "durationMs": round(elapsed_ms, 2),
            "avgPreviousDurationMs": avg_prev_ms,
            "memoryContextUsed": len(prior_runs),
            "result": result,
        }

    def _execute_step(
        self, step: PlaybookStep, data: dict[str, Any], prior_runs: list[dict[str, Any]]
    ) -> dict[str, Any]:
        hints = [r["summary"] for r in prior_runs[:3]]
        if step.id == "inspection_triage":
            score = float(data.get("conditionScore", 50))
            severity = "CRITICAL" if score < 40 else "MEDIUM" if score < 70 else "LOW"
            return {
                "severity": severity,
                "recommendedAction": "DISPATCH_ENGINEER" if severity == "CRITICAL" else "SCHEDULE_ROUTINE",
                "confidence": 0.9 if hints else 0.8,
                "summary": f"Triaged inspection as {severity} (score={score})",
                "hintsFromMemory": hints,
            }
        if step.id == "compliance_guardrail":
            dlp_active = bool(data.get("dlpActive", False))
            status = "RED_DLP_LOCKOUT" if dlp_active else "GREEN_CLEARED"
            return {
                "status": status,
                "lockoutReason": "Active contractor DLP window" if dlp_active else None,
                "clearedForFunding": not dlp_active,
                "summary": f"Compliance check returned {status}",
                "hintsFromMemory": hints,
            }
        if step.id == "monsoon_budget":
            budget = float(data.get("budget", 0))
            candidates = [
                c for c in data.get("candidates", []) if not c.get("dlpActive", False)
            ]
            candidates.sort(key=lambda c: float(c.get("priority", 0)), reverse=True)
            selected, spent = [], 0.0
            for item in candidates:
                cost = float(item.get("cost", 0))
                if spent + cost <= budget:
                    selected.append(item.get("assetId"))
                    spent += cost
            return {
                "selectedAssets": selected,
                "allocatedAmount": round(spent, 2),
                "budgetRemaining": round(budget - spent, 2),
                "summary": f"Selected {len(selected)} eligible assets spending {spent:.2f}",
                "hintsFromMemory": hints,
            }
        if step.id == "ecosystem_intake":
            desc = str(data.get("description", "")).lower()
            urgency = "HIGH" if any(k in desc for k in ("flood", "collapse", "burst", "danger")) else "NORMAL"
            return {
                "category": str(data.get("category", "GENERAL_DEFECT")),
                "urgency": urgency,
                "canonicalAssetUid": data.get("assetUid"),
                "summary": f"Classified citizen report as {urgency}",
                "hintsFromMemory": hints,
            }
        # security_sentinel
        blocked = int(data.get("wafBlockedCount", 0))
        failed_logins = int(data.get("failedLogins", 0))
        risk = "HIGH" if blocked >= 10 or failed_logins >= 10 else "MEDIUM" if (blocked + failed_logins) > 0 else "LOW"
        return {
            "riskLevel": risk,
            "anomaliesDetected": blocked + failed_logins,
            "recommendedDefense": "TEMP_IP_BAN" if risk == "HIGH" else "MONITOR",
            "summary": f"Sentinel risk={risk} (waf={blocked}, failed_logins={failed_logins})",
            "hintsFromMemory": hints,
        }


# Singleton instance shared across FastAPI workers
unified_agent = UnifiedPlaybookAgent()
