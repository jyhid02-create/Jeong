"""Source analyser: applies the rule catalogue to a project tree."""

from __future__ import annotations

import os
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Tuple

from . import cisource
from .cisource import CFile
from .rules import (CALL_RULES, HANDLER_RULES, INCLUDE_RULES, REGEX_RULES, RULES,
                    SEVERITY_ORDER, Rule)

QNX_HEADERS = {"sys/neutrino.h", "sys/siginfo.h", "sys/neutrino_ext.h"}
SOURCE_EXT = {".c", ".h", ".cc", ".cpp", ".hpp"}
SKIP_DIRS = {".git", "build", "node_modules", "__pycache__", ".venv", "tests"}
ROLE_LABEL = {"signal-handler": "signal handler", "isr": "interrupt handler",
              "thread-entry": "thread entry"}


def _rule(rule_id: str) -> Rule:
    for r in RULES:
        if r.id == rule_id:
            return r
    raise KeyError(rule_id)


@dataclass
class Finding:
    rule: Rule
    path: str
    line: int
    snippet: str
    context: str = ""

    def as_dict(self) -> dict:
        return {
            "rule": self.rule.id,
            "severity": self.rule.severity,
            "category": self.rule.category,
            "file": self.path,
            "line": self.line,
            "title": self.rule.title,
            "context": self.context,
            "code": self.snippet,
            "why": self.rule.why,
            "fix": self.rule.fix,
            "docs": self.rule.docs,
        }

    def sort_key(self) -> Tuple:
        return (-SEVERITY_ORDER[self.rule.severity], self.path, self.line, self.rule.id)


@dataclass
class ScanResult:
    root: str
    files: List[str] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    function_count: int = 0
    handler_count: int = 0

    def counts(self) -> Dict[str, int]:
        out = {"high": 0, "medium": 0, "low": 0, "info": 0}
        for f in self.findings:
            out[f.rule.severity] = out.get(f.rule.severity, 0) + 1
        return out

    @property
    def worst(self) -> int:
        return max([SEVERITY_ORDER[f.rule.severity] for f in self.findings], default=0)


def iter_sources(root: str) -> Iterable[str]:
    if os.path.isfile(root):
        yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if os.path.splitext(name)[1].lower() in SOURCE_EXT:
                yield os.path.join(dirpath, name)


class Scanner:
    def __init__(self, root: str):
        self.root = root
        self.result = ScanResult(root=root)
        self._base = root if os.path.isdir(root) else os.path.dirname(root) or "."

    def _rel(self, path: str) -> str:
        try:
            return os.path.relpath(path, self._base)
        except ValueError:
            return path

    def scan(self) -> ScanResult:
        files: List[CFile] = []
        by_path: Dict[str, CFile] = {}
        for path in iter_sources(self.root):
            try:
                cf = cisource.read(path)
            except OSError:
                continue
            files.append(cf)
            by_path[os.path.abspath(path)] = cf
            self.result.files.append(self._rel(path))

        graph = cisource.CallGraph(files)
        self.result.function_count = len(graph.functions)

        for cf in files:
            self._scan_calls(cf)
            self._scan_includes(cf)
            self._scan_regexes(cf)
            self._scan_loops(cf)
        self._scan_handlers(files, graph, by_path)

        self.result.findings = self._dedupe(self.result.findings)
        return self.result

    @staticmethod
    def _dedupe(findings: List[Finding]) -> List[Finding]:
        best: Dict[Tuple[str, str, int], Finding] = {}
        for f in findings:
            key = (f.rule.id, f.path, f.line)
            cur = best.get(key)
            if cur is None or len(f.context) > len(cur.context):
                best[key] = f
        return sorted(best.values(), key=lambda x: x.sort_key())

    def _add(self, rule: Rule, cf: CFile, offset: int, text: str, context: str = ""):
        self.result.findings.append(Finding(
            rule=rule,
            path=self._rel(cf.path),
            line=cisource.line_of(cf.clean, offset),
            snippet=text.strip()[:200],
            context=context,
        ))

    def _scan_calls(self, cf: CFile):
        if not CALL_RULES:
            return
        names = "|".join(sorted((re.escape(n) for n in CALL_RULES), key=len, reverse=True))
        for m in re.finditer(r"\b(" + names + r")\s*\(", cf.clean):
            rule = CALL_RULES[m.group(1)]
            self._add(rule, cf, m.start(), cisource.line_text(cf.raw, m.start()))

    def _scan_includes(self, cf: CFile):
        lowered = {i.lower().replace(" ", "") for i in cf.includes}
        for inc in cf.includes:
            rule = INCLUDE_RULES.get(inc)
            if rule and rule.id == "QI001":
                off = cf.clean.find(inc)
                self._add(rule, cf, max(off, 0), cisource.line_text(cf.raw, max(off, 0)))
        qnx_rule = _rule("QI002")
        if not (lowered & QNX_HEADERS):
            for name in ("ChannelCreate", "MsgSend", "MsgReceivePulse", "MsgSendPulse",
                         "TimerCreate", "SchedSet", "ThreadCtl", "InterruptAttach", "ionotify"):
                m = re.search(r"\b" + name + r"\s*\(", cf.clean)
                if m:
                    self._add(qnx_rule, cf, m.start(), cisource.line_text(cf.raw, m.start()),
                              context=f"uses {name}()")
                    break

    def _scan_regexes(self, cf: CFile):
        for rule in REGEX_RULES:
            if rule.id == "QR001" and "PTHREAD_PRIO_INHERIT" in cf.clean:
                continue
            for m in re.finditer(rule.pattern, cf.clean, re.S):
                self._add(rule, cf, m.start(), cisource.line_text(cf.raw, m.start()))

    def _scan_loops(self, cf: CFile):
        rule = _rule("QR007")
        for fn in cf.functions:
            if not re.search(r"\b(for|while)\s*\(", fn.body):
                continue
            for m in re.finditer(r"\b(malloc|calloc|realloc)\s*\(", fn.body):
                off = fn.body_start + m.start()
                self._add(rule, cf, off, cisource.line_text(cf.raw, off),
                          context=f"inside the loop of {fn.name}()")

    def _scan_handlers(self, files: List[CFile], graph: cisource.CallGraph,
                       by_path: Dict[str, CFile]):
        for cf in files:
            if not cf.registrations:
                continue
            self.result.handler_count += len(cf.registrations)
            for entry, role in cf.registrations.items():
                if entry not in graph.functions:
                    continue
                depth = {entry: 0}
                queue = deque([entry])
                while queue:
                    cur = queue.popleft()
                    for callee in graph.edges.get(cur, ()):
                        if callee in depth:
                            continue
                        depth[callee] = depth[cur] + 1
                        queue.append(callee)
                for fn_name, d in depth.items():
                    fn = graph.functions.get(fn_name)
                    if fn is None:
                        continue
                    target_cf = by_path.get(os.path.abspath(fn.file))
                    if target_cf is None:
                        continue
                    for callee, off in fn.calls():
                        for rule in HANDLER_RULES:
                            if role not in rule.roles or callee not in rule.names:
                                continue
                            if fn_name == entry:
                                ctx = f"called directly from {ROLE_LABEL[role]} {entry}()"
                            else:
                                ctx = (f"{callee}() is reachable from {ROLE_LABEL[role]} "
                                       f"{entry}() through {fn_name}() (depth {d + 1})")
                            self._add(rule, target_cf, off,
                                      cisource.line_text(target_cf.raw, off), ctx)
