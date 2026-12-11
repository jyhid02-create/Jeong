"""A tiny C source model.

The tool must answer questions like "is this call reachable from a signal
handler?" without a compiler or a full C parser.  This module keeps a small,
dependency-free model that is accurate enough for whole-file analysis:

* comments and string/char literal *contents* are blanked out (offsets and
  line numbers are preserved),
* top level function definitions are located with brace matching,
* calls, includes and simple handler registrations are extracted.

Everything here is deliberately conservative: when the model is unsure it
returns fewer facts, never invented ones.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

_C_KEYWORDS = {
    "if", "for", "while", "switch", "do", "else", "return", "sizeof", "case",
    "goto", "break", "continue", "typedef", "struct", "union", "enum",
    "static", "const", "volatile", "unsigned", "signed", "extern", "inline",
}


def blank_noise(src: str) -> str:
    """Return *src* with comment and literal contents replaced by spaces.

    Newlines are kept so character offsets still map to the original lines.
    """
    out = list(src)
    i, n = 0, len(src)
    state = "code"
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if state == "code":
            if c == "/" and nxt == "/":
                state = "line"
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if c == "/" and nxt == "*":
                state = "block"
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if c == '"':
                state = "string"
                i += 1
                continue
            if c == "'":
                state = "char"
                i += 1
                continue
            i += 1
        elif state == "line":
            if c == "\n":
                state = "code"
            else:
                out[i] = " "
            i += 1
        elif state == "block":
            if c == "*" and nxt == "/":
                state = "code"
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if c != "\n":
                out[i] = " "
            i += 1
        elif state in ("string", "char"):
            quote = '"' if state == "string" else "'"
            if c == "\\":
                if c != "\n":
                    out[i] = " "
                if nxt and nxt != "\n":
                    out[i + 1] = " "
                i += 2
                continue
            if c == quote:
                state = "code"
                i += 1
                continue
            if c != "\n":
                out[i] = " "
            i += 1
    return "".join(out)


@dataclass
class Function:
    file: str
    name: str
    ret: str
    params: str
    body: str
    start: int
    body_start: int
    end: int

    def calls(self) -> List[Tuple[str, int]]:
        """(callee, absolute offset) for every call-looking token in the body."""
        return [(m.group(1), self.body_start + m.start())
                for m in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", self.body)]


@dataclass
class CFile:
    path: str
    raw: str
    clean: str
    includes: List[str] = field(default_factory=list)
    functions: List[Function] = field(default_factory=list)
    registrations: Dict[str, str] = field(default_factory=dict)  # function -> role


_FUNC_RE = re.compile(
    r"(?P<ret>(?:[A-Za-z_][\w]*[\s\*]+)+?)"           # return type
    r"(?P<name>[A-Za-z_]\w*)\s*"                        # name
    r"\((?P<params>[^;{}()]*(?:\([^()]*\)[^;{}()]*)*)\)\s*\{",
    re.S,
)


def find_functions(path: str, clean: str) -> List[Function]:
    funcs: List[Function] = []
    for m in _FUNC_RE.finditer(clean):
        name = m.group("name")
        ret = m.group("ret").strip()
        if name in _C_KEYWORDS or ret.split()[-1] in _C_KEYWORDS:
            continue
        if ret.strip() in ("", "return"):
            continue
        brace = clean.find("{", m.end() - 1)
        depth, i = 0, brace
        while i < len(clean):
            if clean[i] == "{":
                depth += 1
            elif clean[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if depth != 0:
            continue
        funcs.append(Function(
            file=path, name=name, ret=ret, params=m.group("params").strip(),
            body=clean[brace + 1:i], start=m.start(), body_start=brace + 1, end=i,
        ))
    return funcs


_HANDLER_PATTERNS = [
    # signal(SIGSEGV, on_fault)
    (re.compile(r"\bsignal\s*\(\s*SIG[A-Z0-9_]+\s*,\s*([A-Za-z_]\w*)\s*\)"), "signal-handler"),
    # .sa_handler = on_fault  /  sa_handler = on_fault
    (re.compile(r"\bsa_handler\s*=\s*([A-Za-z_]\w*)"), "signal-handler"),
    # InterruptAttach(intr, isr, ...)
    (re.compile(r"\bInterruptAttach\s*\(\s*[^,]+,\s*([A-Za-z_]\w*)\s*,"), "isr"),
    # pthread_create(&t, &attr, thread_fn, arg)
    (re.compile(r"\bpthread_create\s*\(\s*[^,]+,\s*[^,]+,\s*([A-Za-z_]\w*)\s*,"), "thread-entry"),
]


def registrations(clean: str) -> Dict[str, str]:
    roles: Dict[str, str] = {}
    for rx, role in _HANDLER_PATTERNS:
        for m in rx.finditer(clean):
            name = m.group(1)
            if name in ("NULL", "SIG_DFL", "SIG_IGN"):
                continue
            roles.setdefault(name, role)
    return roles


def parse(path: str, src: str) -> CFile:
    clean = blank_noise(src)
    cf = CFile(path=path, raw=src, clean=clean)
    cf.includes = re.findall(r'#\s*include\s*[<"]([^>"]+)[>"]', clean)
    cf.functions = find_functions(path, clean)
    cf.registrations = registrations(clean)
    return cf


def read(path: str) -> CFile:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return parse(path, fh.read())


def line_of(clean: str, offset: int) -> int:
    return clean.count("\n", 0, max(0, offset)) + 1


def line_text(raw: str, offset: int) -> str:
    start = raw.rfind("\n", 0, offset) + 1
    end = raw.find("\n", offset)
    if end == -1:
        end = len(raw)
    return raw[start:end].strip()


class CallGraph:
    """Very small intra-project call graph used to test reachability."""

    def __init__(self, files: Iterable[CFile]):
        self.edges: Dict[str, set] = {}
        self.functions: Dict[str, Function] = {}
        for cf in files:
            for fn in cf.functions:
                self.functions[fn.name] = fn
                self.edges.setdefault(fn.name, set())
                for callee, _ in fn.calls():
                    if callee in _C_KEYWORDS:
                        continue
                    self.edges[fn.name].add(callee)

    def reachable(self, start: str) -> set:
        seen, stack = set(), [start]
        while stack:
            cur = stack.pop()
            for callee in self.edges.get(cur, ()):
                if callee in seen:
                    continue
                seen.add(callee)
                if callee in self.edges:
                    stack.append(callee)
        seen.discard(start)
        return seen
