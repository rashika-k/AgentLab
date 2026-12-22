"""Observation masking (AL-7).

Old tool results are the biggest and least useful part of a long prompt: the
model already used them to decide its next step. This module swaps tool
results older than N assistant steps for a one-line stub. The assistant
messages (the model's own reasoning and tool calls) are left alone.

It returns a new list and never edits the input, so the full transcript can
still be written to the run log.
"""
import json


def _call_labels(messages) -> dict:
    """Map tool_call_id -> 'name(args)' so a stub can say what was called."""
    labels = {}
    for m in messages:
        for tc in m.get("tool_calls", []) or []:
            fn = tc["function"]
            args = (fn.get("arguments") or "")[:80]
            labels[tc["id"]] = f"{fn['name']}({args})"
    return labels


def mask_observations(messages, keep_last: int = 2):
    """Return a copy of messages where tool results from older steps are stubs.

    A step is one assistant message. Tool results that answer one of the last
    `keep_last` assistant messages stay in full. Everything earlier is masked.
    """
    # Index of the assistant message that opens the kept window.
    assistant_idx = [i for i, m in enumerate(messages) if m["role"] == "assistant"]
    if len(assistant_idx) <= keep_last:
        return list(messages)
    cutoff = assistant_idx[-keep_last] if keep_last > 0 else len(messages)

    labels = _call_labels(messages)
    out = []
    for i, m in enumerate(messages):
        if m["role"] == "tool" and i < cutoff:
            label = labels.get(m.get("tool_call_id"), "tool")
            n = len(m["content"])
            stub = f"[masked: {label} returned {n} chars]"
            # A stub longer than the result would grow the prompt, so keep short results.
            out.append({**m, "content": stub} if len(stub) < n else m)
        else:
            out.append(m)
    return out


def context_chars(messages) -> int:
    return len(json.dumps(messages))
