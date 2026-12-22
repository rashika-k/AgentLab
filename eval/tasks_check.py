"""Check eval/tasks.jsonl: shape of the rows, and that every gold_answer
still matches what its gold_sql returns on the Chinook DB.

Run from anywhere:  python eval/tasks_check.py
Exit code 0 = all good, 1 = something is wrong.
"""
import json
import sqlite3
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DB_PATH = BASE / "data" / "chinook.sqlite"
TASKS_PATH = BASE / "eval" / "tasks.jsonl"

FIELDS = {"task_id", "split", "question", "gold_answer", "gold_sql",
          "min_tool_calls", "verified"}


def run_gold_sql(con, sql):
    """Run gold_sql. It must return exactly one row with one column."""
    rows = con.execute(sql).fetchall()
    if len(rows) != 1 or len(rows[0]) != 1:
        raise ValueError(f"gold_sql must return 1 row x 1 column, got {rows[:3]}")
    return rows[0][0]


def same_answer(computed, gold):
    """Exact text match, or equal numbers (so 1614.5 equals 1614.50)."""
    if str(computed) == gold:
        return True
    try:
        return abs(float(computed) - float(gold)) < 1e-9
    except ValueError:
        return False


def main():
    problems = []
    rows = []
    for n, line in enumerate(TASKS_PATH.read_text().splitlines(), 1):
        if line.strip():
            rows.append((n, json.loads(line)))

    # Shape checks.
    if len(rows) != 30:
        problems.append(f"expected 30 rows, found {len(rows)}")
    splits = [r["split"] for _, r in rows]
    if splits.count("dev") != 20 or splits.count("heldout") != 10:
        problems.append(f"expected 20 dev + 10 heldout, found {splits.count('dev')} dev, "
                        f"{splits.count('heldout')} heldout")
    for key in ("task_id", "question"):
        values = [r[key] for _, r in rows]
        if len(set(values)) != len(values):
            problems.append(f"duplicate {key}")

    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    checked = 0
    for n, r in rows:
        tid = r.get("task_id", f"line {n}")
        if set(r) != FIELDS:
            problems.append(f"{tid}: fields differ from the shared format: {sorted(set(r) ^ FIELDS)}")
            continue
        if r["split"] not in ("dev", "heldout"):
            problems.append(f"{tid}: bad split {r['split']!r}")
        if not (isinstance(r["min_tool_calls"], int) and 4 <= r["min_tool_calls"] <= 8):
            problems.append(f"{tid}: min_tool_calls must be an int from 4 to 8")
        if not isinstance(r["verified"], bool):
            problems.append(f"{tid}: verified must be true or false")
        if not r["gold_answer"]:
            problems.append(f"{tid}: empty gold_answer")
        if r["gold_sql"] is None:
            print(f"{tid}: no gold_sql, answer must be checked by hand")
            continue
        if not r["gold_sql"].lstrip().lower().startswith("select"):
            problems.append(f"{tid}: gold_sql must be a SELECT")
            continue
        try:
            computed = run_gold_sql(con, r["gold_sql"])
        except Exception as e:
            problems.append(f"{tid}: gold_sql failed: {e}")
            continue
        checked += 1
        if not same_answer(computed, r["gold_answer"]):
            problems.append(f"{tid}: gold_answer {r['gold_answer']!r} but gold_sql gives {computed!r}")
    con.close()

    unverified = sum(1 for _, r in rows if not r.get("verified"))
    print(f"{len(rows)} rows, {checked} gold_sql recomputed, {unverified} still verified=false")
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print(" -", p)
        return 1
    print("OK: every gold_answer matches its gold_sql")
    return 0


if __name__ == "__main__":
    sys.exit(main())
