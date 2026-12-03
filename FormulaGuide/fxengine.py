# -*- coding: utf-8 -*-
"""Excel formula engine: tokenizer + recursive-descent parser -> AST.

Deterministic and fully offline.  Every AST node carries the source
span (start, end) so risk flags and the schematic can point at the
exact part of the original formula text.

Node kinds (plain dicts):
  num    {value}
  str    {value}
  bool   {value}
  errlit {value}            e.g. #N/A
  ref    {text, sheet, book, kind: cell|range|col|row, a1, a2}
  name   {text}             defined name / bare identifier
  func   {name, args:[node]}
  binop  {op, left, right}
  unop   {op, operand}      unary +/- and postfix %
  paren  {operand}
  array  {rows:[[node]]}    array constant {1,2;3,4}
"""

from __future__ import annotations

import re


class FormulaError(Exception):
    def __init__(self, message, pos=0):
        super().__init__(message)
        self.message = message
        self.pos = pos


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

class Tok:
    __slots__ = ("kind", "text", "start", "end", "value")

    def __init__(self, kind, text, start, end, value=None):
        self.kind = kind
        self.text = text
        self.start = start
        self.end = end
        self.value = value

    def __repr__(self):  # pragma: no cover - debugging aid
        return f"Tok({self.kind},{self.text!r})"


_CELL = r"\$?[A-Za-z]{1,3}\$?[0-9]+"
_COL = r"\$?[A-Za-z]{1,3}"
_ROW = r"\$?[0-9]+"
_REF_CORE = rf"(?:{_CELL}|{_COL}|{_ROW})"
_REF_FULL = re.compile(
    rf"(?P<core>{_REF_CORE})(?:\s*:\s*(?P<core2>{_REF_CORE}))?$")
_NUM_RE = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_IDENT_RE = re.compile(r"[A-Za-z_\\][A-Za-z0-9_.]*")
_ERRLIT_RE = re.compile(r"#(?:N/A|VALUE!|REF!|DIV/0!|NUM!|NAME\?|NULL!|GETTING_DATA)")
_SHEET_NAME_RE = re.compile(r"[A-Za-z0-9_\. ]+")


def _looks_like_ref(word: str) -> bool:
    return _REF_FULL.match(word) is not None


def _ref_node(text, start, end, sheet=None, book=None, full=None):
    """Build a ref node from its core text (already validated)."""
    m = _REF_FULL.match(text.replace(" ", ""))
    core = m.group("core")
    core2 = m.group("core2")

    def classify(c):
        if re.fullmatch(r"\$?[A-Za-z]{1,3}\$?[0-9]+", c):
            return "cell"
        if re.fullmatch(r"\$?[A-Za-z]{1,3}", c):
            return "col"
        return "row"

    kind = classify(core)
    if core2:
        kind = "range" if kind == "cell" else ("col" if kind == "col" else "row")
    return {
        "type": "ref", "text": text, "full": full or text,
        "start": start, "end": end,
        "sheet": sheet, "book": book, "kind": kind,
        "a1": core, "a2": core2,
    }


def tokenize(src: str):
    toks = []
    i, n = 0, len(src)
    while i < n:
        ch = src[i]
        if ch.isspace():
            i += 1
            continue
        start = i
        # string literal
        if ch == '"':
            j = i + 1
            buf = []
            while j < n:
                if src[j] == '"':
                    if j + 1 < n and src[j + 1] == '"':
                        buf.append('"')
                        j += 2
                        continue
                    j += 1
                    break
                buf.append(src[j])
                j += 1
            else:
                raise FormulaError("unterminated string", start)
            toks.append(Tok("STR", src[i:j], i, j, "".join(buf)))
            i = j
            continue
        # quoted sheet name 'My Sheet'!A1
        if ch == "'":
            j = i + 1
            buf = []
            while j < n:
                if src[j] == "'":
                    if j + 1 < n and src[j + 1] == "'":
                        buf.append("'")
                        j += 2
                        continue
                    j += 1
                    break
                buf.append(src[j])
                j += 1
            else:
                raise FormulaError("unterminated quoted name", start)
            sheet = "".join(buf)
            if j < n and src[j] == "!":
                ref, j2 = _scan_ref_after_bang(src, j + 1, sheet=sheet, full_start=i)
                toks.append(Tok("REF", src[i:j2], i, j2, ref))
                i = j2
                continue
            toks.append(Tok("NAME", src[i:j], i, j, sheet))
            i = j
            continue
        # external workbook [Book.xlsx]Sheet!A1
        if ch == "[":
            j = src.find("]", i)
            if j < 0:
                raise FormulaError("unterminated [", start)
            book = src[i + 1:j]
            k = j + 1
            # optional quoted sheet
            if k < n and src[k] == "'":
                q = k + 1
                buf = []
                while q < n:
                    if src[q] == "'":
                        if q + 1 < n and src[q + 1] == "'":
                            buf.append("'")
                            q += 2
                            continue
                        q += 1
                        break
                    buf.append(src[q])
                    q += 1
                sheet = "".join(buf)
                k = q
            else:
                m = _SHEET_NAME_RE.match(src, k)
                sheet = m.group(0).strip() if m else ""
                k = m.end() if m else k
            if k < n and src[k] == "!":
                ref, j2 = _scan_ref_after_bang(src, k + 1, sheet=sheet, book=book, full_start=i)
                toks.append(Tok("REF", src[i:j2], i, j2, ref))
                i = j2
                continue
            raise FormulaError("external name without reference", start)
        # error literal
        if ch == "#":
            m = _ERRLIT_RE.match(src, i)
            if m:
                toks.append(Tok("ERRLIT", m.group(0), i, m.end(), m.group(0)))
                i = m.end()
                continue
            raise FormulaError("unknown error literal", start)
        # number (or a whole-row range like 3:3)
        if ch.isdigit() or (ch == "." and i + 1 < n and src[i + 1].isdigit()):
            m = _NUM_RE.match(src, i)
            text = m.group(0)
            j = m.end()
            if ("." not in text and "e" not in text and "E" not in text
                    and j < n and src[j] == ":"
                    and j + 1 < n and src[j + 1].isdigit()):
                m2 = _NUM_RE.match(src, j + 1)
                full = src[i:m2.end()]
                toks.append(Tok("REF", full, i, m2.end(),
                                _ref_node(full, i, m2.end())))
                i = m2.end()
                continue
            val = float(text) if any(c in text for c in ".eE") else int(text)
            toks.append(Tok("NUM", text, i, j, val))
            i = j
            continue
        # absolute ref starting with $ ($A$1, $A:$A ...)
        if ch == "$":
            ref_end = _try_scan_ref(src, i)
            if ref_end is not None:
                text = src[i:ref_end]
                toks.append(Tok("REF", text, i, ref_end,
                                _ref_node(text, i, ref_end)))
                i = ref_end
                continue
            raise FormulaError("unexpected character '$'", start)
        # operators / punctuation
        two = src[i:i + 2]
        if two in ("<>", "<=", ">="):
            toks.append(Tok("OP", two, i, i + 2))
            i += 2
            continue
        if ch in "+-*/^&=<>%(),;:{}":
            toks.append(Tok("OP", ch, i, i + 1))
            i += 1
            continue
        # identifier / function / sheet prefix / bare ref / defined name
        m = _IDENT_RE.match(src, i)
        if m:
            word = m.group(0)
            j = m.end()
            # sheet prefix: Name!A1
            if j < n and src[j] == "!":
                ref, j2 = _scan_ref_after_bang(src, j + 1, sheet=word, full_start=i)
                toks.append(Tok("REF", src[i:j2], i, j2, ref))
                i = j2
                continue
            upper = word.upper()
            if upper in ("TRUE", "FALSE"):
                toks.append(Tok("BOOL", word, i, j, upper == "TRUE"))
                i = j
                continue
            # range written with spaces removed check incl. colon handled
            # by parser-level: try ref core possibly followed by ':'
            ref_end = _try_scan_ref(src, i)
            if ref_end is not None:
                text = src[i:ref_end]
                toks.append(Tok("REF", text, i, ref_end,
                                _ref_node(text, i, ref_end)))
                i = ref_end
                continue
            if j < n and src[j] == "(":
                toks.append(Tok("FUNC", word, i, j, word.upper()))
                i = j
                continue
            toks.append(Tok("NAME", word, i, j, word))
            i = j
            continue
        raise FormulaError(f"unexpected character {ch!r}", i)
    toks.append(Tok("EOF", "", n, n))
    return toks


def _try_scan_ref(src, i):
    """If a cell/range reference starts at i, return its end offset."""
    m = re.compile(_REF_CORE).match(src, i)
    if not m:
        return None
    end = m.end()
    # must not be followed by '(' (that would be a function) or ident chars
    if end < len(src) and src[end] == "(":
        return None
    if end < len(src) and (src[end].isalnum() or src[end] in "_.$"):
        # e.g. LOG10( is a function, A1B2 is a name
        if src[end] == "(":
            return None
        # word continues -> not a bare ref (could still be ref if digits then letters? no)
        if re.compile(_REF_CORE).match(src, i).group(0) != src[i:end]:
            return None
        # A1B: treat as name
        return None
    if end < len(src) and src[end] == ":":
        m2 = re.compile(_REF_CORE).match(src, end + 1)
        if m2:
            return m2.end()
        return end
    return end


def _scan_ref_after_bang(src, i, sheet=None, book=None, full_start=None):
    end = _try_scan_ref(src, i)
    if end is None:
        raise FormulaError("expected cell reference after '!'", i)
    text = src[i:end]
    fs = i if full_start is None else full_start
    return _ref_node(text, fs, end, sheet=sheet, book=book,
                     full=src[fs:end]), end


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class _Parser:
    def __init__(self, toks, src):
        self.toks = toks
        self.src = src
        self.pos = 0

    def peek(self):
        return self.toks[self.pos]

    def next(self):
        t = self.toks[self.pos]
        self.pos += 1
        return t

    def expect_op(self, op):
        t = self.next()
        if t.kind != "OP" or t.text != op:
            raise FormulaError(f"expected {op!r}", t.start)
        return t

    def parse(self):
        node = self.parse_comparison()
        t = self.peek()
        if t.kind != "EOF":
            raise FormulaError("unexpected trailing input", t.start)
        return node

    def parse_comparison(self):
        node = self.parse_concat()
        while self.peek().kind == "OP" and self.peek().text in (
                "=", "<>", "<", ">", "<=", ">="):
            op = self.next()
            right = self.parse_concat()
            node = {"type": "binop", "op": op.text, "left": node,
                    "right": right, "start": node["start"], "end": right["end"]}
        return node

    def parse_concat(self):
        node = self.parse_additive()
        while self.peek().kind == "OP" and self.peek().text == "&":
            op = self.next()
            right = self.parse_additive()
            node = {"type": "binop", "op": "&", "left": node, "right": right,
                    "start": node["start"], "end": right["end"]}
        return node

    def parse_additive(self):
        node = self.parse_multiplicative()
        while self.peek().kind == "OP" and self.peek().text in ("+", "-"):
            op = self.next()
            right = self.parse_multiplicative()
            node = {"type": "binop", "op": op.text, "left": node,
                    "right": right, "start": node["start"], "end": right["end"]}
        return node

    def parse_multiplicative(self):
        node = self.parse_power()
        while self.peek().kind == "OP" and self.peek().text in ("*", "/"):
            op = self.next()
            right = self.parse_power()
            node = {"type": "binop", "op": op.text, "left": node,
                    "right": right, "start": node["start"], "end": right["end"]}
        return node

    def parse_power(self):
        node = self.parse_unary()
        while self.peek().kind == "OP" and self.peek().text == "^":
            op = self.next()
            right = self.parse_unary()
            node = {"type": "binop", "op": "^", "left": node, "right": right,
                    "start": node["start"], "end": right["end"]}
        return node

    def parse_unary(self):
        t = self.peek()
        if t.kind == "OP" and t.text in ("+", "-"):
            self.next()
            operand = self.parse_unary()
            return {"type": "unop", "op": t.text, "operand": operand,
                    "start": t.start, "end": operand["end"]}
        return self.parse_postfix()

    def parse_postfix(self):
        node = self.parse_primary()
        while self.peek().kind == "OP" and self.peek().text == "%":
            t = self.next()
            node = {"type": "unop", "op": "%", "operand": node,
                    "start": node["start"], "end": t.end}
        return node

    def parse_primary(self):
        t = self.next()
        if t.kind == "NUM":
            return {"type": "num", "value": t.value, "start": t.start, "end": t.end}
        if t.kind == "STR":
            return {"type": "str", "value": t.value, "start": t.start, "end": t.end}
        if t.kind == "BOOL":
            return {"type": "bool", "value": t.value, "start": t.start, "end": t.end}
        if t.kind == "ERRLIT":
            return {"type": "errlit", "value": t.value, "start": t.start, "end": t.end}
        if t.kind == "REF":
            return t.value
        if t.kind == "NAME":
            return {"type": "name", "text": t.value, "start": t.start, "end": t.end}
        if t.kind == "FUNC":
            self.expect_op("(")
            args = []
            if not (self.peek().kind == "OP" and self.peek().text == ")"):
                while True:
                    if self.peek().kind == "OP" and self.peek().text in (",", ";"):
                        args.append(None)  # omitted argument
                        self.next()
                        continue
                    args.append(self.parse_comparison())
                    if self.peek().kind == "OP" and self.peek().text in (",", ";"):
                        self.next()
                        continue
                    break
            close = self.expect_op(")")
            return {"type": "func", "name": t.value, "args": args,
                    "start": t.start, "end": close.end}
        if t.kind == "OP" and t.text == "(":
            inner = self.parse_comparison()
            close = self.expect_op(")")
            return {"type": "paren", "operand": inner,
                    "start": t.start, "end": close.end}
        if t.kind == "OP" and t.text == "{":
            rows = [[]]
            while True:
                rows[-1].append(self.parse_unary())
                nt = self.next()
                if nt.kind == "OP" and nt.text == ",":
                    continue
                if nt.kind == "OP" and nt.text in (";", "\\"):
                    rows.append([])
                    continue
                if nt.kind == "OP" and nt.text == "}":
                    return {"type": "array", "rows": rows,
                            "start": t.start, "end": nt.end}
                raise FormulaError("bad array constant", nt.start)
        raise FormulaError(f"unexpected token {t.text!r}", t.start)


def parse_formula(src: str):
    """Parse formula text (with or without a leading '=') into an AST."""
    text = src.strip()
    if text.startswith("="):
        text = text[1:]
    toks = tokenize(text)
    try:
        return _Parser(toks, text).parse(), text
    except RecursionError:
        # Pathologically nested input (thousands of parentheses) must
        # surface as an ordinary parse error, not crash the caller.
        raise FormulaError("formula too deeply nested", 0) from None


# ---------------------------------------------------------------------------
# AST utilities
# ---------------------------------------------------------------------------

def children(node):
    if node is None:
        return []
    t = node["type"]
    if t == "func":
        return [a for a in node["args"] if a is not None]
    if t == "binop":
        return [node["left"], node["right"]]
    if t in ("unop", "paren"):
        return [node["operand"]]
    if t == "array":
        return [c for row in node["rows"] for c in row]
    return []


def walk(node):
    """Yield node and all descendants, pre-order."""
    yield node
    for c in children(node):
        yield from walk(c)


def collect_refs(root):
    """All ref nodes in first-appearance order, de-duplicated by key."""
    seen = {}
    for nd in walk(root):
        if nd["type"] == "ref":
            seen.setdefault(ref_key(nd), nd)
    return list(seen.values())


def ref_key(node):
    parts = []
    if node.get("book"):
        parts.append(f"[{node['book']}]")
    if node.get("sheet"):
        parts.append(f"{node['sheet']}!")
    parts.append(node["text"].replace("$", "").replace(" ", "").upper())
    return "".join(parts)


def max_func_depth(node, depth=0):
    if node["type"] == "func":
        depth += 1
    best = depth
    for c in children(node):
        best = max(best, max_func_depth(c, depth))
    return best


def col_to_num(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch.upper()) - 64)
    return n


def num_to_col(n: int) -> str:
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def split_cell(a1: str):
    m = re.fullmatch(r"\$?([A-Za-z]{1,3})\$?([0-9]+)", a1)
    if not m:
        return None, None
    return m.group(1).upper(), int(m.group(2))
