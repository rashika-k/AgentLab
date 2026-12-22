import asyncio
import json
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI

from compaction import NOTES_HINT, Compactor, NotesFile

BASE = Path(__file__).resolve().parent.parent
SERVER = str(BASE / "tools" / "server.py")

client = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama")
MODEL = "qwen2.5:7b" 

SYSTEM = (
    "You answer questions using the tools provided. "
    "Use tools for any data lookup or arithmetic. "
    "When you have the answer, reply with a short final answer and no tool call."
)
FALLBACK = "I could not finish this task within safe limits."
DEFAULT_LOG = BASE / "runs" / "runs.jsonl"   # one JSON record per line, one line per run
DEFAULT_NOTES = BASE / "runs" / "notes"      # AL-8: one notes file per run


@dataclass
class Limits:
    max_steps: int = 8
    max_context_tokens: int = 3500    # estimated prompt size before each model call
    max_total_tokens: int = 20000     # tokens used across the whole run
    model_timeout: float = 60         # seconds per model call
    tool_timeout: float = 20          # seconds per tool call
    run_timeout: float = 180          # seconds for the whole run
    max_tool_chars: int = 2000        # tool output is cut to this length
    max_repeats: int = 3              # identical tool calls allowed before stopping
    compaction: bool = False          # AL-8: summarize old turns past a threshold
    compact_at_tokens: int = 2000     # estimated prompt size that triggers it
    compact_keep_last: int = 2        # newest assistant steps kept word for word
    notes_file: bool = False          # AL-8: write_note / read_notes tools


@dataclass
class AgentResult:
    answer: str
    stop_reason: str   # final, max_steps, context_budget, token_budget,
                       # run_timeout, model_error, repeat_loop
    steps: int
    total_tokens: int
    seconds: float


def estimate_tokens(messages) -> int:
    """Rough estimate: about 4 characters per token."""
    return len(json.dumps(messages)) // 4


def write_run_log(path, record: dict):
    """Append one run as one line. Append-only, so earlier runs are never touched."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def to_openai_tools(mcp_tools):
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.inputSchema,
            },
        }
        for t in mcp_tools
    ]


async def run_agent(question: str, limits: Limits | None = None,
                    verbose: bool = True, llm=None,
                    log_path=DEFAULT_LOG, notes_dir=DEFAULT_NOTES,
                    task_id: str | None = None) -> AgentResult:
    limits = limits or Limits()
    llm = llm or client
    start = time.time()
    total_tokens = 0
    run_id = uuid.uuid4().hex[:12]
    tool_calls = []      # one entry per tool call, for the log
    messages = []        # full conversation, kept for the log (needed for DPO later)

    def finish(answer: str, reason: str, steps: int) -> AgentResult:
        if verbose and reason != "final":
            print(f"[guardrail] stopped: {reason}")
        result = AgentResult(answer, reason, steps, total_tokens,
                             round(time.time() - start, 2))
        if log_path:
            write_run_log(log_path, {
                "run_id": run_id,
                "task_id": task_id,   # None for ad-hoc questions
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "question": question,
                "model": MODEL,
                "limits": limits.__dict__,
                "stop_reason": reason,
                "hit_guardrail": reason != "final",
                "answer": answer,
                "steps": steps,
                "total_tokens": total_tokens,
                "seconds": result.seconds,
                "tool_calls": tool_calls,
                "messages": messages,
            })
        return result

    try:
        params = StdioServerParameters(command=sys.executable, args=[SERVER])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = to_openai_tools((await session.list_tools()).tools)
                compactor = (Compactor(llm, MODEL, limits.compact_at_tokens,
                                       limits.compact_keep_last)
                             if limits.compaction else None)               # AL-8
                notes = NotesFile(Path(notes_dir) / f"{run_id}.md") if limits.notes_file else None
                if notes:
                    tools = tools + notes.tool_specs()

                messages.extend([
                    {"role": "system", "content": SYSTEM + (NOTES_HINT if notes else "")},
                    {"role": "user", "content": question},
                ])
                seen = {}   # counts identical tool calls

                for step in range(1, limits.max_steps + 1):
                    # Pre-flight checks, before spending anything on a model call.
                    if time.time() - start > limits.run_timeout:
                        return finish(FALLBACK, "run_timeout", step - 1)
                    view = compactor.view(messages) if compactor else messages   # AL-8
                    if estimate_tokens(view) > limits.max_context_tokens:
                        return finish(FALLBACK, "context_budget", step - 1)
                    if total_tokens > limits.max_total_tokens:
                        return finish(FALLBACK, "token_budget", step - 1)

                    try:
                        resp = llm.chat.completions.create(
                            model=MODEL, messages=view, tools=tools,
                            timeout=limits.model_timeout,
                        )
                    except Exception as e:
                        if verbose:
                            print(f"[model error] {type(e).__name__}: {e}")
                        return finish(FALLBACK, "model_error", step - 1)

                    if resp.usage:
                        total_tokens += resp.usage.total_tokens
                    if compactor:   # AL-8: summarizer calls cost tokens too
                        total_tokens += compactor.tokens_used
                        compactor.tokens_used = 0
                    msg = resp.choices[0].message

                    assistant = {"role": "assistant", "content": msg.content or ""}
                    if msg.tool_calls:
                        assistant["tool_calls"] = [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                },
                            }
                            for tc in msg.tool_calls
                        ]
                    messages.append(assistant)

                    if not msg.tool_calls:
                        return finish(msg.content or "", "final", step)

                    for tc in msg.tool_calls:
                        key = (tc.function.name, tc.function.arguments)
                        seen[key] = seen.get(key, 0) + 1
                        if seen[key] >= limits.max_repeats:
                            return finish(FALLBACK, "repeat_loop", step)

                        args = {}
                        t0 = time.time()
                        errored = False
                        try:
                            args = json.loads(tc.function.arguments or "{}")
                            if notes and notes.handles(tc.function.name):   # AL-8
                                text = notes.call(tc.function.name, args)
                            else:
                                result = await asyncio.wait_for(
                                    session.call_tool(tc.function.name, args),
                                    timeout=limits.tool_timeout,
                                )
                                text = result.content[0].text if result.content else ""
                        except asyncio.TimeoutError:
                            text, errored = "Error: the tool timed out.", True
                        except Exception as e:
                            text, errored = f"Error: {e}", True
                        if text.startswith("Error:"):
                            errored = True
                        tool_calls.append({
                            "step": step, "name": tc.function.name, "args": args,
                            "result": text[:500], "error": errored,
                            "latency_s": round(time.time() - t0, 3),
                        })

                        if len(text) > limits.max_tool_chars:
                            text = text[: limits.max_tool_chars] + "\n[output truncated]"

                        if verbose:
                            print(f"[step {step}] {tc.function.name}({args}) -> {text[:200]}")
                        messages.append(
                            {"role": "tool", "tool_call_id": tc.id, "content": text}
                        )

                return finish(FALLBACK, "max_steps", limits.max_steps)
    except Exception as e:
        # An unexpected crash still leaves a log line, then the error is re-raised.
        finish(f"crashed: {type(e).__name__}: {e}", "crashed", len(tool_calls))
        raise


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or (
        "Which country has the most customers, and how many more is that "
        "than the second-ranked country?"
    )
    r = asyncio.run(run_agent(question))
    print(f"\nFINAL: {r.answer}")
    print(f"stop_reason={r.stop_reason} steps={r.steps} "
          f"tokens={r.total_tokens} seconds={r.seconds}")
