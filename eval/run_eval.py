"""AL-12: baseline vs compaction. Run each task N times per config, then compare.

Two commands:
  python run_eval.py run      # run the missing cells (resumable)
  python run_eval.py analyze  # pass@k and paired bootstrap, needs judgments.jsonl

A "cell" is one (task_id, sample, config). Finished cells are written to
eval/eval_cells.jsonl. If the script stops, run it again and it skips them.
"""
import argparse
import asyncio
import dataclasses
import itertools
import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "harness"))

TASKS = HERE / "tasks.jsonl"
CELLS = HERE / "eval_cells.jsonl"
JUDGMENTS = HERE / "judgments.jsonl"

# Config name -> Limits flags. AL-7 adds mask_observations, AL-8 adds
# compaction and notes_file. Both configs differ only in these flags.
CONFIGS = {
    "baseline": {},
    "compaction": {"compaction": True, "notes_file": True},
}


def load_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def load_tasks(path=TASKS, split="dev"):
    """Dev tasks only by default. The heldout tasks are kept for the final test (AL-15)."""
    return [t for t in load_jsonl(path) if t["split"] == split]


def make_limits(limits_cls, flags):
    """Build Limits for a config. Fails clearly if a flag does not exist yet."""
    names = {f.name for f in dataclasses.fields(limits_cls)}
    missing = [k for k in flags if k not in names]
    if missing:
        raise SystemExit(f"Limits has no field(s) {missing}. Merge AL-8 first.")
    return limits_cls(**flags)


def done_cells(path=CELLS):
    return {(r["task_id"], r["sample"], r["config"]) for r in load_jsonl(path)}


def pending_cells(tasks, samples, configs, done):
    """All cells not finished yet. Sample is the outer loop after task, configs
    alternate, so a partial run keeps the two configs balanced."""
    out = []
    for t in tasks:
        for s in range(samples):
            for c in configs:
                if (t["task_id"], s, c) not in done:
                    out.append((t["task_id"], t["question"], s, c))
    return out


async def run_cells(tasks, samples, configs, run_fn, limits_cls,
                    cells_path=CELLS, log_path=None, limit=None):
    """run_fn(question, limits, log_path, task_id) -> AgentResult-like with run_id lookup.
    Each cell is appended to cells_path the moment it finishes."""
    todo = pending_cells(tasks, samples, configs, done_cells(cells_path))
    if limit is not None:
        todo = todo[:limit]
    for task_id, question, sample, config in todo:
        limits = make_limits(limits_cls, CONFIGS[config])
        r = await run_fn(question, limits, log_path, task_id)
        row = {"task_id": task_id, "sample": sample, "config": config,
               "run_id": getattr(r, "run_id", None),
               "stop_reason": r.stop_reason, "steps": r.steps,
               "total_tokens": r.total_tokens, "seconds": r.seconds}
        with Path(cells_path).open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    return len(todo)


# ---------- statistics ----------

def pass_at_k(n, c, k):
    """Chance that at least one of k samples passes, given c passes out of n.
    Unbiased form: 1 - C(n-c, k) / C(n, k)."""
    if k > n:
        raise ValueError("k cannot be larger than n")
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def per_task_scores(cells, judgments, config, k):
    """task_id -> pass@k for one config. Only 'pass' counts. 'cutoff' and 'fail' are misses."""
    verdict = {j["run_id"]: j["verdict"] for j in judgments}
    counts = {}   # task_id -> [n, c]
    for r in cells:
        if r["config"] != config:
            continue
        v = verdict.get(r["run_id"])
        if v is None or v == "unparsed":
            continue   # not judged, or judge output unreadable: leave out, not a fail
        nc = counts.setdefault(r["task_id"], [0, 0])
        nc[0] += 1
        nc[1] += v == "pass"
    return {t: pass_at_k(n, c, k) for t, (n, c) in counts.items() if n >= k}


def count_excluded(cells, judgments):
    """Cells left out of pass@k: no judgment yet, or verdict 'unparsed'. Per config."""
    verdict = {j["run_id"]: j["verdict"] for j in judgments}
    out = {c: {"unjudged": 0, "unparsed": 0} for c in CONFIGS}
    for r in cells:
        v = verdict.get(r["run_id"])
        if v is None:
            out[r["config"]]["unjudged"] += 1
        elif v == "unparsed":
            out[r["config"]]["unparsed"] += 1
    return out


def paired_bootstrap(a, b, iters=10000, seed=0, alpha=0.05):
    """a, b: task_id -> score for two configs. Resample TASKS with replacement,
    the same tasks for both configs, and take mean(b) - mean(a) each time."""
    ids = sorted(set(a) & set(b))
    diffs = [b[t] - a[t] for t in ids]
    rng = random.Random(seed)
    m = len(diffs)
    if m == 0:   # no task has both configs judged yet
        return {"tasks": 0, "mean_diff": None, "ci_low": None, "ci_high": None}
    means = sorted(sum(rng.choice(diffs) for _ in range(m)) / m for _ in range(iters))
    lo = means[int(iters * alpha / 2)]
    hi = means[int(iters * (1 - alpha / 2)) - 1]
    return {"tasks": m, "mean_diff": sum(diffs) / m, "ci_low": lo, "ci_high": hi}


def analyze(cells, judgments, ks=(1, 3, 5), iters=10000, seed=0):
    out = {}
    for k in ks:
        a = per_task_scores(cells, judgments, "baseline", k)
        b = per_task_scores(cells, judgments, "compaction", k)
        res = paired_bootstrap(a, b, iters, seed)
        res["baseline"] = sum(a.values()) / len(a) if a else None
        res["compaction"] = sum(b.values()) / len(b) if b else None
        out[f"pass@{k}"] = res
    out["excluded"] = count_excluded(cells, judgments)
    return out


# ---------- command line ----------

def find_run_id(records, task_id, question):
    """Newest record for this task. Match on task_id; fall back to the last line
    (checked by question text) if no record carries a task_id."""
    for rec in reversed(records):
        if rec.get("task_id") == task_id:
            return rec["run_id"]
    if records and records[-1]["question"] == question:
        return records[-1]["run_id"]
    raise RuntimeError(f"no log record found for task {task_id}")


def join_runs_to_tasks(runs, tasks):
    """run_id -> task_id. Uses the run's task_id; old records without one are
    matched on exact question text."""
    by_question = {t["question"]: t["task_id"] for t in tasks}
    out = {}
    for r in runs:
        tid = r.get("task_id") or by_question.get(r["question"])
        if tid:
            out[r["run_id"]] = tid
    return out


async def _real_run(question, limits, log_path, task_id=None):
    """Run one real agent, tagged with task_id. AgentResult has no run_id, so
    read it back from the log (runs are sequential, so the newest match is ours)."""
    from types import SimpleNamespace
    from agent import run_agent, DEFAULT_LOG
    r = await run_agent(question, limits, verbose=False, task_id=task_id)
    run_id = find_run_id(load_jsonl(DEFAULT_LOG), task_id, question)
    return SimpleNamespace(run_id=run_id, stop_reason=r.stop_reason,
                           steps=r.steps, total_tokens=r.total_tokens,
                           seconds=r.seconds)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["run", "analyze"])
    p.add_argument("--samples", type=int, default=5)
    p.add_argument("--limit", type=int, help="run at most this many cells")
    p.add_argument("--dry-run", action="store_true", help="only count missing cells")
    args = p.parse_args()

    if args.command == "run":
        tasks = load_tasks()
        todo = pending_cells(tasks, args.samples, list(CONFIGS), done_cells())
        print(f"{len(tasks)} dev tasks, {len(todo)} cells left")
        if args.dry_run:
            return
        from agent import Limits
        asyncio.run(run_cells(tasks, args.samples, list(CONFIGS), _real_run,
                              Limits, limit=args.limit))
    else:
        res = analyze(load_jsonl(CELLS), load_jsonl(JUDGMENTS))
        print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
