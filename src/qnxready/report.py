"""Rendering scan results: terminal text, Markdown and JSON."""

from __future__ import annotations

import json
from typing import List

from .scanner import Finding, ScanResult

RESET = "\033[0m"
COLOURS = {"high": "\033[31m", "medium": "\033[33m", "low": "\033[36m", "info": "\033[90m"}


def colour(text: str, severity: str, enabled: bool = True) -> str:
    if not enabled:
        return text
    return f"{COLOURS.get(severity, '')}{text}{RESET}"


def text_report(result: ScanResult, min_severity: str = "low", use_colour: bool = False,
                max_items: int = 40) -> str:
    from .rules import SEVERITY_ORDER

    floor = SEVERITY_ORDER[min_severity]
    shown = [f for f in result.findings if SEVERITY_ORDER[f.rule.severity] >= floor]
    counts = result.counts()
    lines: List[str] = []
    lines.append(f"QNX readiness report — {result.root}")
    lines.append(f"  {len(result.files)} source file(s), {result.function_count} function(s), "
                 f"{result.handler_count} handler/thread registration(s)")
    lines.append(f"  findings: {counts['high']} high, {counts['medium']} medium, "
                 f"{counts['low']} low")
    if not shown:
        lines.append("  no findings at or above this severity")
        return "\n".join(lines)

    last_path = None
    for f in shown[:max_items]:
        if f.path != last_path:
            lines.append("")
            lines.append(f.path)
            last_path = f.path
        head = colour(f"{f.rule.severity.upper():6s} {f.rule.id}", f.rule.severity, use_colour)
        lines.append(f"  {head}  line {f.line}: {f.rule.title}")
        lines.append(f"         {f.snippet}")
        if f.context:
            lines.append(f"         context: {f.context}")
        lines.append(f"         why : {f.rule.why}")
        lines.append(f"         fix : {f.rule.fix}")
    if len(shown) > max_items:
        lines.append(f"  … {len(shown) - max_items} more (use --json for the full list)")
    return "\n".join(lines)


def markdown_report(result: ScanResult) -> str:
    counts = result.counts()
    out = [f"# QNX readiness report", "",
           f"- path: `{result.root}`",
           f"- source files: {len(result.files)}",
           f"- functions parsed: {result.function_count}",
           f"- handler registrations: {result.handler_count}",
           f"- findings: **{counts['high']} high**, {counts['medium']} medium, {counts['low']} low",
           ""]
    if not result.findings:
        out.append("No findings.")
        return "\n".join(out)
    out.append("| # | Severity | Rule | File:line | Issue | Fix |")
    out.append("|---|----------|------|-----------|-------|-----|")
    for i, f in enumerate(result.findings, 1):
        out.append(f"| {i} | {f.rule.severity} | {f.rule.id} | `{f.path}:{f.line}` | "
                   f"{f.rule.title} | {f.rule.fix} |")
    out.append("")
    out.append("## Details")
    for i, f in enumerate(result.findings, 1):
        out.append("")
        out.append(f"### {i}. {f.rule.id} — {f.rule.title} ({f.rule.severity})")
        out.append("")
        out.append(f"- location: `{f.path}:{f.line}`")
        out.append(f"- code: `{f.snippet}`")
        if f.context:
            out.append(f"- context: {f.context}")
        out.append(f"- why: {f.rule.why}")
        out.append(f"- fix: {f.rule.fix}")
        if f.rule.docs:
            out.append(f"- reference: {f.rule.docs}")
    return "\n".join(out)


def json_report(result: ScanResult) -> str:
    return json.dumps({
        "root": result.root,
        "files": result.files,
        "functions": result.function_count,
        "handlers": result.handler_count,
        "counts": result.counts(),
        "findings": [f.as_dict() for f in result.findings],
    }, indent=2, ensure_ascii=False)
