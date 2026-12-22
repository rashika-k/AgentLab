"""AL-8 tests. All model replies are scripted fakes; no real model is used."""
import asyncio
import copy
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

from agent import SYSTEM, Limits, run_agent
from compaction import NOTES_HEADER

Q = "Use the calculator to compute things."   # made-up question
SUMMARY = "## Goal\n- made-up goal\n## Facts found\n- made-up fact 42\n## Tools used\n- calculator\n## Still to do\n- finish"


class ScriptedLLM:
    """script: list of (tool_name, args) for main calls; after it runs out, answer.
    A call without `tools` is the summarizer and gets SUMMARY (or raises if fail_summary)."""

    def __init__(self, script, fail_summary=False):
        self.script, self.fail_summary = script, fail_summary
        self.main_calls, self.summary_calls = [], []   # snapshots of what was sent
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        usage = NS(total_tokens=100)
        if "tools" not in kw:
            self.summary_calls.append(copy.deepcopy(kw["messages"]))
            if self.fail_summary:
                raise RuntimeError("fake summarizer failure")
            return NS(choices=[NS(message=NS(content=SUMMARY, tool_calls=None))], usage=usage)
        self.main_calls.append(NS(messages=copy.deepcopy(kw["messages"]),
                                  tool_names=[t["function"]["name"] for t in kw["tools"]]))
        n = len(self.main_calls) - 1
        if n >= len(self.script):
            return NS(choices=[NS(message=NS(content="42", tool_calls=None))], usage=usage)
        name, args = self.script[n]
        call = NS(id=f"call_{n}", function=NS(name=name, arguments=json.dumps(args)))
        return NS(choices=[NS(message=NS(content="", tool_calls=[call]))], usage=usage)


def calc_script(n):
    return [("calculator", {"expression": f"{i} + {i}"}) for i in range(1, n + 1)]


async def run(llm, limits, tmp):
    r = await run_agent(Q, limits, verbose=False, llm=llm,
                        log_path=tmp / "runs.jsonl", notes_dir=tmp / "notes")
    rec = json.loads((tmp / "runs.jsonl").read_text().splitlines()[-1])
    return r, rec


results = []
def check(ok, label):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {label}")


def orphans(msgs):
    """Tool results whose call id is not in an earlier assistant message."""
    seen, bad = set(), 0
    for m in msgs:
        for tc in m.get("tool_calls", []) or []:
            seen.add(tc["id"])
        if m["role"] == "tool" and m["tool_call_id"] not in seen:
            bad += 1
    return bad


async def main():
    tmp = Path(tempfile.mkdtemp())

    # 1. Both flags off: behaves exactly as before.
    llm = ScriptedLLM(calc_script(4))
    r, rec = await run(llm, Limits(), tmp)
    full = rec["messages"]
    sent_same = all(c.messages == full[:len(c.messages)] for c in llm.main_calls)
    check(sent_same, "off: every prompt is exactly the logged transcript prefix")
    check(not llm.summary_calls, "off: no summarizer call")
    check(all(c.tool_names == ["sql_query", "calculator", "search_docs"] for c in llm.main_calls),
          "off: tool list has no note tools")
    check(full[0]["content"] == SYSTEM, "off: system prompt unchanged")
    check(r.stop_reason == "final" and r.total_tokens == 500, "off: result and tokens as before")
    check(not (tmp / "notes").exists(), "off: no notes file created")

    # 2. Compaction on.
    llm = ScriptedLLM(calc_script(6))
    r, rec = await run(llm, Limits(compaction=True, compact_at_tokens=150,
                                   max_context_tokens=100000, max_steps=10), tmp)
    last = llm.main_calls[-1].messages
    check(len(llm.summary_calls) >= 1, f"on: summarizer called ({len(llm.summary_calls)}x)")
    check(any(m["content"].startswith(NOTES_HEADER) for m in last if m["role"] == "user"),
          "on: later prompt holds the notes block")
    check(len(json.dumps(last)) < len(json.dumps(rec["messages"])), "on: last prompt is smaller than the full transcript")
    check(orphans(last) == 0 and orphans(rec["messages"]) == 0, "on: no tool result is cut from its call")
    check(last[0]["role"] == "system" and last[1]["content"] == Q, "on: system prompt and question kept")
    check(not any(NOTES_HEADER in json.dumps(m) for m in rec["messages"]), "on: logged transcript is still the full original")
    check(r.stop_reason == "final" and r.total_tokens == 100 * (7 + len(llm.summary_calls)),
          "on: summarizer tokens are counted")
    check(len(rec["messages"]) == 2 + 6 * 2 + 1, "on: log keeps all messages")

    # 3. Compaction on but under the threshold: nothing happens.
    llm = ScriptedLLM(calc_script(2))
    r, rec = await run(llm, Limits(compaction=True, compact_at_tokens=100000), tmp)
    check(not llm.summary_calls and all(c.messages == rec["messages"][:len(c.messages)] for c in llm.main_calls),
          "on, under threshold: identical to off")

    # 4. Summarizer failure does not break the run.
    llm = ScriptedLLM(calc_script(4), fail_summary=True)
    r, rec = await run(llm, Limits(compaction=True, compact_at_tokens=100), tmp)
    check(r.stop_reason == "final" and len(llm.summary_calls) >= 1, "on, summarizer fails: run still finishes")

    # 5. Notes file on.
    script = [("write_note", {"text": "made-up fact: x = 7"}),
              ("calculator", {"expression": "7 + 1"}),
              ("read_notes", {})]
    llm = ScriptedLLM(script)
    r, rec = await run(llm, Limits(notes_file=True), tmp)
    note_path = tmp / "notes" / f"{rec['run_id']}.md"
    check(note_path.read_text() == "- made-up fact: x = 7\n", "notes: write_note saved to the file")
    tool_msgs = [m["content"] for m in rec["messages"] if m["role"] == "tool"]
    check(tool_msgs[0] == "Saved." and "x = 7" in tool_msgs[2], "notes: read_notes returns what was saved")
    check("write_note" in llm.main_calls[0].tool_names and "read_notes" in llm.main_calls[0].tool_names,
          "notes: tools offered to the model")
    check("read_notes" in rec["messages"][0]["content"], "notes: system prompt mentions the tools")
    check(r.stop_reason == "final", "notes: run finishes")

    # 6. Notes flag off: the tools are not handled (model would not see them either).
    llm = ScriptedLLM([("read_notes", {})])
    r, rec = await run(llm, Limits(), tmp)
    check(rec["messages"][-2]["role"] == "tool" and "nknown" in rec["messages"][-2]["content"],
          "notes off: a stray read_notes call is an ordinary tool error")

    print(f"\n{sum(results)}/{len(results)} passed")


asyncio.run(main())
