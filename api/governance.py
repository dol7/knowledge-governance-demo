"""Governance rules (PRD D-03, R-15, D-09). Pure functions: deterministic and testable.

R-15 fail-safe routing: a unit goes to the Legal gate if ANY of these is true:
  1. the source line is marked Verbatim (Legal);
  2. the text matches a registered verbatim (an existing verbatim unit);
  3. the unit is classified legal or clinical;
  4. classifier confidence is below the threshold;
  5. the unit's domain is pricing, benefits, eligibility, coverage or enrollment.
The author can escalate a unit but never downgrade it.
"""
from __future__ import annotations

CONFIDENCE_THRESHOLD = 0.9
LEGAL_DOMAINS = {"pricing", "benefits", "eligibility", "coverage", "enrollment"}

REJECTION_REASONS = ["wrong split", "wrong type", "not the same statement", "wrong tier", "wording altered", "other"]


def route(*, marker: str | None, text_hash: str, registered_verbatim_hashes: set[str],
          legal_or_clinical: bool, confidence: float, domain: str) -> tuple[str, list[str]]:
    """Return ('legal' | 'author', reasons). Any single reason sends it to Legal."""
    reasons: list[str] = []
    if marker and "verbatim" in marker.lower():
        reasons.append("source line marked Verbatim (Legal)")
    if text_hash in registered_verbatim_hashes:
        reasons.append("text matches a registered verbatim")
    if legal_or_clinical:
        reasons.append("classified as legal or clinical content")
    if confidence < CONFIDENCE_THRESHOLD:
        reasons.append(f"tier uncertain (confidence {confidence:.2f} < {CONFIDENCE_THRESHOLD})")
    if domain in LEGAL_DOMAINS:
        reasons.append(f"legal-sensitive domain: {domain}")
    return ("legal" if reasons else "author"), reasons


def can_change_route(current: str, requested: str) -> bool:
    """The author may escalate author -> legal, never downgrade legal -> author."""
    return not (current == "legal" and requested == "author")


def validate_reason(decision: str, reason: str | None, note: str | None) -> None:
    """D-09: an edit or reject needs one reason from the fixed list; 'other' needs a note."""
    if decision not in {"accept", "edit", "reject"}:
        raise ValueError("decision must be accept, edit or reject")
    if decision == "accept":
        return
    if reason not in REJECTION_REASONS:
        raise ValueError(f"reason required, one of: {', '.join(REJECTION_REASONS)}")
    if reason == "other" and not (note or "").strip():
        raise ValueError("reason 'other' needs a note")
