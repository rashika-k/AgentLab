"""Tests for eval/label_sheet.py using MADE-UP data in a temp folder.
Nothing here is a real label or a real kappa. Run from inside harness/."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
import label_sheet as ls

results = []


def check(name, ok):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


tmp = Path(tempfile.mkdtemp())
# Made-up: 27 runs, 3 cutoff, 2 unparsed.
runs, tasks, judg = [], [], []
for i in range(27):
    q = f"made-up question {i}"
    runs.append({"run_id": f"r{i:02d}", "question": q, "answer": f"made-up answer {i}"})
    tasks.append({"task_id": f"t{i:02d}", "question": q, "gold_answer": f"gold {i}"})
    verdict = "unparsed" if i in (25, 26) else "cutoff" if i < 3 else ("pass" if i % 2 else "fail")
    judg.append({"run_id": f"r{i:02d}", "task_id": f"t{i:02d}", "verdict": verdict,
                 "reason": "SECRET-JUDGE-REASON", "judge_model": "fake"})
for name, rows in [("runs", runs), ("tasks", tasks), ("judg", judg)]:
    (tmp / f"{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")

items, judgments = ls.load_items(tmp / "runs.jsonl", tmp / "tasks.jsonl", tmp / "judg.jsonl")
ids = [it["run_id"] for it in items]
check("20 distinct items", len(ids) == 20 == len(set(ids)))
check("cutoff and unparsed runs excluded", not {"r00", "r01", "r02", "r25", "r26"} & set(ids))
check("same pick every time", ids == [it["run_id"] for it in
      ls.load_items(tmp / "runs.jsonl", tmp / "tasks.jsonl", tmp / "judg.jsonl")[0]])
check("items carry no judge info", all(set(it) == {"run_id", "task_id", "question",
      "gold_answer", "answer"} for it in items))

# Scripted answers: label 5, then quit. Then resume and finish.
labels = tmp / "human_labels.jsonl"
shown = []
answers = iter(["x", "p", "f", "p", "p", "f", "q"])
ls.label_session(items, labels, ask=lambda _: next(answers), out=shown.append)
check("5 labels saved, invalid input retried", len(ls.read_jsonl(labels)) == 5)
check("judge reason never shown", not any("SECRET" in s for s in shown))
shown.clear()
ls.label_session(items, labels, ask=lambda _: "p", out=shown.append)
rows = ls.read_jsonl(labels)
check("resume finishes 20, no duplicates", len(rows) == 20 and len({r["run_id"] for r in rows}) == 20)
check("saved row shape", set(rows[0]) == {"run_id", "task_id", "label", "labeled_at"})

# Report refuses while labels are missing.
labels2 = tmp / "partial.jsonl"
labels2.write_text(labels.read_text().splitlines()[0] + "\n")
try:
    ls.report(items, judgments, labels2, out=lambda s: None)
    check("report refuses when incomplete", False)
except SystemExit:
    check("report refuses when incomplete", True)

out = []
ls.report(items, judgments, labels, out=out.append)
check("report prints kappa and interval", any("Cohen's kappa" in s for s in out) and any("Bootstrap 95%" in s for s in out))

# Join paths: run with task_id (question text differs, so only the id can match),
# and an old run with no task_id (matches by exact question).
(tmp / "runs2.jsonl").write_text("\n".join(json.dumps(r) for r in [
    {"run_id": "r01", "task_id": "t01", "question": "reworded question", "answer": "a"},
    {"run_id": "r02", "question": "made-up question 2", "answer": "b"},
]) + "\n")
orig = ls.choose_run_ids
ls.choose_run_ids = lambda j, n=20, seed=11: ["r01", "r02"]
try:
    two, _ = ls.load_items(tmp / "runs2.jsonl", tmp / "tasks.jsonl", tmp / "judg.jsonl")
finally:
    ls.choose_run_ids = orig
check("join by task_id when present", two[0]["task_id"] == "t01" and two[0]["gold_answer"] == "gold 1")
check("fallback to question for old records", two[1]["task_id"] == "t02")

print(f"\n{sum(results)}/{len(results)} passed (all data above is made up)")
raise SystemExit(0 if all(results) else 1)
