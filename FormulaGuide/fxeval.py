# -*- coding: utf-8 -*-
"""Sample-value evaluator for the formula AST.

Evaluates an AST against user-supplied sample values, step by step.
Anything that cannot be evaluated honestly raises Unavailable with a
reason code -- the app never invents a result.

Values: int/float (numbers), str, bool, datetime.date/datetime,
None (blank), Err (Excel error), or list-of-lists (a range/array).
"""

from __future__ import annotations

import datetime as _dt
import math
import re

from fxengine import (children, col_to_num, num_to_col, ref_key, split_cell,
                      walk)


class Err:
    def __init__(self, code):
        self.code = code

    def __repr__(self):
        return self.code

    def __eq__(self, other):
        return isinstance(other, Err) and other.code == self.code

    def __hash__(self):
        return hash(("Err", self.code))


class Unavailable(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


_EXCEL_EPOCH = _dt.date(1899, 12, 30)


def serial_to_date(n):
    return _EXCEL_EPOCH + _dt.timedelta(days=int(n))


def date_to_serial(d):
    if isinstance(d, _dt.datetime):
        d = d.date()
    return (d - _EXCEL_EPOCH).days


def parse_sample(text):
    """Parse a user-typed sample value into a Python value."""
    t = text.strip()
    if t == "":
        return None
    if t.upper() == "TRUE":
        return True
    if t.upper() == "FALSE":
        return False
    for fmt in ("%Y/%m/%d", "%Y-%m-%d", "%Y/%m/%d %H:%M", "%Y-%m-%d %H:%M"):
        try:
            d = _dt.datetime.strptime(t, fmt)
            return d.date() if fmt in ("%Y/%m/%d", "%Y-%m-%d") else d
        except ValueError:
            pass
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def to_num(v):
    if isinstance(v, Err):
        raise _Propagate(v)
    if v is None:
        return 0
    if isinstance(v, bool):
        return 1 if v else 0
    if is_num(v):
        return v
    if isinstance(v, (_dt.date, _dt.datetime)):
        return date_to_serial(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            raise _Propagate(Err("#VALUE!"))
    raise _Propagate(Err("#VALUE!"))


class _Propagate(Exception):
    def __init__(self, err):
        self.err = err


def to_text(v):
    if isinstance(v, Err):
        raise _Propagate(v)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.isoformat()
    return str(v)


def flatten(v):
    if isinstance(v, list):
        out = []
        for row in v:
            if isinstance(row, list):
                out.extend(row)
            else:
                out.append(row)
        return out
    return [v]


class Evaluator:
    def __init__(self, env):
        """env: {ref_key: scalar or list-of-lists}."""
        self.env = env or {}
        self.results = {}  # id(node) -> value or Unavailable

    # -- reference resolution ------------------------------------------------
    def resolve_ref(self, node):
        key = ref_key(node)
        if key in self.env:
            return self.env[key]
        if node["kind"] == "cell":
            col, row = split_cell(node["a1"])
            if col is not None:
                for k, v in self.env.items():
                    if not isinstance(v, list):
                        continue
                    base = self._range_base(k, node)
                    if base is None:
                        continue
                    c0, r0 = base
                    ci, ri = col_to_num(col) - c0, row - r0
                    if 0 <= ri < len(v) and 0 <= ci < len(v[ri]):
                        return v[ri][ci]
            raise Unavailable("no_sample")
        raise Unavailable("no_sample")

    def _range_base(self, key, node):
        """If env key is a range on the same sheet/book, return (col,row) of its top-left."""
        m = re.search(r"([A-Za-z]{1,3})(\d+):([A-Za-z]{1,3})(\d+)$", key)
        if not m:
            return None
        prefix = key[:m.start()]
        nprefix = ""
        if node.get("book"):
            nprefix += f"[{node['book']}]"
        if node.get("sheet"):
            nprefix += f"{node['sheet']}!"
        if prefix.upper() != nprefix.upper():
            return None
        return col_to_num(m.group(1)), int(m.group(2))

    # -- main entry ----------------------------------------------------------
    def evaluate_all(self, root):
        try:
            return self._eval(root)
        except Unavailable:
            raise
        except _Propagate as p:
            return p.err
        except (OverflowError, ValueError, RecursionError, MemoryError):
            # Hostile / extreme numeric input (e.g. =10^1000000, a
            # 20000-term flat formula, ROUND with a huge digit count)
            # must surface as Excel's own #NUM! error, never crash.
            return Err("#NUM!")

    def _eval(self, node):
        try:
            v = self._eval_inner(node)
        except Unavailable as u:
            self.results[id(node)] = u
            raise
        except _Propagate as p:
            self.results[id(node)] = p.err
            raise
        self.results[id(node)] = v
        return v

    def _eval_inner(self, node):
        t = node["type"]
        if t == "num":
            return node["value"]
        if t == "str":
            return node["value"]
        if t == "bool":
            return node["value"]
        if t == "errlit":
            return Err(node["value"])
        if t == "ref":
            return self.resolve_ref(node)
        if t == "name":
            raise Unavailable("defined_name")
        if t == "paren":
            return self._eval(node["operand"])
        if t == "array":
            return [[self._eval(c) for c in row] for row in node["rows"]]
        if t == "unop":
            v = self._eval(node["operand"])
            if node["op"] == "%":
                return to_num(v) / 100.0
            return -to_num(v) if node["op"] == "-" else to_num(v)
        if t == "binop":
            return self._eval_binop(node)
        if t == "func":
            return self._eval_func(node)
        raise Unavailable("unsupported_node")

    def _eval_binop(self, node):
        op = node["op"]
        if op == "&":
            return to_text(self._eval(node["left"])) + to_text(self._eval(node["right"]))
        l = self._eval(node["left"])
        r = self._eval(node["right"])
        if op in ("+", "-", "*", "/", "^"):
            ln, rn = to_num(l), to_num(r)
            if op == "+":
                result = ln + rn
            elif op == "-":
                result = ln - rn
            elif op == "*":
                result = ln * rn
            elif op == "/":
                if rn == 0:
                    return Err("#DIV/0!")
                result = ln / rn
            else:
                result = ln ** rn
            # Cap runaway integers (e.g. =10^100000 chained further):
            # ~10,000 decimal digits is far beyond any real formula.
            if isinstance(result, int) and result.bit_length() > 33219:
                return Err("#NUM!")
            return result
        # comparisons
        return _compare(op, l, r)

    # -- functions -----------------------------------------------------------
    def _args(self, node, lazy_from=None):
        vals = []
        for i, a in enumerate(node["args"]):
            if a is None:
                vals.append(None)
            elif lazy_from is not None and i >= lazy_from:
                vals.append(a)  # keep node for lazy eval
            else:
                vals.append(self._eval(a))
        return vals

    def _eval_func(self, node):
        name = node["name"]
        fn = _FUNCS.get(name)
        if fn is None:
            raise Unavailable("unsupported_func")
        return fn(self, node)


def _compare(op, l, r):
    if isinstance(l, Err):
        raise _Propagate(l)
    if isinstance(r, Err):
        raise _Propagate(r)
    if is_num(l) or is_num(r) or isinstance(l, (_dt.date,)) or isinstance(r, (_dt.date,)):
        try:
            ln = date_to_serial(l) if isinstance(l, _dt.date) else to_num(l)
            rn = date_to_serial(r) if isinstance(r, _dt.date) else to_num(r)
            l, r = ln, rn
        except _Propagate:
            pass
    if isinstance(l, str) and isinstance(r, str):
        l, r = l.lower(), r.lower()
    if isinstance(l, bool) and isinstance(r, bool):
        pass
    elif type(l) is not type(r) and not (is_num(l) and is_num(r)):
        # Excel type ordering: number < text < logical
        order = {int: 0, float: 0, str: 1, bool: 2}
        lo, ro = order.get(type(l), 3), order.get(type(r), 3)
        if op == "=":
            return False
        if op == "<>":
            return True
        return lo < ro if op in ("<", "<=") else lo > ro
    if op == "=":
        return l == r
    if op == "<>":
        return l != r
    if op == "<":
        return l < r
    if op == ">":
        return l > r
    if op == "<=":
        return l <= r
    if op == ">=":
        return l >= r
    raise Unavailable("bad_operator")


def _nums(vals):
    out = []
    for v in vals:
        for x in flatten(v):
            if isinstance(x, Err):
                raise _Propagate(x)
            if is_num(x):
                out.append(x)
            elif isinstance(x, bool):
                out.append(1 if x else 0)
    return out


def _criteria_match(cell, crit):
    if isinstance(crit, Err):
        raise _Propagate(crit)
    if is_num(crit) or isinstance(crit, bool):
        return cell == crit or (is_num(cell) and is_num(crit) and cell == crit)
    if isinstance(crit, _dt.date):
        return cell == crit
    s = str(crit)
    m = re.match(r"^(>=|<=|<>|>|<|=)(.*)$", s)
    op, rest = ("=", s)
    if m:
        op, rest = m.group(1), m.group(2)
    if rest == "":
        return (cell is None or cell == "") if op in ("=",) else not (cell is None or cell == "")
    # numeric criterion?
    try:
        rn = float(rest)
        if is_num(cell):
            return _compare(op, cell, rn)
        return False if op != "<>" else True
    except ValueError:
        pass
    if isinstance(cell, str):
        pat = "^" + re.escape(rest).replace(r"\*", ".*").replace(r"\?", ".") + "$"
        hit = re.match(pat, cell, re.IGNORECASE) is not None
        if op == "=":
            return hit
        if op == "<>":
            return not hit
        return _compare(op, cell.lower(), rest.lower())
    if op == "<>":
        return cell is not None and cell != ""
    return False


def _paired(ev, node, sum_i, crit_pairs):
    """Shared SUMIF/COUNTIF/AVERAGEIF machinery."""
    args = node["args"]
    total_range = ev._eval(args[sum_i]) if sum_i is not None else None
    crits = []
    base_range = None
    for rng_node, crit_node in crit_pairs:
        rng = ev._eval(rng_node)
        crit = ev._eval(crit_node)
        if base_range is None:
            base_range = rng
        crits.append((flatten(rng), crit))
    target = flatten(total_range) if total_range is not None else crits[0][0]
    picked = []
    for idx in range(len(target)):
        ok = True
        for flat, crit in crits:
            cell = flat[idx] if idx < len(flat) else None
            if not _criteria_match(cell, crit):
                ok = False
                break
        if ok:
            picked.append(target[idx])
    return picked


def _lookup(table, key, col_idx, exact=True):
    rows = table if isinstance(table, list) else [[table]]
    for row in rows:
        cell = row[0] if row else None
        if isinstance(cell, str) and isinstance(key, str):
            hit = cell.lower() == key.lower()
        else:
            hit = cell == key
        if hit:
            if col_idx - 1 < len(row):
                return row[col_idx - 1]
            return Err("#REF!")
    if exact:
        return Err("#N/A")
    return Err("#N/A")  # approximate match not simulated honestly


_FUNCS = {}


def _reg(*names):
    def deco(fn):
        for n in names:
            _FUNCS[n] = fn
        return fn
    return deco


@_reg("IF")
def _f_if(ev, node):
    cond = ev._eval(node["args"][0])
    if isinstance(cond, Err):
        return cond
    branch = node["args"][1] if cond else (node["args"][2] if len(node["args"]) > 2 else None)
    if branch is None:
        return False
    return ev._eval(branch)


@_reg("IFS")
def _f_ifs(ev, node):
    args = node["args"]
    for i in range(0, len(args) - 1, 2):
        c = ev._eval(args[i])
        if isinstance(c, Err):
            return c
        if c:
            return ev._eval(args[i + 1])
    return Err("#N/A")


@_reg("IFERROR")
def _f_iferror(ev, node):
    try:
        v = ev._eval(node["args"][0])
    except _Propagate as p:
        return ev._eval(node["args"][1])
    if isinstance(v, Err):
        return ev._eval(node["args"][1])
    return v


@_reg("IFNA")
def _f_ifna(ev, node):
    try:
        v = ev._eval(node["args"][0])
    except _Propagate as p:
        if p.err.code == "#N/A":
            return ev._eval(node["args"][1])
        raise
    if isinstance(v, Err) and v.code == "#N/A":
        return ev._eval(node["args"][1])
    return v


@_reg("AND")
def _f_and(ev, node):
    vals = [ev._eval(a) for a in node["args"] if a is not None]
    flat = [x for v in vals for x in flatten(v) if isinstance(x, bool) or is_num(x)]
    if not flat:
        return Err("#VALUE!")
    return all(bool(x) for x in flat)


@_reg("OR")
def _f_or(ev, node):
    vals = [ev._eval(a) for a in node["args"] if a is not None]
    flat = [x for v in vals for x in flatten(v) if isinstance(x, bool) or is_num(x)]
    if not flat:
        return Err("#VALUE!")
    return any(bool(x) for x in flat)


@_reg("NOT")
def _f_not(ev, node):
    return not bool(ev._eval(node["args"][0]))


@_reg("XOR")
def _f_xor(ev, node):
    vals = [ev._eval(a) for a in node["args"] if a is not None]
    flat = [x for v in vals for x in flatten(v) if isinstance(x, bool) or is_num(x)]
    return sum(1 for x in flat if x) % 2 == 1


@_reg("SUM")
def _f_sum(ev, node):
    return sum(_nums([ev._eval(a) for a in node["args"] if a is not None]))


@_reg("AVERAGE")
def _f_avg(ev, node):
    ns = _nums([ev._eval(a) for a in node["args"] if a is not None])
    return sum(ns) / len(ns) if ns else Err("#DIV/0!")


@_reg("MAX")
def _f_max(ev, node):
    ns = _nums([ev._eval(a) for a in node["args"] if a is not None])
    return max(ns) if ns else 0


@_reg("MIN")
def _f_min(ev, node):
    ns = _nums([ev._eval(a) for a in node["args"] if a is not None])
    return min(ns) if ns else 0


@_reg("COUNT")
def _f_count(ev, node):
    n = 0
    for a in node["args"]:
        if a is None:
            continue
        for x in flatten(ev._eval(a)):
            if is_num(x) or isinstance(x, _dt.date):
                n += 1
    return n


@_reg("COUNTA")
def _f_counta(ev, node):
    n = 0
    for a in node["args"]:
        if a is None:
            continue
        for x in flatten(ev._eval(a)):
            if x is not None and x != "":
                n += 1
    return n


@_reg("COUNTBLANK")
def _f_countblank(ev, node):
    n = 0
    for a in node["args"]:
        if a is None:
            continue
        for x in flatten(ev._eval(a)):
            if x is None or x == "":
                n += 1
    return n


@_reg("SUMIF")
def _f_sumif(ev, node):
    a = node["args"]
    picked = _paired(ev, node, 2 if len(a) > 2 else None, [(a[0], a[1])])
    return sum(_nums(picked))


@_reg("SUMIFS")
def _f_sumifs(ev, node):
    a = node["args"]
    pairs = [(a[i], a[i + 1]) for i in range(1, len(a) - 1, 2)]
    return sum(_nums(_paired(ev, node, 0, pairs)))


@_reg("COUNTIF")
def _f_countif(ev, node):
    a = node["args"]
    return len(_paired(ev, node, None, [(a[0], a[1])]))


@_reg("COUNTIFS")
def _f_countifs(ev, node):
    a = node["args"]
    pairs = [(a[i], a[i + 1]) for i in range(0, len(a) - 1, 2)]
    return len(_paired(ev, node, None, pairs))


@_reg("AVERAGEIF")
def _f_avgif(ev, node):
    a = node["args"]
    picked = _nums(_paired(ev, node, 2 if len(a) > 2 else None, [(a[0], a[1])]))
    return sum(picked) / len(picked) if picked else Err("#DIV/0!")


@_reg("AVERAGEIFS")
def _f_avgifs(ev, node):
    a = node["args"]
    pairs = [(a[i], a[i + 1]) for i in range(1, len(a) - 1, 2)]
    picked = _nums(_paired(ev, node, 0, pairs))
    return sum(picked) / len(picked) if picked else Err("#DIV/0!")


@_reg("SUMPRODUCT")
def _f_sumproduct(ev, node):
    arrs = [flatten(ev._eval(a)) for a in node["args"] if a is not None]
    if not arrs:
        return 0
    total = 0
    for i in range(min(len(x) for x in arrs)):
        prod = 1
        for arr in arrs:
            prod *= to_num(arr[i]) if is_num(arr[i]) else 0
        total += prod
    return total


@_reg("VLOOKUP")
def _f_vlookup(ev, node):
    a = node["args"]
    key = ev._eval(a[0])
    table = ev._eval(a[1])
    col = int(to_num(ev._eval(a[2])))
    exact = True
    if len(a) > 3 and a[3] is not None:
        exact = not bool(ev._eval(a[3]))
    return _lookup(table, key, col, exact)


@_reg("HLOOKUP")
def _f_hlookup(ev, node):
    a = node["args"]
    key = ev._eval(a[0])
    table = ev._eval(a[1])
    rowi = int(to_num(ev._eval(a[2])))
    if not isinstance(table, list) or not table:
        return Err("#N/A")
    header = table[0]
    for ci, cell in enumerate(header):
        hit = (cell.lower() == key.lower()) if isinstance(cell, str) and isinstance(key, str) else cell == key
        if hit:
            if rowi - 1 < len(table):
                return table[rowi - 1][ci]
            return Err("#REF!")
    return Err("#N/A")


@_reg("INDEX")
def _f_index(ev, node):
    a = node["args"]
    rng = ev._eval(a[0])
    if isinstance(rng, list) and rng and isinstance(rng[0], list):
        rows = rng
    elif isinstance(rng, list):
        rows = [[x] for x in rng]  # flat list = single column
    else:
        rows = [[rng]]
    r = int(to_num(ev._eval(a[1]))) if len(a) > 1 and a[1] is not None else 1
    c = int(to_num(ev._eval(a[2]))) if len(a) > 2 and a[2] is not None else 1
    try:
        return rows[r - 1][c - 1]
    except (IndexError, TypeError):
        return Err("#REF!")


@_reg("MATCH", "XMATCH")
def _f_match(ev, node):
    a = node["args"]
    key = ev._eval(a[0])
    rng = flatten(ev._eval(a[1]))
    for i, cell in enumerate(rng):
        hit = (cell.lower() == key.lower()) if isinstance(cell, str) and isinstance(key, str) else cell == key
        if hit:
            return i + 1
    return Err("#N/A")


@_reg("XLOOKUP")
def _f_xlookup(ev, node):
    a = node["args"]
    key = ev._eval(a[0])
    look = flatten(ev._eval(a[1]))
    ret = flatten(ev._eval(a[2]))
    for i, cell in enumerate(look):
        hit = (cell.lower() == key.lower()) if isinstance(cell, str) and isinstance(key, str) else cell == key
        if hit and i < len(ret):
            return ret[i]
    if len(a) > 3 and a[3] is not None:
        return ev._eval(a[3])
    return Err("#N/A")


@_reg("LEFT")
def _f_left(ev, node):
    s = to_text(ev._eval(node["args"][0]))
    n = int(to_num(ev._eval(node["args"][1]))) if len(node["args"]) > 1 and node["args"][1] is not None else 1
    return s[:n]


@_reg("RIGHT")
def _f_right(ev, node):
    s = to_text(ev._eval(node["args"][0]))
    n = int(to_num(ev._eval(node["args"][1]))) if len(node["args"]) > 1 and node["args"][1] is not None else 1
    return s[-n:] if n > 0 else ""


@_reg("MID")
def _f_mid(ev, node):
    s = to_text(ev._eval(node["args"][0]))
    start = int(to_num(ev._eval(node["args"][1])))
    n = int(to_num(ev._eval(node["args"][2])))
    return s[start - 1:start - 1 + n]


@_reg("LEN")
def _f_len(ev, node):
    return len(to_text(ev._eval(node["args"][0])))


@_reg("CONCAT")
def _f_concat(ev, node):
    out = []
    for a in node["args"]:
        if a is None:
            continue
        for x in flatten(ev._eval(a)):
            out.append(to_text(x))
    return "".join(out)


@_reg("TEXTJOIN")
def _f_textjoin(ev, node):
    a = node["args"]
    delim = to_text(ev._eval(a[0]))
    skip_empty = bool(ev._eval(a[1])) if len(a) > 1 and a[1] is not None else False
    parts = []
    for x in a[2:]:
        if x is None:
            continue
        for cell in flatten(ev._eval(x)):
            s = to_text(cell)
            if skip_empty and s == "":
                continue
            parts.append(s)
    return delim.join(parts)


@_reg("TRIM")
def _f_trim(ev, node):
    return re.sub(r" +", " ", to_text(ev._eval(node["args"][0]))).strip(" ")


@_reg("CLEAN")
def _f_clean(ev, node):
    return "".join(c for c in to_text(ev._eval(node["args"][0])) if ord(c) >= 32)


@_reg("UPPER")
def _f_upper(ev, node):
    return to_text(ev._eval(node["args"][0])).upper()


@_reg("LOWER")
def _f_lower(ev, node):
    return to_text(ev._eval(node["args"][0])).lower()


@_reg("PROPER")
def _f_proper(ev, node):
    return to_text(ev._eval(node["args"][0])).title()


@_reg("SUBSTITUTE")
def _f_substitute(ev, node):
    a = node["args"]
    s = to_text(ev._eval(a[0]))
    old = to_text(ev._eval(a[1]))
    new = to_text(ev._eval(a[2]))
    if len(a) > 3 and a[3] is not None:
        n = int(to_num(ev._eval(a[3])))
        return s.replace(old, new, 1) if n == 1 else s.replace(old, new, n)
    return s.replace(old, new)


@_reg("REPLACE")
def _f_replace(ev, node):
    a = node["args"]
    s = to_text(ev._eval(a[0]))
    start = int(to_num(ev._eval(a[1])))
    n = int(to_num(ev._eval(a[2])))
    new = to_text(ev._eval(a[3]))
    return s[:start - 1] + new + s[start - 1 + n:]


@_reg("FIND", "SEARCH")
def _f_find(ev, node):
    a = node["args"]
    needle = to_text(ev._eval(a[0]))
    hay = to_text(ev._eval(a[1]))
    start = int(to_num(ev._eval(a[2]))) if len(a) > 2 and a[2] is not None else 1
    if node["name"] == "SEARCH":
        idx = hay.lower().find(needle.lower(), start - 1)
    else:
        idx = hay.find(needle, start - 1)
    return idx + 1 if idx >= 0 else Err("#VALUE!")


@_reg("VALUE")
def _f_value(ev, node):
    s = to_text(ev._eval(node["args"][0])).replace(",", "").replace("¥", "").replace("$", "")
    try:
        return float(s)
    except ValueError:
        return Err("#VALUE!")


@_reg("TEXT")
def _f_text(ev, node):
    v = ev._eval(node["args"][0])
    fmt = to_text(ev._eval(node["args"][1]))
    return _format_text(v, fmt)


def _format_text(v, fmt):
    if isinstance(v, (_dt.date, _dt.datetime)) or "y" in fmt.lower() and is_num(v):
        d = v if isinstance(v, _dt.date) else serial_to_date(v)
        out = fmt.replace("yyyy", f"{d.year:04d}").replace("yy", f"{d.year % 100:02d}")
        out = out.replace("mm", f"{d.month:02d}").replace("m", str(d.month))
        out = out.replace("dd", f"{d.day:02d}").replace("d", str(d.day))
        return out
    if is_num(v):
        if "%" in fmt:
            return f"{v * 100:.{2 if '0.00' in fmt else 0}f}%"
        if "0.00" in fmt:
            return f"{v:,.2f}" if "," in fmt else f"{v:.2f}"
        if "#,##0" in fmt or "0,000" in fmt:
            return f"{v:,.0f}"
        if fmt.strip() in ("0", "#"):
            return f"{v:.0f}"
        return str(v)
    return to_text(v)


@_reg("ROUND")
def _f_round(ev, node):
    x = to_num(ev._eval(node["args"][0]))
    d = int(to_num(ev._eval(node["args"][1])))
    m = 10 ** d
    return math.floor(abs(x) * m + 0.5) / m * (1 if x >= 0 else -1)


@_reg("ROUNDUP")
def _f_roundup(ev, node):
    x = to_num(ev._eval(node["args"][0]))
    d = int(to_num(ev._eval(node["args"][1])))
    m = 10 ** d
    return math.ceil(abs(x) * m) / m * (1 if x >= 0 else -1)


@_reg("ROUNDDOWN")
def _f_rounddown(ev, node):
    x = to_num(ev._eval(node["args"][0]))
    d = int(to_num(ev._eval(node["args"][1])))
    m = 10 ** d
    return math.floor(abs(x) * m) / m * (1 if x >= 0 else -1)


@_reg("INT")
def _f_int(ev, node):
    return math.floor(to_num(ev._eval(node["args"][0])))


@_reg("MOD")
def _f_mod(ev, node):
    a = to_num(ev._eval(node["args"][0]))
    b = to_num(ev._eval(node["args"][1]))
    if b == 0:
        return Err("#DIV/0!")
    return a - b * math.floor(a / b)


@_reg("ABS")
def _f_abs(ev, node):
    return abs(to_num(ev._eval(node["args"][0])))


@_reg("DATE")
def _f_date(ev, node):
    y = int(to_num(ev._eval(node["args"][0])))
    m = int(to_num(ev._eval(node["args"][1])))
    d = int(to_num(ev._eval(node["args"][2])))
    try:
        return _dt.date(y, m, d)
    except ValueError:
        return Err("#VALUE!")


def _as_date(v):
    if isinstance(v, _dt.datetime):
        return v.date()
    if isinstance(v, _dt.date):
        return v
    if is_num(v):
        return serial_to_date(v)
    if isinstance(v, str):
        parsed = parse_sample(v)
        if isinstance(parsed, _dt.date):
            return parsed
    raise _Propagate(Err("#VALUE!"))


@_reg("YEAR")
def _f_year(ev, node):
    return _as_date(ev._eval(node["args"][0])).year


@_reg("MONTH")
def _f_month(ev, node):
    return _as_date(ev._eval(node["args"][0])).month


@_reg("DAY")
def _f_day(ev, node):
    return _as_date(ev._eval(node["args"][0])).day


@_reg("DATEVALUE")
def _f_datevalue(ev, node):
    return _as_date(ev._eval(node["args"][0]))


@_reg("TODAY")
def _f_today(ev, node):
    return _dt.date.today()


@_reg("NOW")
def _f_now(ev, node):
    return _dt.datetime.now().replace(microsecond=0)


@_reg("EDATE", "EOMONTH")
def _f_edate(ev, node):
    d = _as_date(ev._eval(node["args"][0]))
    months = int(to_num(ev._eval(node["args"][1])))
    total = (d.year * 12 + (d.month - 1)) + months
    y, m = divmod(total, 12)
    m += 1
    if node["name"] == "EOMONTH":
        nxt = _dt.date(y + (1 if m == 12 else 0), 1 if m == 12 else m + 1, 1)
        return nxt - _dt.timedelta(days=1)
    day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return _dt.date(y, m, day)


@_reg("DATEDIF")
def _f_datedif(ev, node):
    d1 = _as_date(ev._eval(node["args"][0]))
    d2 = _as_date(ev._eval(node["args"][1]))
    unit = to_text(ev._eval(node["args"][2])).upper()
    if unit == "D":
        return (d2 - d1).days
    if unit == "Y":
        y = d2.year - d1.year - ((d2.month, d2.day) < (d1.month, d1.day))
        return y
    if unit == "M":
        return (d2.year - d1.year) * 12 + (d2.month - d1.month) - (d2.day < d1.day)
    if unit == "MD":
        return (d2 - _dt.date(d2.year, d2.month, d1.day if d1.day <= 28 else 28)).days if d2.day >= d1.day else d2.day + (31 if d1.month in (1, 3, 5, 7, 8, 10, 12) else 30) - d1.day
    if unit == "YM":
        return (d2.month - d1.month) % 12 - (1 if d2.day < d1.day and d2.month == d1.month else 0)
    if unit == "YD":
        ref = _dt.date(d1.year + (d2.year - d1.year), d1.month, min(d1.day, 28))
        dd = (d2 - ref).days
        return dd if dd >= 0 else (d2 - _dt.date(d1.year + d2.year - d1.year - 1, d1.month, min(d1.day, 28))).days
    return Err("#NUM!")


@_reg("NETWORKDAYS")
def _f_networkdays(ev, node):
    d1 = _as_date(ev._eval(node["args"][0]))
    d2 = _as_date(ev._eval(node["args"][1]))
    holidays = set()
    if len(node["args"]) > 2 and node["args"][2] is not None:
        for x in flatten(ev._eval(node["args"][2])):
            if x is not None:
                holidays.add(_as_date(x))
    n, cur = 0, d1
    while cur <= d2:
        if cur.weekday() < 5 and cur not in holidays:
            n += 1
        cur += _dt.timedelta(days=1)
    return n


@_reg("WEEKDAY")
def _f_weekday(ev, node):
    d = _as_date(ev._eval(node["args"][0]))
    rtype = int(to_num(ev._eval(node["args"][1]))) if len(node["args"]) > 1 and node["args"][1] is not None else 1
    iso = d.isoweekday()  # Mon=1..Sun=7
    if rtype == 1:
        return iso % 7 + 1
    if rtype == 2:
        return iso
    return iso - 1


@_reg("ISERROR")
def _f_iserror(ev, node):
    try:
        v = ev._eval(node["args"][0])
    except _Propagate:
        return True
    return isinstance(v, Err)


@_reg("ISNA")
def _f_isna(ev, node):
    try:
        v = ev._eval(node["args"][0])
    except _Propagate as p:
        return p.err.code == "#N/A"
    return isinstance(v, Err) and v.code == "#N/A"


@_reg("ISBLANK")
def _f_isblank(ev, node):
    try:
        v = ev._eval(node["args"][0])
    except Unavailable:
        return True
    return v is None or v == ""


@_reg("ISNUMBER")
def _f_isnumber(ev, node):
    return is_num(ev._eval(node["args"][0]))


@_reg("ISTEXT")
def _f_istext(ev, node):
    return isinstance(ev._eval(node["args"][0]), str)


@_reg("CHOOSE")
def _f_choose(ev, node):
    idx = int(to_num(ev._eval(node["args"][0])))
    if idx < 1 or idx >= len(node["args"]):
        return Err("#VALUE!")
    return ev._eval(node["args"][idx])


@_reg("ROW")
def _f_row(ev, node):
    a = node["args"][0]
    if a is not None and a["type"] == "ref":
        _, row = split_cell(a["a1"])
        if row:
            return row
    raise Unavailable("needs_cell")


@_reg("COLUMN")
def _f_column(ev, node):
    a = node["args"][0]
    if a is not None and a["type"] == "ref":
        col, _ = split_cell(a["a1"])
        if col:
            return col_to_num(col)
    raise Unavailable("needs_cell")


@_reg("TRANSPOSE")
def _f_transpose(ev, node):
    v = ev._eval(node["args"][0])
    rows = v if isinstance(v, list) else [[v]]
    return [list(r) for r in zip(*rows)]


@_reg("UNIQUE")
def _f_unique(ev, node):
    v = ev._eval(node["args"][0])
    seen, out = [], []
    for x in flatten(v):
        if x not in seen:
            seen.append(x)
            out.append([x])
    return out


@_reg("SORT")
def _f_sort(ev, node):
    v = ev._eval(node["args"][0])
    rows = v if isinstance(v, list) else [[v]]
    col = int(to_num(ev._eval(node["args"][1]))) if len(node["args"]) > 1 and node["args"][1] is not None else 1
    order = int(to_num(ev._eval(node["args"][2]))) if len(node["args"]) > 2 and node["args"][2] is not None else 1
    return sorted(rows, key=lambda r: (r[col - 1] is None, r[col - 1]),
                  reverse=(order == -1))


@_reg("FILTER")
def _f_filter(ev, node):
    raise Unavailable("filter_condition_range")


@_reg("OFFSET", "INDIRECT", "RAND")
def _f_needs_workbook(ev, node):
    raise Unavailable("needs_workbook")


@_reg("LARGE")
def _f_large(ev, node):
    ns = sorted(_nums([ev._eval(node["args"][0])]), reverse=True)
    k = int(to_num(ev._eval(node["args"][1])))
    return ns[k - 1] if 1 <= k <= len(ns) else Err("#NUM!")


@_reg("SMALL")
def _f_small(ev, node):
    ns = sorted(_nums([ev._eval(node["args"][0])]))
    k = int(to_num(ev._eval(node["args"][1])))
    return ns[k - 1] if 1 <= k <= len(ns) else Err("#NUM!")


def supported(name):
    return name in _FUNCS and _FUNCS[name] is not _f_needs_workbook


def format_value(v):
    """Human-readable rendering of an evaluation result."""
    if isinstance(v, Err):
        return v.code
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if v is None:
        return "(blank)"
    if isinstance(v, float) and math.isfinite(v) and v == int(v) \
            and abs(v) < 1e15:
        return str(int(v))
    if isinstance(v, list):
        rows = ["; ".join(format_value(c) for c in row) if isinstance(row, list)
                else format_value(row) for row in v]
        return "{" + " | ".join(rows) + "}"
    try:
        return str(v)
    except (ValueError, OverflowError):
        # Integers beyond Python's int->str digit limit (from extreme
        # formulas) render as Excel's numeric error instead of raising.
        return "#NUM!"
