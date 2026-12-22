import json
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import judge


class FakeJudge:
    """Scripted judge. replies is a list of strings returned in order."""
    def __init__(self, replies):
        self.replies, self.n = list(replies), 0
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        self.n += 1
        msg = NS(content=self.replies.pop(0))
        return NS(choices=[NS(message=msg)])


TASK = {"task_id": "t", "question": "Q?", "gold_answer": "42"}


def run(**kw):
    r = {"run_id": "r1", "question": "Q?", "answer": "42",
         "stop_reason": "final", "hit_guardrail": False}
    r.update(kw)
    return r


def test_pass_and_fail():
    j = FakeJudge(['{"reason":"same","verdict":"pass"}', 'ok {"reason":"differs","verdict":"fail"} done'])
    assert judge.judge_run(run(), TASK, j)["verdict"] == "pass"
    assert judge.judge_run(run(answer="7"), TASK, j)["verdict"] == "fail"


def test_cutoff_never_calls_judge():
    j = FakeJudge([])
    out = judge.judge_run(run(hit_guardrail=True, stop_reason="max_steps"), TASK, j)
    assert out["verdict"] == "cutoff" and j.n == 0


def test_bad_reply_retries_then_fails():
    j = FakeJudge(["nonsense", '{"reason":"x","verdict":"pass"}'])
    assert judge.judge_run(run(), TASK, j)["verdict"] == "pass" and j.n == 2
    j = FakeJudge(["nonsense", "still bad"])
    out = judge.judge_run(run(), TASK, j)
    assert out["verdict"] == "unparsed" and "not valid JSON" in out["reason"]


def test_judge_all_writes_format():
    d = Path(tempfile.mkdtemp())
    (d / "runs.jsonl").write_text("\n".join(json.dumps(x) for x in [
        run(), run(run_id="r2", hit_guardrail=True, stop_reason="token_budget"),
        run(run_id="r3", question="no task")]) + "\n")
    (d / "tasks.jsonl").write_text(json.dumps(TASK) + "\n")
    out, skipped = judge.judge_all(d / "runs.jsonl", d / "tasks.jsonl", d / "j.jsonl",
                                   FakeJudge(['{"reason":"same","verdict":"pass"}']))
    lines = [json.loads(x) for x in (d / "j.jsonl").read_text().splitlines()]
    assert [l["verdict"] for l in lines] == ["pass", "cutoff"] and skipped == 1
    assert set(lines[0]) == {"run_id", "task_id", "verdict", "reason", "judge_model"}


def test_join_on_task_id_and_question_fallback():
    d = Path(tempfile.mkdtemp())
    tasks = [TASK, {"task_id": "u", "question": "Other?", "gold_answer": "1"}]
    (d / "tasks.jsonl").write_text("\n".join(json.dumps(t) for t in tasks) + "\n")
    (d / "runs.jsonl").write_text("\n".join(json.dumps(x) for x in [
        run(run_id="a", task_id="u", question="reworded text"),  # id wins
        run(run_id="b"),                                          # no id: question
        run(run_id="c", task_id=None)]) + "\n")                  # None: question
    j = FakeJudge(['{"reason":"r","verdict":"pass"}'] * 3)
    out, skipped = judge.judge_all(d / "runs.jsonl", d / "tasks.jsonl", d / "j.jsonl", j)
    assert [(o["run_id"], o["task_id"]) for o in out] == [("a", "u"), ("b", "t"), ("c", "t")]
    assert skipped == 0


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
