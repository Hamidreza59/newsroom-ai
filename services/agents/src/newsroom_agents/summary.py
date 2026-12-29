"""Short, human-readable run notes for the daily notification email."""

from __future__ import annotations

import json
from pathlib import Path

from newsroom_agents.guardrails import GuardrailLog

MAX_TITLES = 3


def _titles(details: list[str]) -> str:
    shown = "; ".join(f"'{d}'" for d in details[:MAX_TITLES])
    return shown + (f"; and {len(details) - MAX_TITLES} more" if len(details) > MAX_TITLES else "")


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def run_notes(guard: GuardrailLog) -> list[str]:
    by_rule: dict[str, list[str]] = {}
    for e in guard.events:
        by_rule.setdefault(e.rule, []).append(e.detail)
    notes: list[str] = []
    if holiday := by_rule.get("market_holiday"):
        notes.append(f"Holiday mode: {holiday[0]}, no market recap or ticker")
    if by_rule.get("stale_market_data"):
        notes.append("Stale market data: market recap and ticker skipped")
    if swapped := by_rule.get("story_replaced"):
        notes.append(f"{_plural(len(swapped), 'story')} replaced after failing checks: "
                     f"{_titles(swapped)}")
    if fallback := by_rule.get("story_fallback"):
        notes.append(f"{_plural(len(fallback), 'story')} used fallback copy: {_titles(fallback)}")
    if by_rule.get("market_fallback"):
        notes.append("Market recap used fallback copy")
    if kept := by_rule.get("political_story_kept"):
        notes.append(f"Political content kept on air: {_titles(kept)}")
    if guard.needs_review:
        notes.append("Needs review: the video stays private until you approve it")
    return notes


def write_run_summary(guard: GuardrailLog, path: Path, show_date: str, market_mode: str,
                      holiday: str) -> None:
    notes = run_notes(guard)
    text = "Notes:\n" + "".join(f"- {n}\n" for n in notes) if notes else ""
    (path / "run_summary.json").write_text(json.dumps({
        "date": show_date, "needs_review": guard.needs_review, "market_mode": market_mode,
        "holiday": holiday, "notes": notes}, indent=2))
    (path / "run_summary.txt").write_text(text)
