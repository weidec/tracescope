from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .analyzer import analyze, load_transcript, to_html, to_markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracescope", description="Validate and report on agent transcripts.")
    parser.add_argument("--version", action="version", version=f"tracescope {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser("report", help="analyze a transcript (JSON object or list of messages)")
    report.add_argument("transcript")
    report.add_argument("--json", action="store_true", help="print machine-readable JSON")
    report.add_argument("--html", metavar="FILE", help="write a self-contained HTML report")
    report.add_argument("--out", metavar="FILE", help="write Markdown report instead of printing it")
    check = sub.add_parser("check", help="exit 1 if structural errors are found")
    check.add_argument("transcript")
    args = parser.parse_args(argv)
    try:
        raw = load_transcript(args.transcript)
    except (OSError, ValueError) as exc:
        print(f"Could not read transcript: {exc}", file=sys.stderr)
        return 2
    result = analyze(raw, Path(args.transcript).name)
    markdown = to_markdown(result)
    if args.command == "check":
        for issue in result.issues:
            print(f"{issue.severity.upper()} {issue.code}: {issue.message}")
        print("VALID" if result.valid else "INVALID")
        return 0 if result.valid else 1
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    elif args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(markdown, encoding="utf-8", newline="\n")
        print(f"Wrote {target}")
    else:
        print(markdown, end="")
    if args.html:
        target = Path(args.html)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(to_html(result), encoding="utf-8", newline="\n")
        print(f"Wrote {target}", file=sys.stderr if args.json else sys.stdout)
    return 0 if result.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())

