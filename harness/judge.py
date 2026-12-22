"""LLM-as-judge: compare an agent answer to the gold answer.

Verdicts: pass, fail, cutoff, unparsed (judge reply unreadable). A run that hit a guardrail (or did not end
with stop_reason "final") is "cutoff" and is never sent to the judge,
because its answer is our fallback sentence, not a real attempt.
"""
import argparse
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
MAIN_RUNS = Path("/Users/rashika/Documents/Code/agent-lab/runs/runs.jsonl")
TASKS = BASE / "eval" / "tasks.jsonl"
TASKS_MADEUP = BASE / "eval" / "tasks_madeup.jsonl"
JUDGE_MODEL = "qwen2.5:7b"

JUDGE_SYSTEM = (
    "You are a strict grader. You compare a candidate answer to a gold answer "
    "for the same question. Decide only whether the candidate states the same "
    "facts and numbers as the gold answer. Extra wording is fine. A missing, "
    "different or contradicting number or name is a fail. Do not use your own "
    "knowledge to decide who is right: the gold answer is the truth. "
    'Reply with JSON only: {"reason": "<one short sentence>", "verdict": "pass" or "fail"}'
)


def build_prompt(question, gold, answer):
    return (f"Question:\n{question}\n\nGold answer:\n{gold}\n\n"
            f"Candidate answer:\n{answer}\n\nGrade the candidate.")


def parse_verdict(text):
    """Return (verdict, reason) or None if the reply is not usable."""
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    v = str(obj.get("verdict", "")).strip().lower()
    if v not in ("pass", "fail"):
        return None
    return v, str(obj.get("reason", "")).strip()


def judge_answer(llm, question, gold, answer, model=JUDGE_MODEL):
    """Ask the judge model. One retry if the reply is not valid JSON."""
    for _ in range(2):
        resp = llm.chat.completions.create(
            model=model, temperature=0,
            messages=[{"role": "system", "content": JUDGE_SYSTEM},
                      {"role": "user", "content": build_prompt(question, gold, answer)}])
        parsed = parse_verdict(resp.choices[0].message.content)
        if parsed:
            return parsed
    return "unparsed", "judge reply was not valid JSON after 2 tries"


def judge_run(run, task, llm, model=JUDGE_MODEL):
    base = {"run_id": run["run_id"], "task_id": task["task_id"], "judge_model": model}
    if run.get("hit_guardrail") or run.get("stop_reason") != "final":
        return {**base, "verdict": "cutoff",
                "reason": f"not judged: stop_reason={run.get('stop_reason')}"}
    v, reason = judge_answer(llm, task["question"], task["gold_answer"],
                             run.get("answer", ""), model)
    return {**base, "verdict": v, "reason": reason}


def read_jsonl(path):
    with Path(path).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def judge_all(runs_path, tasks_path, out_path, llm, model=JUDGE_MODEL):
    task_list = read_jsonl(tasks_path)
    by_id = {t["task_id"]: t for t in task_list}
    by_question = {t["question"]: t for t in task_list}
    out, skipped = [], 0
    for run in read_jsonl(runs_path):
        # Prefer task_id; older records have none, so fall back to question text.
        task = by_id.get(run.get("task_id")) if run.get("task_id") else None
        if task is None:
            task = by_question.get(run["question"])
        if task is None:
            skipped += 1   # run question has no task (exact text match)
            continue
        out.append(judge_run(run, task, llm, model))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with Path(out_path).open("w", encoding="utf-8") as f:
        for j in out:
            f.write(json.dumps(j, ensure_ascii=False) + "\n")
    return out, skipped


def main():
    from openai import OpenAI
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=str(MAIN_RUNS))
    ap.add_argument("--tasks", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    madeup = a.tasks is None and not TASKS.exists()
    tasks = a.tasks or (TASKS_MADEUP if madeup else TASKS)
    out = a.out or (BASE / "eval" / ("judgments_madeup.jsonl" if madeup else "judgments.jsonl"))
    if madeup:
        print("WARNING: eval/tasks.jsonl missing, using MADE-UP tasks", file=sys.stderr)
    llm = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama", timeout=120)
    results, skipped = judge_all(a.runs, tasks, out, llm)
    print(f"judged {len(results)} runs, skipped {skipped} (no matching task) -> {out}")
    for r in results:
        print(r)


if __name__ == "__main__":
    main()
