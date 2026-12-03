# -*- coding: utf-8 -*-
"""Security-audit adversarial tests for FormulaGuide (2026-12-01).

Extreme formulas must surface as Excel-style errors (#NUM! /
FormulaError), never as uncaught OverflowError / ValueError /
RecursionError crashing the GUI slot that only expects FormulaError
and fxeval.Unavailable.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fxengine
import fxeval


def _eval(formula, env=None):
    root, _ = fxengine.parse_formula(formula)
    return fxeval.Evaluator(env or {}).evaluate_all(root)


def test_huge_power_is_num_error_not_crash():
    v = _eval("=10^1000000")
    assert isinstance(v, fxeval.Err) and v.code == "#NUM!"


def test_huge_round_digits_is_num_error():
    v = _eval("=ROUND(1.5,1000000)")
    assert isinstance(v, fxeval.Err) and v.code == "#NUM!"


def test_very_long_flat_formula_does_not_raise():
    v = _eval("=" + "1+" * 20000 + "1")
    assert v == 20001 or (isinstance(v, fxeval.Err) and v.code == "#NUM!")


def test_deeply_nested_parens_is_formula_error():
    try:
        fxengine.parse_formula("=" + "(" * 5000 + "1" + ")" * 5000)
    except fxengine.FormulaError:
        pass
    else:
        raise AssertionError("deep nesting must raise FormulaError")


def test_format_value_huge_int_and_inf():
    assert fxeval.format_value(10 ** 5000) == "#NUM!"
    assert fxeval.format_value(float("inf")) == "inf"
    assert fxeval.format_value(42) == "42"


def test_empty_and_garbage_formulas():
    for src in ("", "=", "=(((", "=\"unclosed", "=1/0"):
        try:
            v = _eval(src)
        except fxengine.FormulaError:
            continue
        except fxeval.Unavailable:
            continue
        assert v is not None
    assert _eval("=1/0").code == "#DIV/0!"


def test_normal_formulas_unaffected():
    assert _eval("=1+2*3") == 7
    assert _eval("=SUM(1,2,3)") == 6
    assert _eval("=10^10") == 10 ** 10
