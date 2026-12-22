"""Context compaction and a notes file (AL-8).

Two separate ideas, each behind its own flag in Limits:

1. compaction: when the prompt passes a token threshold, the older turns are
   summarized (by the model) into one structured notes block. The newest turns
   stay word for word. The full transcript is never edited, so the run log
   still has everything.
2. notes_file: the agent gets two extra tools, write_note and read_notes, that
   use a small markdown file. Facts it saves there survive compaction, and it
   reads them only when it needs them (just in time) instead of carrying them
   in every prompt.

agent.py only calls three small things from here: Compactor.view(),
NotesFile.tool_specs() and NotesFile.call().
"""
import json
from pathlib import Path

SUMMARY_PROMPT = (
    "You compress an agent's earlier work into notes. Write only these four "
    "headings, each followed by short bullet points:\n"
    "## Goal\n## Facts found\n## Tools used\n## Still to do\n"
    "Keep exact numbers, names and SQL that the answer may need. "
    "Do not invent anything that is not in the transcript."
)
NOTES_HEADER = "[Notes from earlier steps, summarized to save space]\n"


def _estimate(messages) -> int:
    return len(json.dumps(messages)) // 4


def _as_text(messages) -> str:
    """Flatten messages into plain text for the summarizer."""
    lines = []
    for m in messages:
        if m["role"] == "assistant":
            for tc in m.get("tool_calls", []) or []:
                fn = tc["function"]
                lines.append(f"CALL {fn['name']}({fn.get('arguments', '')})")
            if m.get("content"):
                lines.append(f"ASSISTANT: {m['content']}")
        elif m["role"] == "tool":
            lines.append(f"RESULT: {m['content']}")
    return "\n".join(lines)


class Compactor:
    """Builds the prompt view. Holds the running summary between model calls."""

    def __init__(self, llm, model, threshold_tokens=2000, keep_last=2, timeout=60):
        self.llm, self.model = llm, model
        self.threshold, self.keep_last, self.timeout = threshold_tokens, keep_last, timeout
        self.summary = ""     # the notes block so far
        self.covered = 0      # messages[2:covered] are folded into the summary
        self.tokens_used = 0  # summarizer cost, so the run can count it
        self.compactions = 0

    def _build(self, messages):
        head = messages[:2]   # system prompt and the question stay as they are
        notes = []
        if self.summary:
            notes = [{"role": "user", "content": NOTES_HEADER + self.summary}]
        return head + notes + messages[max(self.covered, 2):]

    def _cut_point(self, messages) -> int:
        """Index where the kept window starts: the keep_last-th assistant message
        from the end. Cutting there never leaves a tool result without its call."""
        idx = [i for i, m in enumerate(messages) if m["role"] == "assistant"]
        if len(idx) <= self.keep_last:
            return 0
        return idx[-self.keep_last] if self.keep_last > 0 else len(messages)

    def view(self, messages):
        """Return the messages to send. Compacts first if over the threshold."""
        built = self._build(messages)
        if _estimate(built) <= self.threshold:
            return built
        cut = self._cut_point(messages)
        if cut <= max(self.covered, 2):
            return built   # nothing old enough to fold in
        old = messages[max(self.covered, 2):cut]
        prior = f"Earlier notes:\n{self.summary}\n\n" if self.summary else ""
        try:
            resp = self.llm.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": SUMMARY_PROMPT},
                    {"role": "user", "content": prior + "New transcript:\n" + _as_text(old)},
                ],
                timeout=self.timeout,
            )
        except Exception:
            return built   # a failed summary must not break the run
        if resp.usage:
            self.tokens_used += resp.usage.total_tokens
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            return built
        self.summary, self.covered = text, cut
        self.compactions += 1
        return self._build(messages)


NOTE_TOOLS = [
    {"type": "function", "function": {
        "name": "write_note",
        "description": "Save one short fact you will need later (a number, a name, a finding). "
                       "Saved notes survive when old messages are summarized.",
        "parameters": {"type": "object",
                       "properties": {"text": {"type": "string"}},
                       "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "read_notes",
        "description": "Read back every note you saved. Call it when you need an earlier fact.",
        "parameters": {"type": "object", "properties": {}}}},
]
NOTES_HINT = (" You also have write_note and read_notes. Save key facts with write_note "
              "and call read_notes when you need them again.")


class NotesFile:
    """One markdown file per run. Written and read only through the two tools."""

    def __init__(self, path):
        self.path = Path(path)

    def tool_specs(self):
        return NOTE_TOOLS

    def handles(self, name: str) -> bool:
        return name in ("write_note", "read_notes")

    def call(self, name: str, args: dict) -> str:
        if name == "write_note":
            text = str(args.get("text", "")).strip()
            if not text:
                return "Error: empty note."
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(f"- {text}\n")
            return "Saved."
        if not self.path.exists():
            return "No notes yet."
        return self.path.read_text(encoding="utf-8")
