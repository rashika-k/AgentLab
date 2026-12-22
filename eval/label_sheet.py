"""Hand-label agent outputs, blind to the judge, then compare with the judge.

  python eval/label_sheet.py            label the next unlabeled output
  python eval/label_sheet.py --report   after all 20 are labeled: compute kappa

What you see for each output: the question, the gold answer, the agent's answer.
What you do NOT see: the judge's verdict or reason (eval/judgments.jsonl is only
read to choose which runs to show, and again by --report at the very end).
Your labels are appended to eval/human_labels.jsonl, one line each. You can
quit any time (q) and resume later. Labels already saved are never shown again.
"""
import argparse
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))
from kappa import cohens_kappa, agreement_table, bootstrap_kappa_ci  # noqa: E402

N_LABELS = 20
SEED = 11  # fixed, so the same 20 runs are chosen every time
RUNS = ROOT / "runs" / "runs.jsonl"
TASKS = ROOT / "eval" / "tasks.jsonl"
JUDGMENTS = ROOT / "eval" / "judgments.jsonl"
LABELS = ROOT / "eval" / "human_labels.jsonl"


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def choose_run_ids(judgments, n=N_LABELS, seed=SEED):
    """Pick n judged runs. Skip 'cutoff' (a guardrail stop) and 'unparsed' (the
    judge reply could not be read): neither is a pass/fail verdict to compare. The order is shuffled with a fixed seed
    so it does not follow the judge's order or the task order."""
    ids = sorted({j["run_id"] for j in judgments if j["verdict"] in ("pass", "fail")})
    if len(ids) < n:
        raise SystemExit(f"Only {len(ids)} judged pass/fail runs exist, need {n}. "
                         "Run the judge (AL-10) on more runs first.")
    return random.Random(seed).sample(ids, n)


def load_items(runs_path=RUNS, tasks_path=TASKS, judgments_path=JUDGMENTS):
    """Returns (ordered list of items to label, judgments). Each item holds no judge info."""
    judgments = read_jsonl(judgments_path)
    runs = {r["run_id"]: r for r in read_jsonl(runs_path)}
    task_list = read_jsonl(tasks_path)
    by_id = {t["task_id"]: t for t in task_list}
    by_question = {t["question"]: t for t in task_list}
    items = []
    for run_id in choose_run_ids(judgments):
        run = runs.get(run_id)
        if run is None:
            raise SystemExit(f"run_id {run_id} is in judgments but not in {runs_path}")
        # Newer runs log a task_id. Older records have none, so match the exact question.
        task = by_id.get(run.get("task_id")) or by_question.get(run["question"])
        if task is None:
            raise SystemExit(f"No task matches run {run_id} (task_id or question)")
        items.append({"run_id": run_id, "task_id": task["task_id"],
                      "question": run["question"], "gold_answer": task["gold_answer"],
                      "answer": run["answer"]})
    return items, judgments


def label_session(items, labels_path=LABELS, ask=input, out=print):
    done = {r["run_id"] for r in read_jsonl(labels_path)}
    todo = [it for it in items if it["run_id"] not in done]
    out(f"{len(done)} of {len(items)} already labeled, {len(todo)} to go.")
    for it in todo:
        pos = len(items) - len(todo) + todo.index(it) + 1
        out(f"\n===== Output {pos} of {len(items)} =====")
        out(f"QUESTION:    {it['question']}")
        out(f"GOLD ANSWER: {it['gold_answer']}")
        out(f"AGENT ANSWER:\n{it['answer']}")
        while True:
            raw = ask("Is the agent answer correct? [p]ass / [f]ail / [q]uit: ").strip().lower()
            if raw in ("p", "pass", "f", "fail", "q", "quit"):
                break
            out("Please type p, f or q.")
        if raw[0] == "q":
            out("Stopped. Run the same command later to continue.")
            return False
        row = {"run_id": it["run_id"], "task_id": it["task_id"],
               "label": "pass" if raw[0] == "p" else "fail",
               "labeled_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with open(labels_path, "a") as f:
            f.write(json.dumps(row) + "\n")
    out("\nAll labeled. Now run:  python eval/label_sheet.py --report")
    return True


def report(items, judgments, labels_path=LABELS, out=print):
    human = {r["run_id"]: r["label"] for r in read_jsonl(labels_path)}
    missing = [it["run_id"] for it in items if it["run_id"] not in human]
    if missing:
        raise SystemExit(f"{len(missing)} outputs are still unlabeled. Finish labeling "
                         "before looking at the judge. That keeps your labels blind.")
    judge = {j["run_id"]: j["verdict"] for j in judgments}
    ids = [it["run_id"] for it in items]
    h = [human[i] for i in ids]
    j = [judge[i] for i in ids]
    agree = sum(x == y for x, y in zip(h, j))
    out(f"Items: {len(ids)}")
    out(f"Raw agreement: {agree}/{len(ids)} = {agree / len(ids):.2f}")
    out(f"Cohen's kappa: {cohens_kappa(h, j):.3f}")
    try:
        lo, hi, used = bootstrap_kappa_ci(h, j)
        out(f"Bootstrap 95% interval: {lo:.3f} to {hi:.3f} ({used} resamples). "
            "With 20 items this is wide: read kappa as a range.")
    except ValueError as e:
        out(f"Bootstrap interval not available: {e}")
    t = agreement_table(h, j)
    out("\n               judge=pass  judge=fail")
    for lab in ("pass", "fail"):
        out(f"human={lab}   {t[(lab, 'pass')]:>10}  {t[(lab, 'fail')]:>10}")
    out("\nDisagreements (run_id, human, judge):")
    for i, x, y in zip(ids, h, j):
        if x != y:
            out(f"  {i}  human={x}  judge={y}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--report", action="store_true", help="compute kappa (needs all labels)")
    args = ap.parse_args()
    items, judgments = load_items()
    if args.report:
        report(items, judgments)
    else:
        label_session(items)


if __name__ == "__main__":
    main()
