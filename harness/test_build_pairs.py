"""Tests for build_pairs. ALL DATA BELOW IS MADE UP for testing."""
import json
import tempfile
from pathlib import Path

from build_pairs import build_pairs, read_jsonl

SYS = {"role": "system", "content": "MADE-UP system prompt"}


def run(rid, q, answer, guard=False):
    return {"run_id": rid, "question": q, "answer": answer, "hit_guardrail": guard,
            "messages": [SYS, {"role": "user", "content": q},
                         {"role": "assistant", "content": answer}]}


TASKS = [
    {"task_id": "t01", "split": "dev", "question": "MADE-UP Q1"},
    {"task_id": "t02", "split": "dev", "question": "MADE-UP Q2"},
    {"task_id": "t03", "split": "heldout", "question": "MADE-UP Q3"},
]
RUNS = [
    run("a", "MADE-UP Q1", "right1"), run("b", "MADE-UP Q1", "right1b"),
    run("c", "MADE-UP Q1", "wrong1"), run("d", "MADE-UP Q1", "cut", guard=True),
    run("e", "MADE-UP Q2", "right2"),          # t02 has no fail -> no pair
    run("f", "MADE-UP Q3", "right3"), run("g", "MADE-UP Q3", "wrong3"),  # heldout
    run("h", "MADE-UP Q1", "wrong1"),          # fail, same text as c
]
J = [{"run_id": r, "verdict": v} for r, v in
     [("a", "pass"), ("b", "pass"), ("c", "fail"), ("d", "cutoff"),
      ("e", "pass"), ("f", "pass"), ("g", "fail"), ("h", "fail")]]


def test_basic():
    pairs, st = build_pairs(RUNS, J, TASKS)
    assert len(pairs) == 4            # 2 pass x 2 fail on t01
    assert {p["task_id"] for p in pairs} == {"t01"}   # no heldout, no t02
    assert all(p["chosen"][0]["content"].startswith("right") for p in pairs)
    assert all(p["rejected"][0]["content"] == "wrong1" for p in pairs)
    assert pairs[0]["prompt"] == [SYS, {"role": "user", "content": "MADE-UP Q1"}]
    assert st["skipped_cutoff"] == 1 and st["skipped_not_dev"] == 2


def test_cutoff_never_used_even_if_judged_fail():
    runs = [run("a", "MADE-UP Q1", "ok"), run("d", "MADE-UP Q1", "x", guard=True)]
    j = [{"run_id": "a", "verdict": "pass"}, {"run_id": "d", "verdict": "fail"}]
    assert build_pairs(runs, j, TASKS)[0] == []


def test_unparsed_never_used():
    runs = [run("a", "MADE-UP Q1", "ok"), run("u", "MADE-UP Q1", "x"),
            run("c", "MADE-UP Q1", "bad")]
    j = [{"run_id": "a", "verdict": "pass"}, {"run_id": "u", "verdict": "unparsed"},
         {"run_id": "c", "verdict": "fail"}]
    pairs, st = build_pairs(runs, j, TASKS)
    assert len(pairs) == 1 and pairs[0]["rejected"][0]["content"] == "bad"
    assert st["skipped_unparsed"] == 1
    # unparsed alone as the only "fail" gives no pair
    assert build_pairs(runs[:2], j[:2], TASKS)[0] == []


def test_join_on_task_id_and_question_fallback():
    # new-style: task_id set, question text deliberately does not match
    a = run("a", "reworded text", "right"); a["task_id"] = "t01"
    c = run("c", "other wording", "wrong"); c["task_id"] = "t01"
    # old-style: no task_id, exact question text
    b = run("b", "MADE-UP Q2", "right2")
    d = run("d", "MADE-UP Q2", "wrong2")
    j = [{"run_id": r, "verdict": v} for r, v in
         [("a", "pass"), ("c", "fail"), ("b", "pass"), ("d", "fail")]]
    pairs, _ = build_pairs([a, c, b, d], j, TASKS)
    assert sorted(p["task_id"] for p in pairs) == ["t01", "t02"]
    # a task_id pointing at a heldout task is still excluded
    h = run("h", "x", "r"); h["task_id"] = "t03"
    k = run("k", "y", "w"); k["task_id"] = "t03"
    assert build_pairs([h, k], [{"run_id": "h", "verdict": "pass"},
                                {"run_id": "k", "verdict": "fail"}], TASKS)[0] == []


def test_identical_answers_skipped():
    runs = [run("a", "MADE-UP Q1", "same"), run("c", "MADE-UP Q1", "same")]
    j = [{"run_id": "a", "verdict": "pass"}, {"run_id": "c", "verdict": "fail"}]
    assert build_pairs(runs, j, TASKS)[0] == []


def test_cap_per_task():
    pairs, _ = build_pairs(RUNS, J, TASKS, max_per_task=1)
    assert len(pairs) == 1


def test_max_pairs_at_5_samples():
    # made-up: 5 samples, 3 pass 2 fail -> 6 pairs, the most one task can give
    q = "MADE-UP Q1"
    runs = [run(f"p{i}", q, f"good{i}") for i in range(3)] + \
           [run(f"f{i}", q, f"bad{i}") for i in range(2)]
    j = [{"run_id": r["run_id"], "verdict": "pass" if r["run_id"][0] == "p" else "fail"}
         for r in runs]
    assert len(build_pairs(runs, j, TASKS)[0]) == 6


def test_file_roundtrip():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "x.jsonl"
        p.write_text(json.dumps({"a": 1}) + "\n\n")
        assert read_jsonl(p) == [{"a": 1}]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
