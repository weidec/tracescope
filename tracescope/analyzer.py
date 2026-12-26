"""Small analyzer for OpenAI-style chat transcripts and HarnessCraft transcripts."""
from __future__ import annotations

import html
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Issue:
    severity: str  # error | warning
    code: str
    message: str
    index: int | None = None


@dataclass
class TraceReport:
    source: str = "transcript"
    status: str | None = None
    model: str | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    assistant_turns: int = 0
    tool_calls: int = 0
    tool_results: int = 0
    tool_errors: int = 0
    denied: int = 0
    chars: int = 0
    approx_tokens: int = 0
    tools: dict[str, int] = field(default_factory=dict)
    timeline: list[dict[str, Any]] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source, "status": self.status, "model": self.model, "valid": self.valid,
            "summary": {"assistant_turns": self.assistant_turns, "tool_calls": self.tool_calls, "tool_results": self.tool_results, "tool_errors": self.tool_errors, "denied": self.denied, "chars": self.chars, "approx_tokens": self.approx_tokens},
            "tools": self.tools,
            "issues": [asdict(i) for i in self.issues],
        }


def load_transcript(path: str | Path) -> dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return raw if isinstance(raw, dict) else {"messages": raw if isinstance(raw, list) else []}


def _compact(value: Any, limit: int = 90) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def analyze(raw: Any, source: str = "transcript") -> TraceReport:
    if isinstance(raw, list):
        raw = {"messages": raw}
    if not isinstance(raw, dict):
        raw = {}
    messages = raw.get("messages")
    report = TraceReport(source=source, status=raw.get("status"), model=raw.get("model"))
    if not isinstance(messages, list):
        report.issues.append(Issue("error", "messages_missing", "transcript must contain a messages list"))
        return report
    report.messages = messages
    report.chars = sum(len(json.dumps(message, ensure_ascii=False)) for message in messages if isinstance(message, dict))
    report.approx_tokens = report.chars // 4
    pending: dict[str, int] = {}
    seen_ids: set[str] = set()
    tool_counter: Counter[str] = Counter()
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            report.issues.append(Issue("error", "invalid_message", "message is not an object", index))
            continue
        role = message.get("role")
        if role not in {"system", "user", "assistant", "tool", "developer"}:
            report.issues.append(Issue("warning", "unknown_role", f"unknown role: {role!r}", index))
        if role == "assistant":
            report.assistant_turns += 1
            calls = message.get("tool_calls") or []
            if not isinstance(calls, list):
                report.issues.append(Issue("error", "invalid_tool_calls", "assistant.tool_calls is not a list", index))
                calls = []
            for call in calls:
                if not isinstance(call, dict):
                    report.issues.append(Issue("error", "invalid_tool_call", "tool call is not an object", index))
                    continue
                call_id = call.get("id")
                if not isinstance(call_id, str) or not call_id:
                    report.issues.append(Issue("error", "missing_call_id", "assistant tool call has no id", index))
                    continue
                if call_id in seen_ids:
                    report.issues.append(Issue("error", "duplicate_call_id", f"duplicate tool call id: {call_id}", index))
                seen_ids.add(call_id)
                fn = call.get("function")
                name = fn.get("name") if isinstance(fn, dict) else None
                if not isinstance(name, str) or not name:
                    report.issues.append(Issue("error", "missing_tool_name", f"tool call {call_id} has no function.name", index))
                    continue
                raw_args = fn.get("arguments", "{}")
                try:
                    parsed = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    if not isinstance(parsed, dict):
                        raise ValueError("arguments must decode to an object")
                except (ValueError, TypeError):
                    report.issues.append(Issue("error", "invalid_tool_arguments", f"tool call {call_id} has invalid JSON arguments", index))
                pending[call_id] = index
                tool_counter[name] += 1
                report.tool_calls += 1
                report.timeline.append({"index": index, "role": "assistant", "kind": "tool_call", "name": name, "call_id": call_id, "summary": f"{name}({_compact(raw_args)})"})
            if not calls and not str(message.get("content") or "").strip():
                report.issues.append(Issue("warning", "empty_assistant", "assistant message has neither content nor tool calls", index))
        elif role == "tool":
            report.tool_results += 1
            call_id = message.get("tool_call_id")
            content = str(message.get("content") or "")
            if call_id not in pending:
                report.issues.append(Issue("error", "unmatched_tool_result", f"tool result has no matching assistant tool call: {call_id!r}", index))
            else:
                pending.pop(call_id, None)
            if content.startswith("ERROR:"):
                report.tool_errors += 1
            elif content.startswith("DENIED:"):
                report.denied += 1
            report.timeline.append({"index": index, "role": "tool", "kind": "tool_result", "call_id": call_id, "summary": _compact(content)})
        elif role == "user":
            report.timeline.append({"index": index, "role": "user", "kind": "message", "summary": _compact(message.get("content"))})
        elif role == "system":
            report.timeline.append({"index": index, "role": "system", "kind": "message", "summary": "system prompt"})
        elif role == "assistant":
            pass
        if role == "assistant" and not message.get("tool_calls") and str(message.get("content") or "").strip():
            report.timeline.append({"index": index, "role": "assistant", "kind": "final", "summary": _compact(message.get("content"))})
    for call_id, index in pending.items():
        report.issues.append(Issue("error", "orphan_tool_call", f"tool call {call_id} has no tool result", index))
    if not messages:
        report.issues.append(Issue("warning", "empty_transcript", "transcript has no messages"))
    report.tools = dict(sorted(tool_counter.items()))
    return report


def to_markdown(report: TraceReport) -> str:
    verdict = "VALID" if report.valid else "INVALID"
    lines = [
        f"# TraceScope report — {report.source}", "",
        f"**{verdict}** · status `{report.status or 'unknown'}` · model `{report.model or 'unknown'}`", "",
        f"- Assistant turns: **{report.assistant_turns}**",
        f"- Tool calls / results: **{report.tool_calls} / {report.tool_results}**",
        f"- Tool errors: **{report.tool_errors}** · denied: **{report.denied}**",
        f"- JSON characters: **{report.chars}** · rough token estimate: **~{report.approx_tokens}** (chars ÷ 4; not a tokenizer)", "",
    ]
    if report.tools:
        lines += ["## Tools", "", "| Tool | Calls |", "|---|---:|"]
        lines += [f"| `{name}` | {count} |" for name, count in report.tools.items()]
        lines.append("")
    if report.issues:
        lines += ["## Protocol findings", ""]
        for issue in report.issues:
            where = f"message[{issue.index}]" if issue.index is not None else "transcript"
            lines.append(f"- **{issue.severity.upper()} `{issue.code}`** ({where}) — {issue.message}")
        lines.append("")
    else:
        lines += ["## Protocol findings", "", "No structural issues found.", ""]
    lines += ["## Timeline", "", "| # | Role | Event | Summary |", "|---:|---|---|---|"]
    for event in report.timeline:
        lines.append(f"| {event['index']} | {event['role']} | {event['kind']} | {_compact(event['summary'], 120).replace('|', '\\\\|')} |")
    return "\n".join(lines) + "\n"


def to_html(report: TraceReport) -> str:
    verdict = "VALID" if report.valid else "INVALID"
    color = "#b9f568" if report.valid else "#ff8a7a"
    rows = []
    for issue in report.issues:
        where = f"message[{issue.index}]" if issue.index is not None else "transcript"
        rows.append(f"<tr><td>{html.escape(issue.severity.upper())}</td><td><code>{html.escape(issue.code)}</code></td><td>{html.escape(where)}</td><td>{html.escape(issue.message)}</td></tr>")
    issue_table = "<table><thead><tr><th>Level</th><th>Code</th><th>Where</th><th>Message</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>" if rows else "<p>No structural issues found.</p>"
    timeline = "".join(f"<tr><td>{e['index']}</td><td>{html.escape(e['role'])}</td><td>{html.escape(e['kind'])}</td><td><code>{html.escape(_compact(e['summary'], 160))}</code></td></tr>" for e in report.timeline)
    cards = [("Assistant turns", report.assistant_turns), ("Tool calls", report.tool_calls), ("Tool results", report.tool_results), ("Errors", report.tool_errors), ("Denied", report.denied), ("~Tokens", report.approx_tokens)]
    cards_html = "".join(f"<div class='card'><b>{value}</b><span>{label}</span></div>" for label, value in cards)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TraceScope — {html.escape(report.source)}</title>
<style>body{{margin:0;background:#08111b;color:#e7f0e6;font:15px/1.55 system-ui,sans-serif}}main{{max-width:1100px;margin:auto;padding:42px 22px}}h1{{font-size:34px;letter-spacing:-1px;margin:0 0 4px}}h2{{margin-top:34px;font-size:20px}}.verdict{{color:{color};font-weight:700;letter-spacing:.5px}}code{{font-family:ui-monospace,Consolas,monospace}}.cards{{display:flex;flex-wrap:wrap;gap:10px;margin:24px 0}}.card{{min-width:112px;border:1px solid #25414a;border-radius:12px;padding:12px 15px;background:#0d1c26}}.card b{{display:block;font-size:25px;color:#b9f568}}.card span{{color:#8fb1b5;font-size:12px}}table{{width:100%;border-collapse:collapse;font-size:13px;margin-top:12px}}th,td{{padding:9px;border-bottom:1px solid #203640;text-align:left;vertical-align:top}}th{{color:#98b9ba;font-weight:500}}p{{color:#9ab7b8}}</style></head><body><main><h1>TraceScope</h1><p>{html.escape(report.source)} · status {html.escape(str(report.status or 'unknown'))} · model {html.escape(str(report.model or 'unknown'))}</p><div class="verdict">{verdict}</div><div class="cards">{cards_html}</div><h2>Protocol findings</h2>{issue_table}<h2>Timeline</h2><table><thead><tr><th>#</th><th>Role</th><th>Event</th><th>Summary</th></tr></thead><tbody>{timeline}</tbody></table></main></body></html>"""

