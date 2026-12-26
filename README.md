# TraceScope

**Validate and explain OpenAI-style agent transcripts. Catch orphan tool calls before they bite.**

Agent transcripts look fine until you try to replay one and discover a `tool` result with no assistant request, a duplicate id, or a tool call that never got an answer. TraceScope reads a transcript offline and produces a structural verdict, tool statistics, and a readable timeline — Markdown or a self-contained HTML report.

## Quick start

```bash
python -m tracescope report examples/demo-transcript.json

python -m tracescope check examples/demo-transcript.json
# exit 0 if valid, exit 1 with findings if structurally invalid

python -m tracescope report examples/demo-transcript.json --json
python -m tracescope report examples/demo-transcript.json --html trace-report.html
```

It accepts either a HarnessCraft-style transcript object (`{task, model, status, steps, messages}`), any JSON object with `messages`, or a raw JSON list of messages.

## What it checks

| Code | Severity | Meaning |
|---|---|---|
| `orphan_tool_call` | error | An assistant tool call has no subsequent matching tool result |
| `unmatched_tool_result` | error | A `tool` message has no pending assistant call with that id |
| `duplicate_call_id` | error | The same call id appears in more than one assistant tool call |
| `invalid_tool_arguments` | error | A tool call's `arguments` is not a JSON object |
| `missing_call_id` / `missing_tool_name` | error | A call lacks an id or function name |
| `messages_missing` | error | No messages list |
| `empty_assistant` / `empty_transcript` | warning | Empty assistant turn or no messages |
| `unknown_role` | warning | Role outside system/user/assistant/tool/developer |

For each transcript it reports assistant turns, tool calls and results, tool errors (`ERROR:` prefix), denials (`DENIED:` prefix), per-tool call counts, JSON character count and an **approximate** token estimate (`chars ÷ 4`, not a tokenizer).

## Example

```markdown
# TraceScope report — demo-transcript.json
**VALID** · status `completed` · model `ScriptedModel`
- Assistant turns: 5 · Tool calls / results: 4 / 4
- Tool errors: 0 · denied: 0
```

The HTML report is one file with inline CSS and escaped content — safe for sharing a transcript summary without a build step.

## Test it

```bash
python -m unittest discover -s tests -v
```

7 tests cover metrics, orphan/unmatched pairing, duplicate ids, malformed arguments, warnings, Markdown/HTML escaping and CLI exit behavior.

## Limits

TraceScope validates structural pairing and summarizes what is in the transcript. It does not verify that a tool result is truthful, rerun tools, or prove an agent succeeded. `status` and token fields are reported as found.

MIT licensed. Part of the HarnessCraft toolkit.

