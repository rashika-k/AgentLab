"""Tests for AL-7 observation masking. All inputs here are made up (a scripted fake model)."""
import asyncio
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

from agent import Limits, run_agent
from masking import mask_observations


def fake_transcript(n_steps, result_size=1500):
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]
    for i in range(n_steps):
        msgs.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function",
             "function": {"name": "search_docs", "arguments": json.dumps({"query": f"q{i}"})}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "x" * result_size})
    return msgs


def unit_tests():
    msgs = fake_transcript(6)
    before = json.dumps(msgs)
    out = mask_observations(msgs, keep_last=2)
    tools = [m for m in out if m["role"] == "tool"]
    ok_shape = all(t["content"].startswith("[masked:") for t in tools[:4]) \
        and all(t["content"] == "x" * 1500 for t in tools[4:])
    ok_pure = json.dumps(msgs) == before          # input untouched, so the log stays full
    ok_tiny = mask_observations([{'role':'assistant','content':'','tool_calls':[{'id':'a','type':'function','function':{'name':'f','arguments':'{}'}}]},{'role':'tool','tool_call_id':'a','content':'2'},{'role':'assistant','content':''}],1)[1]['content'] == '2'
    ok_short = len(mask_observations(fake_transcript(2), 2)) == len(fake_transcript(2))
    ok_same = mask_observations(fake_transcript(2), 2) == fake_transcript(2)
    ok_ids = all(a.get("tool_call_id") == b.get("tool_call_id") for a, b in zip(msgs, out))
    for name, ok in [("old results masked, recent kept", ok_shape),
                     ("input not modified", ok_pure),
                     ("short run unchanged", ok_same and ok_short),
                     ("tool_call_ids preserved", ok_ids),
                     ("tiny results never grow", ok_tiny)]:
        print(f"{'PASS' if ok else 'FAIL'}  masking: {name}")


class RecordingLLM:
    """Asks for search_docs with a new query every step, then answers. Records prompt sizes."""
    def __init__(self, calls=8):
        self.calls, self.n, self.sizes = calls, 0, []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kw):
        self.n += 1
        self.sizes.append(len(json.dumps(kw["messages"])))
        usage = NS(total_tokens=100)
        if self.n > self.calls:
            return NS(choices=[NS(message=NS(content="done", tool_calls=None))], usage=usage)
        call = NS(id=f"call_{self.n}", function=NS(
            name="sql_query", arguments=json.dumps(
                {"query": f"SELECT * FROM Track WHERE TrackId > {self.n}"})))
        return NS(choices=[NS(message=NS(content="", tool_calls=[call]))], usage=usage)


async def long_run(mask):
    llm = RecordingLLM(calls=8)
    log = Path(tempfile.mkdtemp()) / "runs.jsonl"
    lim = Limits(max_steps=12, max_context_tokens=10**6, mask_observations=mask)
    r = await run_agent("long run", lim, verbose=False, llm=llm, log_path=log)
    rec = json.loads(log.read_text().splitlines()[0])
    return r, llm.sizes, rec


async def main():
    unit_tests()
    r_off, off, rec_off = await long_run(False)
    r_on, on, rec_on = await long_run(True)
    print(f"      prompt chars per step, flag off: {off}")
    print(f"      prompt chars per step, flag on:  {on}")
    print(f"{'PASS' if r_off.stop_reason == r_on.stop_reason == 'final' else 'FAIL'}  both runs finish")
    print(f"{'PASS' if on[-1] < off[-1] else 'FAIL'}  last-step prompt smaller with flag on "
          f"({off[-1]} -> {on[-1]} chars)")
    print(f"{'PASS' if on[:3] == off[:3] else 'FAIL'}  early steps identical (nothing old enough to mask)")
    full = all(not m["content"].startswith("[masked:") for m in rec_on["messages"] if m["role"] == "tool")
    print(f"{'PASS' if full else 'FAIL'}  run log keeps full tool results")

asyncio.run(main())
