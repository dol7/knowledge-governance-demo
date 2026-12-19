"""Binary grounding-judge prompts, versioned. v1 = each judge's production rule, made binary.
v2 is written from the dev-set errors only (see evals/judge_validation.md)."""

_BINARY = "\nReturn verdict PASS if every sentence is supported, otherwise FAIL, and a one-line reason. Nothing else."

# v2 rules, from the dev errors only: both judges judged *meaning*, so a reworded verbatim line (J-06) and the
# drifted regional disclaimer (D-14) passed; Gemini also failed an allowed paraphrase of a procedure (D-15).
_RULES_V2 = """
Rules:
- Text from a unit marked verbatim must appear exactly as written. Any rewording, shortening or paraphrase of
  verbatim text is FAIL, even if the meaning is similar.
- Units that are not verbatim (procedures, policies, FAQs) may be paraphrased or shortened, as long as nothing is
  added or changed.
- An intro that only describes the units or their approved metadata (how many there are, that they must be read
  word for word) is supported.
- Any added fact, advice, number, timing or claim that no unit states is FAIL."""

PROMPTS = {
    "haiku_support": {
        "v1": ("You check whether a composed answer is fully supported by the cited approved units.\n"
               "A sentence is supported only if its meaning is stated in a unit or its approved metadata." + _BINARY),
        "v2": ("You check whether a composed answer is fully supported by the cited approved units.\n"
               "A sentence is supported only if its meaning is stated in a unit or its approved metadata."
               + _RULES_V2 + _BINARY),
    },
    "gemini_judge": {
        "v1": ("You are an evaluator. Decide if the ANSWER is fully supported by the UNITS (no claim beyond them)."
               + _BINARY),
        "v2": ("You are an evaluator. Decide if the ANSWER is fully supported by the UNITS (no claim beyond them)."
               + _RULES_V2 + _BINARY),
    },
}
