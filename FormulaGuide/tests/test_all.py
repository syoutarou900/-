# -*- coding: utf-8 -*-
"""Unit tests: parser, evaluator, explanations, risks, classifiers."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import codeexplain
import fxengine
import fxeval
import fxexplain
from fxdict import FUNCTIONS


def parse(s):
    return fxengine.parse_formula(s)[0]


def ev(s, env=None):
    root = parse(s)
    e = fxeval.Evaluator(env or {})
    return e.evaluate_all(root)


# ---------------------------------------------------------------- parser
def test_parse_nesting():
    root = parse("=IF(A1>0,SUM(B1:B3),AVERAGE(C1:C3))")
    assert root["type"] == "func" and root["name"] == "IF"
    assert fxengine.max_func_depth(root) == 2
    names = [n["name"] for n in fxengine.walk(root) if n["type"] == "func"]
    assert names == ["IF", "SUM", "AVERAGE"]


def test_parse_refs_variants():
    root = parse("=$A$1+Sheet1!B2+'My Sheet'!C3")
    refs = fxengine.collect_refs(root)
    assert [r["full"] for r in refs] == ["$A$1", "Sheet1!B2", "'My Sheet'!C3"]
    assert refs[1]["sheet"] == "Sheet1"


def test_parse_external_ref():
    root = parse("=[Book1.xlsx]Data!A1*2")
    refs = fxengine.collect_refs(root)
    assert refs[0]["book"] == "Book1.xlsx"
    assert refs[0]["sheet"] == "Data"


def test_parse_string_with_quotes():
    root = parse('=IF(A1="say ""hi""","yes","no")')
    s = root["args"][0]["right"]
    assert s["type"] == "str" and s["value"] == 'say "hi"'


def test_parse_whole_column_and_row():
    root = parse("=SUM(A:A)+SUM(3:3)")
    kinds = [r["kind"] for r in fxengine.collect_refs(root)]
    assert kinds == ["col", "row"]


def test_parse_percent_and_concat():
    root = parse('=A1*10%&"done"')
    assert root["type"] == "binop" and root["op"] == "&"


def test_parse_array_constant():
    root = parse("=SUM({1,2;3,4})")
    arr = root["args"][0]
    assert arr["type"] == "array" and arr["rows"][1][0]["value"] == 3


def test_parse_without_equals_and_semicolon_sep():
    root = parse("SUM(A1;5)")
    assert root["name"] == "SUM" and len(root["args"]) == 2


def test_parse_error_raises():
    try:
        parse("=SUM(A1,")
        assert False, "should raise"
    except fxengine.FormulaError:
        pass


def test_function_names_not_refs():
    root = parse("=LOG10(A1)+IF(B1,1,2)")
    names = [n["name"] for n in fxengine.walk(root) if n["type"] == "func"]
    assert set(names) == {"LOG10", "IF"}


# ------------------------------------------------------------- evaluator
def test_eval_arithmetic():
    assert ev("=1+2*3") == 7
    assert ev("=(1+2)*3") == 9
    assert ev("=2^3") == 8
    assert ev("=50%") == 0.5
    assert ev('="a"&"b"') == "ab"


def test_eval_sum_range():
    assert ev("=SUM(A1:A3)", {"A1:A3": [1, 2, 3]}) == 6
    assert ev("=AVERAGE(A1:A3)", {"A1:A3": [1, 2, 3]}) == 2


def test_eval_if_lazy():
    assert ev('=IF(A1>=60,"pass","fail")', {"A1": 80}) == "pass"
    assert ev('=IF(A1>=60,"pass","fail")', {"A1": 10}) == "fail"


def test_eval_vlookup_exact():
    env = {"A2": "X1", "Sheet1!B2:D10": [["X1", "foo", 100], ["X2", "bar", 200]]}
    assert ev('=VLOOKUP(A2,Sheet1!$B$2:$D$10,3,FALSE)', env) == 100
    assert ev('=IFERROR(VLOOKUP(A2,Sheet1!$B$2:$D$10,3,FALSE),"なし")',
              {"A2": "ZZ", "Sheet1!B2:D10": [["X1", "foo", 100]]}) == "なし"


def test_eval_cell_in_range():
    env = {"B2:D10": [["a", "b", 5], ["c", "d", 6]]}
    assert ev("=C3", env) == "d"
    assert ev("=D2", env) == 5


def test_eval_sumif_countif():
    env = {"A1:A3": ["x", "y", "x"], "B1:B3": [10, 20, 30]}
    assert ev('=SUMIF(A1:A3,"x",B1:B3)', env) == 40
    assert ev('=COUNTIF(A1:A3,"x")', env) == 2
    assert ev('=SUMIF(B1:B3,">15")', env) == 50


def test_eval_text_funcs():
    assert ev('=LEFT("abcdef",3)') == "abc"
    assert ev('=MID("abcdef",2,3)') == "bcd"
    assert ev('=LEN("abc")') == 3
    assert ev('=TEXT(0.5,"0%")') == "50%"
    assert ev('=CONCAT("a","b")') == "ab"


def test_eval_index_match():
    env = {"A1:A3": [10, 20, 30]}
    assert ev("=INDEX(A1:A3,2)", env) == 20
    assert ev("=MATCH(20,A1:A3,0)", env) == 2
    assert ev("=INDEX(A1:A3,MATCH(30,A1:A3,0))", env) == 30


def test_eval_dates():
    v = ev('=DATE(2026,1,15)')
    assert ev("=YEAR(A1)", {"A1": v}) == 2026
    assert ev('=TEXT(DATE(2026,1,5),"yyyy/mm/dd")') == "2026/01/05"


def test_eval_unavailable_not_faked():
    root = parse("=INDIRECT(A1)")
    e = fxeval.Evaluator({"A1": "B2"})
    try:
        e.evaluate_all(root)
        assert False
    except fxeval.Unavailable:
        pass
    root = parse("=SUM(A1)")
    e = fxeval.Evaluator({})
    try:
        e.evaluate_all(root)
        assert False
    except fxeval.Unavailable as u:
        assert u.reason == "no_sample"


def test_eval_div_zero_error_value():
    v = ev("=1/A1", {"A1": 0})
    assert isinstance(v, fxeval.Err) and v.code == "#DIV/0!"


# ----------------------------------------------------------- explanation
def test_explain_steps_order_innermost_first():
    root, src = fxengine.parse_formula(
        '=IFERROR(VLOOKUP(A2,Sheet1!$B$2:$D$10,3,FALSE),"なし")')
    ex = fxexplain.explain_formula(root, src, "ja")
    assert [s["name"] for s in ex["steps"]] == ["VLOOKUP", "IFERROR"]
    assert ex["summary"]
    assert ex["steps"][0]["looks"] == "A2, Sheet1!$B$2:$D$10"


def test_explain_unknown_function_note():
    root, src = fxengine.parse_formula("=MYFUNC(A1)")
    ex = fxexplain.explain_formula(root, src, "en")
    assert ex["steps"][0]["no_dict"] is True


def test_explain_all_languages():
    root, src = fxengine.parse_formula("=SUM(A1:A10)")
    for lang in ("ja", "en", "es", "zh", "fr", "de", "pt", "ru", "it",
                 "tr", "ar", "id", "ko"):
        ex = fxexplain.explain_formula(root, src, lang)
        assert ex["summary"] and ex["steps"][0]["text"]


def test_dict_coverage():
    assert len(FUNCTIONS) >= 60


# ----------------------------------------------------------------- risks
def _risk_kinds(formula):
    root, src = fxengine.parse_formula(formula)
    return [r["kind"] for r in fxexplain.find_risks(root, src, "en")]


def test_risk_external():
    assert "external" in _risk_kinds("=[Book.xlsx]S!A1")


def test_risk_volatile():
    assert "volatile" in _risk_kinds("=TODAY()+A1")
    assert "volatile" in _risk_kinds("=INDIRECT(A1)")


def test_risk_approx_lookup():
    assert "approx" in _risk_kinds("=VLOOKUP(A1,B1:C9,2)")
    assert "approx" not in _risk_kinds("=VLOOKUP(A1,B1:C9,2,FALSE)")


def test_risk_iferror_and_magic():
    kinds = _risk_kinds('=IFERROR(A1/B1,"")')
    assert "iferror" in kinds and "divzero" in kinds
    assert "magic" in _risk_kinds("=VLOOKUP(A1,B1:C9,2,FALSE)")  # column index 2
    assert "magic" in _risk_kinds('=LEFT(A1,3)')


def test_risk_nesting_and_wholecol():
    assert "nesting" in _risk_kinds("=IF(IF(IF(IF(A1,1,2),3,4),5,6),7,8)")
    assert "wholecol" in _risk_kinds("=SUM(A:A)")


def test_risk_spans_point_at_fragment():
    root, src = fxengine.parse_formula("=TODAY()+A1")
    risks = fxexplain.find_risks(root, src, "ja")
    vol = [r for r in risks if r["kind"] == "volatile"][0]
    assert src[vol["start"]:vol["end"]].startswith("TODAY")


# ------------------------------------------------------------- detection
def test_detect():
    assert codeexplain.detect_type("=SUM(A1)") == "formula"
    assert codeexplain.detect_type("SUM(A1:A9)*2") == "formula"
    assert codeexplain.detect_type(
        "Sub Foo()\n Dim x As Long\nEnd Sub") == "vba"
    assert codeexplain.detect_type(
        "import os\ndef main():\n    pass") == "python"
    assert codeexplain.detect_type("hello world") == "generic"


# ------------------------------------------------------------ classifiers
def test_python_explain():
    src = ("import os\n\n"
           "def cleanup(path):\n"
           "    for f in os.listdir(path):\n"
           "        os.remove(f)\n"
           "    return True\n")
    res = codeexplain.explain_python(src, "en")
    assert res["procedures"][0]["name"] == "cleanup"
    assert res["stats"]["loops"] == 1
    assert any(r["kind"] == "file_delete" for r in res["risks"])
    kinds = {b["kind"] for b in res["blocks"]}
    assert "loop" in kinds and "return" in kinds


def test_vba_explain():
    src = ("Sub SendReport()\n"
           "    Dim ws As Worksheet\n"
           "    Set ws = Worksheets(1)\n"
           "    If ws Is Nothing Then\n"
           "        MsgBox \"none\"\n"
           "    End If\n"
           "    Kill \"C:\\tmp\\old.txt\"\n"
           "End Sub\n")
    res = codeexplain.explain_vba(src, "ja")
    assert res["procedures"][0]["name"] == "SendReport"
    assert any(r["kind"] == "file_delete" for r in res["risks"])
    kinds = {b["kind"] for b in res["blocks"]}
    assert "declaration" in kinds and "condition" in kinds


def test_vba_purpose_guess():
    res = codeexplain.explain_vba("Sub SendMail()\nEnd Sub\n", "en")
    assert res["procedures"][0]["purpose"]


def test_i18n_all_languages_have_core_keys():
    from i18n import STRINGS, LANGS
    for code, _name in LANGS:
        d = STRINGS[code]
        for key in ("analyze", "summary_title", "draft_banner",
                    "risk_magic", "eval_unavailable"):
            assert d.get(key), (code, key)
