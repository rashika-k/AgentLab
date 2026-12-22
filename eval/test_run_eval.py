"""Tests for run_eval.py. ALL DATA HERE IS MADE UP. No model, no Ollama."""
import asyncio
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import run_eval as R

fails = 0
def check(name, ok):
    global fails
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}")

# --- pass@k on made-up counts ---
check("pass@1 = c/n", abs(R.pass_at_k(5, 2, 1) - 0.4) < 1e-9)
check("pass@5 with one pass is 1", R.pass_at_k(5, 1, 5) == 1.0)
check("pass@3, 0 of 5 = 0", R.pass_at_k(5, 0, 3) == 0.0)
check("pass@2, 2 of 5 = 1 - 3/10", abs(R.pass_at_k(5, 2, 2) - 0.7) < 1e-9)

# --- bootstrap on made-up scores ---
a = {f"t{i}": 0.2 for i in range(20)}
b = {f"t{i}": 0.6 for i in range(20)}
r = R.paired_bootstrap(a, b, iters=500)
check("bootstrap: constant gain 0.4, CI is exactly 0.4",
      abs(r["mean_diff"] - 0.4) < 1e-9 and abs(r["ci_low"] - 0.4) < 1e-9
      and abs(r["ci_high"] - 0.4) < 1e-9)
b2 = {t: (1.0 if i % 2 else 0.0) for i, t in enumerate(a)}
r2 = R.paired_bootstrap({t: 0.5 for t in a}, b2, iters=2000)
check("bootstrap: noisy diff has a wide CI that holds the mean",
      r2["ci_low"] < r2["mean_diff"] < r2["ci_high"] and r2["ci_high"] - r2["ci_low"] > 0.2)
check("bootstrap: same seed, same answer",
      R.paired_bootstrap(a, b2, 300, seed=1) == R.paired_bootstrap(a, b2, 300, seed=1))

# --- per_task_scores: cutoff counts as miss, unjudged is left out ---
cells = [{"task_id": "t1", "sample": s, "config": "baseline", "run_id": f"r{s}"} for s in range(5)]
judg = [{"run_id": "r0", "verdict": "pass"}, {"run_id": "r1", "verdict": "cutoff"},
        {"run_id": "r2", "verdict": "fail"}, {"run_id": "r3", "verdict": "fail"},
        {"run_id": "r4", "verdict": "fail"}]
check("scores: cutoff is a miss", abs(R.per_task_scores(cells, judg, "baseline", 1)["t1"] - 0.2) < 1e-9)
check("scores: unjudged runs are skipped", R.per_task_scores(cells, judg[:2], "baseline", 3) == {})

# --- unparsed verdicts are excluded and counted ---
j2 = [dict(x) for x in judg]
j2[1]["verdict"] = "unparsed"; j2[2]["verdict"] = "unparsed"
sc = R.per_task_scores(cells, j2, "baseline", 1)["t1"]
check("scores: unparsed is excluded (1 pass of 3 judged)", abs(sc - 1/3) < 1e-9)
ex = R.analyze(cells, j2, ks=(1,), iters=50)["excluded"]
check("analyze: reports 2 unparsed, 0 unjudged for baseline",
      ex["baseline"] == {"unjudged": 0, "unparsed": 2})

# --- resumable runner with a fake agent ---
@dataclass
class FakeLimits:
    max_steps: int = 8
    compaction: bool = False
    notes_file: bool = False

tasks = [{"task_id": f"t{i}", "question": f"q{i}", "split": "dev"} for i in range(2)]
calls = []
seen_ids = []
async def fake_run(question, limits, log_path, task_id):
    seen_ids.append(task_id)
    calls.append((question, limits.compaction))
    return SimpleNamespace(run_id=f"run{len(calls)}", stop_reason="final",
                           steps=1, total_tokens=10, seconds=0.1)

cells_path = Path(tempfile.mkdtemp()) / "cells.jsonl"
cfgs = list(R.CONFIGS)
asyncio.run(R.run_cells(tasks, 5, cfgs, fake_run, FakeLimits, cells_path, limit=7))
check("run: limit stops after 7 cells", len(calls) == 7)
asyncio.run(R.run_cells(tasks, 5, cfgs, fake_run, FakeLimits, cells_path))
rows = R.load_jsonl(cells_path)
keys = {(r["task_id"], r["sample"], r["config"]) for r in rows}
check("run: resume finishes all 2*5*2 = 20 cells, no repeats", len(calls) == 20 and len(rows) == 20 == len(keys))
n = len(calls)
asyncio.run(R.run_cells(tasks, 5, cfgs, fake_run, FakeLimits, cells_path))
check("run: third call does nothing", len(calls) == n)
check("run: compaction flag reaches Limits", {c for _, c in calls} == {True, False})

check("run: task_id is passed to the agent", set(seen_ids) == {"t0", "t1"})

# --- joining runs to tasks (made-up records) ---
recs = [{"run_id": "a", "question": "q0", "task_id": "t0"},
        {"run_id": "b", "question": "q1", "task_id": "t1"},
        {"run_id": "c", "question": "q1"},          # old record, no task_id
        {"run_id": "d", "question": "other"}]
check("join: task_id first, question text for old records",
      R.join_runs_to_tasks(recs, tasks) == {"a": "t0", "b": "t1", "c": "t1"})
check("find_run_id: newest record with that task_id",
      R.find_run_id(recs[:2] + [{"run_id": "e", "question": "q1", "task_id": "t1"}], "t1", "q1") == "e")
check("find_run_id: falls back to last line when no task_id",
      R.find_run_id([{"run_id": "x", "question": "q9"}], "t9", "q9") == "x")

# --- dev only ---
tp = Path(tempfile.mkdtemp()) / "tasks.jsonl"
tp.write_text("\n".join(json.dumps(t) for t in
    [{"task_id": "a", "split": "dev"}, {"task_id": "b", "split": "heldout"}]))
check("load_tasks: heldout excluded", [t["task_id"] for t in R.load_tasks(tp)] == ["a"])

# --- missing flag fails clearly ---
@dataclass
class OldLimits:
    max_steps: int = 8
try:
    R.make_limits(OldLimits, R.CONFIGS["compaction"]); ok = False
except SystemExit:
    ok = True
check("make_limits: missing flag stops with a message", ok)

print(f"\n{'ALL PASS' if not fails else str(fails) + ' FAILED'}")
raise SystemExit(1 if fails else 0)
