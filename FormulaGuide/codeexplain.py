# -*- coding: utf-8 -*-
"""Structural explanation of VBA / Python / generic code.

This is deliberately a *structural draft*: procedures are outlined,
each line is classified (declaration, assignment, condition, loop,
error handling, call, comment, return) and rendered in plain words
from a pattern dictionary, and risky operations are flagged.  It is
NOT a semantic proof -- the UI labels it as a draft for humans to
verify.
"""

from __future__ import annotations

import ast as _ast
import re

from i18n import tr


# ---------------------------------------------------------------------------
# Input type detection
# ---------------------------------------------------------------------------

def detect_type(text: str) -> str:
    s = text.strip()
    if not s:
        return "unknown"
    first = s.splitlines()[0].strip()
    if s.startswith("="):
        return "formula"
    low = s.lower()
    vba_hits = len(re.findall(
        r"(?im)^\s*(public\s+|private\s+)?(sub|function)\s+\w+|end\s+(sub|function)\b|dim\s+\w+|worksheets\.|range\(|cells\(|msgbox\b|activeworkbook|thisworkbook",
        s))
    py_hits = len(re.findall(
        r"(?m)^\s*(def|class|import|from)\s+\w+|print\(|if\s+__name__|self\.",
        s))
    if vba_hits >= 2 and vba_hits >= py_hits:
        return "vba"
    if py_hits >= 2:
        return "python"
    # try formula: a single line that parses and uses refs/functions
    if "\n" not in s.strip():
        try:
            from fxengine import parse_formula, walk
            root, _ = parse_formula(s)
            kinds = {n["type"] for n in walk(root)}
            if kinds & {"func", "ref"}:
                return "formula"
        except Exception:
            pass
    if vba_hits == 1:
        return "vba"
    if py_hits == 1:
        return "python"
    return "generic"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_PURPOSE_HINTS = [
    (r"(?i)mail|send|送信|メール", {"ja": "メール送信に関係していそうです", "en": "seems related to sending mail"}),
    (r"(?i)save|write|export|保存|書(き出|込)", {"ja": "保存・書き出しに関係していそうです", "en": "seems related to saving / exporting"}),
    (r"(?i)load|read|import|open|読", {"ja": "読み込みに関係していそうです", "en": "seems related to loading / reading"}),
    (r"(?i)calc|sum|total|count|計算|合計", {"ja": "計算に関係していそうです", "en": "seems related to calculation"}),
    (r"(?i)check|valid|test|確認|チェック", {"ja": "チェックに関係していそうです", "en": "seems related to checking"}),
    (r"(?i)init|setup|start|初期", {"ja": "初期化・開始処理に関係していそうです", "en": "seems related to initialisation"}),
    (r"(?i)print|印刷", {"ja": "印刷に関係していそうです", "en": "seems related to printing"}),
    (r"(?i)delete|clear|remove|削除", {"ja": "削除・クリアに関係していそうです", "en": "seems related to deleting / clearing"}),
]


def _purpose(name, lang):
    for pat, txt in _PURPOSE_HINTS:
        if re.search(pat, name or ""):
            return txt.get(lang) or txt["en"]
    return None


def _risk(kind, line_no, text, lang):
    return {"kind": kind, "line": line_no, "fragment": text.strip(),
            "title": tr(lang, f"risk_code_{kind}")}


# ---------------------------------------------------------------------------
# Python (real AST)
# ---------------------------------------------------------------------------

_PY_RISKY_CALLS = [
    (r"(os|shutil)\.(remove|unlink|rmtree)|os\.removedirs", "file_delete"),
    (r"subprocess\.|os\.system|os\.popen|pty\.", "shell"),
    (r"requests\.|urllib|socket\.|http\.client|ftplib|smtplib", "network"),
    (r"^(eval|exec)\b|[^_a-zA-Z](eval|exec)\s*\(", "eval"),
]

_PY_NODE_KIND = [
    (_ast.FunctionDef, "call"), (_ast.AsyncFunctionDef, "call"),
    (_ast.ClassDef, "declaration"), (_ast.Import, "declaration"),
    (_ast.ImportFrom, "declaration"), (_ast.Assign, "assignment"),
    (_ast.AnnAssign, "assignment"), (_ast.AugAssign, "assignment"),
    (_ast.If, "condition"), (_ast.While, "loop"), (_ast.For, "loop"),
    (_ast.AsyncFor, "loop"), (_ast.Try, "error"),
    (_ast.Return, "return"), (_ast.Expr, "call"),
]


def explain_python(text, lang):
    lines = text.splitlines()
    procs, blocks, risks = [], [], []
    try:
        tree = _ast.parse(text)
    except SyntaxError:
        return explain_generic(text, lang, force_kind="python")
    for node in _ast.walk(tree):
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
            kind = "class" if isinstance(node, _ast.ClassDef) else "def"
            procs.append({
                "name": node.name, "kind": kind,
                "line": node.lineno,
                "end_line": getattr(node, "end_lineno", node.lineno),
                "purpose": _purpose(node.name, lang),
            })
    max_depth = 0
    loops = 0

    def visit(node, depth):
        nonlocal max_depth, loops
        max_depth = max(max_depth, depth)
        kind = None
        for cls, k in _PY_NODE_KIND:
            if isinstance(node, cls):
                kind = k
                break
        if isinstance(node, (_ast.For, _ast.While, _ast.AsyncFor)):
            loops += 1
        if kind and hasattr(node, "lineno"):
            seg = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
            blocks.append({"line": node.lineno, "kind": kind, "source": seg})
        for ch in _ast.iter_child_nodes(node):
            visit(ch, depth + 1 if isinstance(
                node, (_ast.If, _ast.For, _ast.While, _ast.Try, _ast.With)) else depth)

    visit(tree, 0)
    blocks.sort(key=lambda b: b["line"])
    seen = set()
    uniq_blocks = []
    for b in blocks:
        if b["line"] not in seen:
            seen.add(b["line"])
            uniq_blocks.append(b)
    for i, raw in enumerate(lines, 1):
        s = raw.strip()
        if s.startswith("#"):
            uniq_blocks.append({"line": i, "kind": "comment", "source": s})
        for pat, kind in _PY_RISKY_CALLS:
            if re.search(pat, raw):
                risks.append(_risk(kind, i, raw, lang))
        if re.search(r"open\s*\([^)]*['\"][wa]\+?['\"]", raw):
            risks.append(_risk("write", i, raw, lang))
    uniq_blocks.sort(key=lambda b: b["line"])
    return {
        "procedures": procs, "blocks": uniq_blocks, "risks": risks,
        "stats": {"lines": len(lines), "procs": len(procs),
                  "loops": loops, "nesting": max_depth},
    }


# ---------------------------------------------------------------------------
# VBA (line patterns)
# ---------------------------------------------------------------------------

_VBA_PROC = re.compile(
    r"(?i)^\s*(public|private|friend)?\s*(static\s+)?(sub|function|property\s+\w+)\s+(\w+)")
_VBA_PATTERNS = [
    (r"(?i)^\s*'", "comment"),
    (r"(?i)^\s*(dim|const|public|private|static)\b.*\b(as|integer|string|long|double|boolean|date|variant|object)\b|^\s*(dim|const)\b", "declaration"),
    (r"(?i)^\s*on\s+error\b", "error"),
    (r"(?i)^\s*(if\b.*\bthen|elseif\b|else\b|select\s+case|case\b)", "condition"),
    (r"(?i)^\s*(for\b|do\b|while\b|loop\b|next\b)", "loop"),
    (r"(?i)^\s*(set\s+\w+\s*=|\w[\w\.]*\s*=\s*)", "assignment"),
    (r"(?i)^\s*(exit\s+(sub|function|property)|end\s+(sub|function|property))", "return"),
    (r"(?i)\b(msgbox|call\s+\w+|\.open\b|\.save\b|workbooks\.|worksheets\()", "call"),
]
_VBA_RISKS = [
    (r"(?i)\bkill\b|deletefile|deletefolder|\.delete\b.*file", "file_delete"),
    (r"(?i)\bshell\s*\(|wscript\.shell|createobject\(\s*\"wscript", "shell"),
    (r"(?i)winhttprequest|xmlhttp|urldownloadtofile|internetopen|socket", "network"),
    (r"(?i)application\.(screenupdating|displayalerts|enableevents|calculation)\s*=", "appsetting"),
]


def explain_vba(text, lang):
    lines = text.splitlines()
    procs, blocks, risks = [], [], []
    depth = 0
    max_depth = 0
    loops = 0
    current = None
    for i, raw in enumerate(lines, 1):
        s = raw.strip()
        m = _VBA_PROC.match(raw)
        if m:
            current = {"name": m.group(4), "kind": m.group(3).lower(),
                       "line": i, "end_line": i,
                       "purpose": _purpose(m.group(4), lang)}
            procs.append(current)
        if current:
            current["end_line"] = i
        if re.search(r"(?i)^\s*(if\b.*\bthen\s*$|for\b|do\b|while\b|select\s+case)", s):
            depth += 1
            max_depth = max(max_depth, depth)
            if re.search(r"(?i)^\s*(for|do|while)\b", s):
                loops += 1
        if re.search(r"(?i)^\s*(end\s+if|next\b|loop\b|end\s+select)", s):
            depth = max(0, depth - 1)
        kind = "other"
        for pat, k in _VBA_PATTERNS:
            if re.search(pat, raw):
                kind = k
                break
        if s:
            blocks.append({"line": i, "kind": kind, "source": s})
        for pat, rk in _VBA_RISKS:
            if re.search(pat, raw):
                risks.append(_risk(rk, i, raw, lang))
    return {
        "procedures": procs, "blocks": blocks, "risks": risks,
        "stats": {"lines": len(lines), "procs": len(procs),
                  "loops": loops, "nesting": max_depth},
    }


# ---------------------------------------------------------------------------
# Generic fallback
# ---------------------------------------------------------------------------

def explain_generic(text, lang, force_kind=None):
    lines = text.splitlines()
    blocks, risks = [], []
    for i, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s:
            continue
        if s.startswith(("#", "//", "'")):
            kind = "comment"
        elif re.search(r"\b(if|else|elif)\b", s):
            kind = "condition"
        elif re.search(r"\b(for|while|do)\b", s):
            kind = "loop"
        elif "=" in s and not re.search(r"[=!<>]=", s):
            kind = "assignment"
        elif "(" in s:
            kind = "call"
        else:
            kind = "other"
        blocks.append({"line": i, "kind": kind, "source": s})
    return {
        "procedures": [], "blocks": blocks, "risks": risks,
        "stats": {"lines": len(lines), "procs": 0, "loops": 0, "nesting": 0},
    }


def explain_code(text, kind, lang):
    if kind == "python":
        return explain_python(text, lang)
    if kind == "vba":
        return explain_vba(text, lang)
    return explain_generic(text, lang)
