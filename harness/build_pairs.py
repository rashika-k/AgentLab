"""AL-13: build DPO preference pairs from judged runs.

Reads   runs/runs.jsonl, eval/judgments.jsonl, eval/tasks.jsonl
Writes  eval/pairs.jsonl  (TRL conversational DPO format)

Rules:
- Only dev-split tasks. Held-out tasks never appear.
- chosen = a run judged "pass", rejected = a run judged "fail" on the SAME task.
- "cutoff" (guardrail hit) and "unparsed" (judge output unreadable) runs are
  never used, on either side. Only "pass" and "fail" count.
- One pair per (pass run, fail run) combination for a task, optionally capped.

What is the chosen/rejected completion? The FINAL ANSWER only, as one
assistant message: [{"role": "assistant", "content": answer}].
Why: the shared format (and TRL's conversational DPO format) wants the
completion as plain assistant messages with string content. Tool turns
have role "tool" and tool_calls, and the tool results depend on the path
taken, so the two sides would not share a prompt prefix and DPO would
compare unlike things. The cost: the model learns to prefer good final
answers, not good tool-use habits. If AL-14/15 later want trajectory
training, add a second output with full assistant turns.
"""
import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_jsonl(path):
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def prompt_of(run):
    """The system + user messages at the start of the logged conversation."""
    return [m for m in run["messages"] if m["role"] in ("system", "user")][:2]


def build_pairs(runs, judgments, tasks, max_per_task=None, seed=0):
    """Return (pairs, stats). Pure function, so it is easy to test."""
    dev = {t["task_id"]: t for t in tasks if t["split"] == "dev"}
    q_to_task = {t["question"]: t["task_id"] for t in tasks}
    verdict = {j["run_id"]: j["verdict"] for j in judgments}
    stats = {"runs": len(runs), "skipped_not_dev": 0, "skipped_cutoff": 0, "skipped_unparsed": 0,
             "skipped_unjudged": 0, "skipped_empty_answer": 0,
             "tasks_with_pairs": 0, "pairs": 0}

    passes, fails = {}, {}
    for run in runs:
        # Prefer the logged task_id; older records fall back to exact question text.
        tid = run.get("task_id") or q_to_task.get(run["question"])
        if tid not in dev:
            stats["skipped_not_dev"] += 1
            continue
        v = verdict.get(run["run_id"])
        if v is None:
            stats["skipped_unjudged"] += 1
        elif v == "unparsed":
            stats["skipped_unparsed"] += 1
        elif v == "cutoff" or run.get("hit_guardrail"):
            stats["skipped_cutoff"] += 1
        elif not (run.get("answer") or "").strip():
            stats["skipped_empty_answer"] += 1
        elif v == "pass":
            passes.setdefault(tid, []).append(run)
        elif v == "fail":
            fails.setdefault(tid, []).append(run)

    rng = random.Random(seed)
    pairs = []
    for tid in sorted(passes.keys() & fails.keys()):
        combos = [(p, f) for p in passes[tid] for f in fails[tid]
                  if p["answer"].strip() != f["answer"].strip()]
        if max_per_task is not None and len(combos) > max_per_task:
            combos = rng.sample(combos, max_per_task)
        for p, f in combos:
            pairs.append({
                "prompt": prompt_of(p),
                "chosen": [{"role": "assistant", "content": p["answer"]}],
                "rejected": [{"role": "assistant", "content": f["answer"]}],
                "task_id": tid,
            })
        if combos:
            stats["tasks_with_pairs"] += 1
    stats["pairs"] = len(pairs)
    return pairs, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=ROOT / "runs/runs.jsonl")
    ap.add_argument("--judgments", default=ROOT / "eval/judgments.jsonl")
    ap.add_argument("--tasks", default=ROOT / "eval/tasks.jsonl")
    ap.add_argument("--out", default=ROOT / "eval/pairs.jsonl")
    ap.add_argument("--max-per-task", type=int, default=None)
    a = ap.parse_args()
    pairs, stats = build_pairs(read_jsonl(a.runs), read_jsonl(a.judgments),
                               read_jsonl(a.tasks), a.max_per_task)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w") as f:
        for p in pairs:
            f.write(json.dumps(p) + "\n")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
