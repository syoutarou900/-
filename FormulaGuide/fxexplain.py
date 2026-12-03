# -*- coding: utf-8 -*-
"""Explanation generation and risk flags for a parsed formula.

Steps are produced in calculation order (post-order: innermost
first).  Every step knows its AST node so the UI can link step cards
to blocks in the anatomy map and to a span of the source text.
"""

from __future__ import annotations

from fxdict import FUNCTIONS, VOLATILE
from fxengine import children, collect_refs, max_func_depth, ref_key, walk
from i18n import tr


def _frag(src, node):
    return src[node["start"]:node["end"]]


def _refs_text(node, src):
    refs = collect_refs(node)
    return ", ".join(r["full"] for r in refs)


def _dict_desc(name, lang):
    e = FUNCTIONS.get(name)
    if not e:
        return None
    return e.get(lang) or e.get("en") or e.get("ja")


def describe_node(node, src, lang):
    """One plain-language sentence for a single node."""
    t = node["type"]
    if t == "func":
        desc = _dict_desc(node["name"], lang)
        if desc:
            return desc
        return tr(lang, "step_func_generic").format(name=node["name"])
    if t == "binop":
        # The raw operator symbol reads clearly in every language
        # ("A1 >= 60"); word forms produced broken word order in
        # several languages.
        return tr(lang, "step_binop").format(
            left=_frag(src, node["left"]), opname=node["op"],
            right=_frag(src, node["right"]))
    if t == "unop":
        if node["op"] == "%":
            return tr(lang, "step_unop_pct")
        return tr(lang, "step_unop_neg")
    return _frag(src, node)


def build_steps(root, src, lang):
    """Post-order steps for func/binop/unop nodes."""
    steps = []

    def visit(node, depth):
        for c in children(node):
            visit(c, depth + 1 if node["type"] == "func" else depth)
        if node["type"] in ("func", "binop", "unop"):
            steps.append({
                "node": node,
                "kind": node["type"],
                "name": node.get("name") or node.get("op"),
                "fragment": _frag(src, node),
                "looks": _refs_text(node, src),
                "text": describe_node(node, src, lang),
                "no_dict": node["type"] == "func"
                           and node["name"] not in FUNCTIONS,
                "depth": depth,
            })

    visit(root, 0)
    for i, s in enumerate(steps, 1):
        s["order"] = i
    return steps


def build_summary(root, src, lang):
    refs = collect_refs(root)
    refs_txt = ", ".join(r["full"] for r in refs) if refs else tr(lang, "summary_norefs")
    if root["type"] == "func" and root["name"] == "IF" and len(root["args"]) >= 3:
        return tr(lang, "summary_if").format(
            cond=_frag(src, root["args"][0]),
            yes=_frag(src, root["args"][1]),
            no=_frag(src, root["args"][2]))
    if root["type"] == "func":
        desc = _dict_desc(root["name"], lang)
        if desc:
            return tr(lang, "summary_func").format(refs=refs_txt, desc=desc)
    if root["type"] == "paren":
        return build_summary(root["operand"], src, lang)
    return tr(lang, "summary_plain").format(refs=refs_txt)


# ---------------------------------------------------------------------------
# Risk flags
# ---------------------------------------------------------------------------

def find_risks(root, src, lang):
    risks = []

    def add(kind, node, **kw):
        risks.append({
            "kind": kind,
            "start": node["start"], "end": node["end"],
            "fragment": _frag(src, node),
            "title": tr(lang, f"risk_{kind}"),
            "detail": tr(lang, f"risk_{kind}_d").format(**kw) if kw or True else "",
            "node": node,
        })

    depth = max_func_depth(root)
    for node in walk(root):
        t = node["type"]
        if t == "ref":
            if node.get("book"):
                add("external", node, book=node["book"])
            if node["kind"] in ("col", "row"):
                add("wholecol", node, ref=node["full"])
        elif t == "func":
            name = node["name"]
            if name in VOLATILE:
                add("volatile", node, func=name)
            if name in ("VLOOKUP", "HLOOKUP"):
                a = node["args"]
                exact_ok = False
                if len(a) > 3 and a[3] is not None:
                    if a[3]["type"] == "bool" and a[3]["value"] is False:
                        exact_ok = True
                    elif a[3]["type"] == "num" and a[3]["value"] == 0:
                        exact_ok = True
                if not exact_ok:
                    add("approx", node, func=name)
            if name == "IFERROR":
                add("iferror", node)
            # magic constants: literal args (not the trailing exact-match
            # flag of lookups, not CHOOSE index) directly inside a call
            for idx, a in enumerate(node["args"]):
                if a is None:
                    continue
                if a["type"] in ("num", "str") and not (
                        name in ("VLOOKUP", "HLOOKUP") and idx == 3):
                    risks.append({
                        "kind": "magic",
                        "start": a["start"], "end": a["end"],
                        "fragment": _frag(src, a),
                        "title": tr(lang, "risk_magic"),
                        "detail": tr(lang, "risk_magic_d").format(
                            func=name, value=_frag(src, a)),
                        "node": a,
                    })
        elif t == "binop" and node["op"] == "/":
            r = node["right"]
            if r["type"] != "num" or r.get("value") == 0:
                if not (r["type"] == "num" and r.get("value") not in (0, None)):
                    add("divzero", node)
        elif t == "array":
            add("array", node)
    if depth >= 4:
        risks.append({
            "kind": "nesting", "start": root["start"], "end": root["end"],
            "fragment": _frag(src, root),
            "title": tr(lang, "risk_nesting"),
            "detail": tr(lang, "risk_nesting_d").format(depth=depth),
            "node": root,
        })
    risks.sort(key=lambda r: (r["start"], r["kind"]))
    return risks


def explain_formula(root, src, lang):
    return {
        "summary": build_summary(root, src, lang),
        "steps": build_steps(root, src, lang),
        "risks": find_risks(root, src, lang),
        "refs": collect_refs(root),
        "depth": max_func_depth(root),
    }
