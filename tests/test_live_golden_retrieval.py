"""The brief's small golden set: 8 questions, each with the expected answer and the unit it should cite.
Reports counts (not percentages) and fails on any miss."""
import json

from api import search, store
from tests.conftest import live

GOLDEN = json.loads((store.SEED.parent / "golden" / "retrieval_set.json").read_text())


@live
def test_golden_retrieval_set():
    store.reset()
    misses = []
    for q in GOLDEN["questions"]:
        r = search.search(q["role"], q["question"])
        cited = sorted(u["id"] for u in r["units"])
        texts = sorted(u["text"] for u in r["units"])
        if q["cite"]:
            ok = cited == sorted(q["cite"]) and texts == sorted(q["expected_answer"])
        else:
            ok = r["outcome"] == "no_answer" and not cited and r["message"] == GOLDEN["decline_message"]
        if not ok:
            misses.append((q["id"], r["outcome"], cited))
    n = len(GOLDEN["questions"])
    print(f"golden retrieval: {n - len(misses)} of {n} correct; misses: {misses}")
    assert not misses
