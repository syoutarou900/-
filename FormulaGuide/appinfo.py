# -*- coding: utf-8 -*-
"""Centralised app identity.

The display name lives ONLY here. Other modules must import from this
file and must not hard-code the display name elsewhere.

FORMAL NAME: "FormulaGuide" (decided by the user on 2026-11-22).
The idea-sheet working name "CodeExplainer" was NOT used as the
shipped name: a web check on 2026-11-22 found many existing products
with that exact name (multiple VS Code extensions called
"Code Explainer", a PyPI package "code-explainer", several MCP
servers). The app was first built under the provisional name
"FormulaReader" and renamed to FormulaGuide once the user chose it
from the reported candidates (FormulaReader / PlainFormula /
FormulaGuide / FormulaLens).
The Japanese display name follows the idea sheet regardless:
main title 「コード・数式の意味翻訳」 with the nickname 「人間解説者」.
"""

APP_ID = "FormulaGuide"
FILE_BASE = "FormulaGuide"
APP_NAME_EN = "FormulaGuide"
APP_NAME_JA = "コード・数式の意味翻訳"
APP_NICKNAME_JA = "人間解説者"
VERSION = "1.0.0"


def display_name(lang: str) -> str:
    """Return the localised display name for *lang*.

    Japanese uses the Japanese name; every other language uses English.
    """
    if lang == "ja":
        return APP_NAME_JA
    return APP_NAME_EN
