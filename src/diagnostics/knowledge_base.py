"""
Local JSON-backed knowledge base with lightweight similarity search.

Logging every case is only half of "contribute to a knowledge base" —
the other half is *surfacing* a relevant prior entry when a new,
similar case comes in, instead of starting every investigation cold.
`find_similar` does that using difflib (stdlib, no ML dependency): it
scores past summaries against the new one and gives a boost to entries
that share the same failure category.

This is explicitly not semantic search — it's string similarity on
short human-written summaries, which is good enough for a support team
of any size but won't catch two differently-worded descriptions of the
same root cause. Worth knowing the limit rather than overselling it.
"""
from __future__ import annotations

import json
import os
from difflib import SequenceMatcher
from typing import Any

from .models import Classification


def _load(kb_path: str) -> dict[str, Any]:
    if os.path.exists(kb_path):
        with open(kb_path, encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            return data
    return {"entries": []}


def _save(kb_path: str, kb: dict[str, Any]) -> None:
    directory = os.path.dirname(kb_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(kb_path, "w", encoding="utf-8") as f:
        json.dump(kb, f, indent=2)


def log_entry(
    kb_path: str,
    case_id: str,
    summary: str,
    classification: Classification,
    resolution: str = "",
) -> None:
    from datetime import datetime, timezone

    kb = _load(kb_path)
    kb["entries"].append(
        {
            "case_id": case_id,
            "summary": summary,
            "category": classification.category.value,
            "severity": classification.severity.value,
            "escalated": classification.escalate,
            "resolution": resolution,
            "logged_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    _save(kb_path, kb)


def find_similar(
    kb_path: str,
    summary: str,
    category: str | None = None,
    top_n: int = 3,
    min_score: float = 0.35,
) -> list[dict[str, Any]]:
    kb = _load(kb_path)
    scored = []
    for entry in kb["entries"]:
        score = SequenceMatcher(None, summary.lower(), entry["summary"].lower()).ratio()
        if category and entry.get("category") == category:
            score += 0.15
        if score >= min_score:
            scored.append((score, entry))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [entry for _, entry in scored[:top_n]]
