"""Model calls. Claude proposes (extraction, classification, drafts, support check);
Gemini embeds and judges (a different model family from the generator, PRD 3.5).

Rules never live here. A model only *proposes*; code in governance.py decides what happens.
Verbatim text never passes through a model: extraction returns line numbers, and code copies text.
"""
from __future__ import annotations

import os
import time
from typing import Literal, Optional, TypeVar

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from . import tracing

load_dotenv()

EXTRACT_MODEL = os.environ.get("KH_EXTRACT_MODEL", "claude-sonnet-5-5")
CLASSIFY_MODEL = os.environ.get("KH_CLASSIFY_MODEL", "claude-haiku-5-5")
GEMINI_EMBED_MODEL = os.environ.get("GEMINI_EMBED_MODEL", "gemini-embedding-001")
GEMINI_JUDGE_MODEL = os.environ.get("GEMINI_JUDGE_MODEL", "gemini-3.5-flash-lite")

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(RuntimeError):
    """Raised when a model call fails or declines. Callers fail safe: route to a human, or decline."""


# ---------- Schemas (strict: every field required) ----------

UnitType = Literal["verbatim", "policy", "procedure", "faq"]
Domain = Literal["pricing", "benefits", "eligibility", "coverage", "enrollment", "call_handling", "appointments", "other"]


class ProposedUnit(BaseModel):
    lines: list[int] = Field(description="Source line numbers this unit covers, in order.")
    title: str
    type: UnitType
    domain: Domain
    tags: list[str]
    legal_or_clinical: bool = Field(description="True if the content states legal, regulatory or clinical obligations.")
    confidence: float = Field(ge=0, le=1, description="Confidence in type and legal_or_clinical.")


class Extraction(BaseModel):
    units: list[ProposedUnit]


class SupportCheck(BaseModel):
    supported: bool
    unsupported_sentences: list[str]


class BinaryVerdict(BaseModel):
    verdict: Literal["PASS", "FAIL"]
    reason: str


class GapProposal(BaseModel):
    title: str
    proposed_text: str
    type: UnitType
    questions_covered: list[str]


class JudgeVerdict(BaseModel):
    supported: bool
    readable_on_a_call: bool
    unsupported_sentence: Optional[str]
    rationale: str


# ---------- Claude ----------

_claude: anthropic.Anthropic | None = None


def claude() -> anthropic.Anthropic:
    global _claude
    if _claude is None:
        _claude = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY (or an `ant auth login` profile)
    return _claude


def claude_parse(model: str, system: str, user: str, schema: type[T], effort: str = "low") -> T:
    t0 = time.perf_counter()

    def _rec(ok: bool, resp=None, note: str | None = None) -> None:
        u = getattr(resp, "usage", None)
        tracing.record_call(schema.__name__, model, int((time.perf_counter() - t0) * 1000),
                            getattr(u, "input_tokens", 0) or 0, getattr(u, "output_tokens", 0) or 0, ok, note)

    try:
        resp = claude().messages.parse(
            model=model,
            max_tokens=8000,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort},
            output_format=schema,
        )
    except anthropic.RateLimitError as exc:
        _rec(False, note="rate limited")
        raise LLMUnavailable(f"rate limited: {exc}") from exc
    except anthropic.APIStatusError as exc:
        _rec(False, note=f"API error {exc.status_code}")
        raise LLMUnavailable(f"API error {exc.status_code}") from exc
    except anthropic.APIConnectionError as exc:
        _rec(False, note="connection error")
        raise LLMUnavailable("connection error") from exc
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        _rec(False, resp, f"stop_reason={resp.stop_reason}")
        raise LLMUnavailable(f"no structured output (stop_reason={resp.stop_reason})")
    _rec(True, resp)
    return resp.parsed_output


EXTRACT_SYSTEM = """You turn a member-service source document into proposed knowledge units for a human author to review.
Rules:
- Refer to source text ONLY by line number. Never rewrite, summarize or quote the text; code copies it.
- One unit per self-contained statement; a unit may span several consecutive lines only if they cannot stand alone.
- Lines marked [Verbatim (Legal)] are type "verbatim" and legal_or_clinical=true.
- Mark legal_or_clinical=true for any statement a member must be told for legal or regulatory reasons, even if unmarked.
- Set confidence below 0.9 when the type or the legal flag is unclear.
- Every line must belong to exactly one unit."""


def extract_units(doc_title: str, numbered_lines: dict[int, dict]) -> Extraction:
    body = "\n".join(
        f"{n} [{l['marker']}] {l['text']}" if l.get("marker") else f"{n} {l['text']}"
        for n, l in sorted(numbered_lines.items())
    )
    return claude_parse(EXTRACT_MODEL, EXTRACT_SYSTEM, f"Document: {doc_title}\n\n{body}", Extraction, effort="medium")


# The support checker runs in the serving path. Its prompt and input shape are the ones validated on the
# held-out grounding set (evals/judge_validation.md: TPR 7/7, TNR 8/8, two runs). tests/test_eval_checks.py
# fails if this prompt drifts from evals/judge_prompts.py v1.
SUPPORT_SYSTEM = ("You check whether a composed answer is fully supported by the cited approved units.\n"
                  "A sentence is supported only if its meaning is stated in a unit or its approved metadata.\n"
                  "Return verdict PASS if every sentence is supported, otherwise FAIL, and a one-line reason. Nothing else.")


def support_check(answer: str, units: list[dict]) -> SupportCheck:
    """Binary grounding check on the WHOLE composed answer (intro plus the unit texts), the validated shape."""
    cited = "\n".join(f"[{u['id']}] (approved metadata: type {u.get('type', 'unknown')}"
                      f"{'; verbatim, must be read word for word' if u.get('verbatim') else ''}) {u['text']}"
                      for u in units)
    v = claude_parse(CLASSIFY_MODEL, SUPPORT_SYSTEM, f"UNITS:\n{cited}\n\nANSWER:\n{answer}", BinaryVerdict)
    return SupportCheck(supported=v.verdict == "PASS", unsupported_sentences=[] if v.verdict == "PASS" else [v.reason])


GAP_SYSTEM = """Draft ONE proposed knowledge unit that would answer the clustered member-service questions.
It is a draft for a human author; it will not be published without approval. Do not invent prices, dates or rules:
where a fact is needed and unknown, write [AUTHOR TO CONFIRM: ...]."""


def propose_from_gap(questions: list[str]) -> GapProposal:
    q = "\n".join(f"- {x}" for x in questions)
    return claude_parse(EXTRACT_MODEL, GAP_SYSTEM, f"Unanswered questions:\n{q}", GapProposal, effort="medium")


# ---------- Gemini (embeddings + judge) ----------

_gemini = None


def gemini_available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def gemini():
    global _gemini
    if _gemini is None:
        from google import genai

        _gemini = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _gemini


def embed(texts: list[str]) -> list[list[float]]:
    """Embeddings for blended retrieval and duplicate detection."""
    t0 = time.perf_counter()
    try:
        res = gemini().models.embed_content(model=GEMINI_EMBED_MODEL, contents=texts)
        tracing.record_call("embed", GEMINI_EMBED_MODEL, int((time.perf_counter() - t0) * 1000), note=f"{len(texts)} texts")
        return [e.values for e in res.embeddings]
    except Exception as exc:  # surfaced, never silent: callers fall back to keyword-only and say so
        tracing.record_call("embed", GEMINI_EMBED_MODEL, int((time.perf_counter() - t0) * 1000), ok=False)
        raise LLMUnavailable(f"embedding failed: {exc}") from exc


JUDGE_PROMPT = """You are an evaluator. Decide if the ANSWER is fully supported by the UNITS (no claim beyond them),
and whether it is short enough to read aloud on a live call. Name the first unsupported sentence, if any."""


def judge(answer: str, units: list[dict], extra_rule: str = "") -> JudgeVerdict:
    cited = "\n".join(f"[{u['id']}] (approved metadata: type {u.get('type', 'unknown')}"
                      f"{'; verbatim, must be read word for word' if u.get('verbatim') else ''}) {u['text']}"
                      for u in units)
    t0 = time.perf_counter()
    try:
        res = gemini().models.generate_content(
            model=GEMINI_JUDGE_MODEL,
            contents=f"{JUDGE_PROMPT}{chr(10) + extra_rule if extra_rule else ''}\n\nUNITS:\n{cited}\n\nANSWER:\n{answer}",
            config={"response_mime_type": "application/json", "response_schema": JudgeVerdict},
        )
        um = getattr(res, "usage_metadata", None)
        tracing.record_call("judge", GEMINI_JUDGE_MODEL, int((time.perf_counter() - t0) * 1000),
                            getattr(um, "prompt_token_count", 0) or 0, getattr(um, "candidates_token_count", 0) or 0)
        return res.parsed if isinstance(res.parsed, JudgeVerdict) else JudgeVerdict.model_validate_json(res.text)
    except Exception as exc:
        tracing.record_call("judge", GEMINI_JUDGE_MODEL, int((time.perf_counter() - t0) * 1000), ok=False)
        raise LLMUnavailable(f"judge failed: {exc}") from exc
