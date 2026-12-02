# -*- coding: utf-8 -*-
"""Tier-selection tests for the official central-bank layer (fixtures only)."""
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core

D = Decimal


def _b(source, rates, date="2026-11-12"):
    name, tier = core.SOURCE_INFO[source]
    return {"source": source, "rates": dict(rates),
            "prov": {c: (source, tier) for c in rates},
            "dates": {c: date for c in rates}, "date": date}


def test_merge_official_beats_frankfurter_beats_erapi():
    off = _b("nbp", {"USD": D(1), "EUR": D("0.91"), "PLN": D("3.98")})
    frank = _b("frankfurter", {"USD": D(1), "EUR": D("0.90"), "JPY": D("160")})
    era = _b("erapi", {"USD": D(1), "EUR": D("0.99"), "JPY": D("161"), "VND": D("25000")})
    m = core.merge_rate_bundles([off, frank, era])
    assert m["rates"]["EUR"] == D("0.91")          # Tier1 wins
    assert m["prov"]["EUR"] == ("nbp", 1)
    assert m["rates"]["JPY"] == D("160")           # Tier2 fills
    assert m["prov"]["JPY"] == ("frankfurter", 2)
    assert m["rates"]["VND"] == D("25000")          # Tier3 last resort
    assert m["prov"]["VND"] == ("erapi", 3)
    cov = core.tier_coverage(m)
    assert cov == {1: 3, 2: 1, 3: 1}


def test_pair_label_uses_lowest_tier():
    off = _b("nbp", {"USD": D(1), "EUR": D("0.91"), "PLN": D("3.98")})
    era = _b("erapi", {"USD": D(1), "VND": D("25000")})
    m = core.merge_rate_bundles([off, era])
    out, rate, label = core.fx_convert(D("100"), "EUR", "PLN", "ref", {"bundle": m})
    assert "公式レート（中央銀行）による試算" in label
    assert "ポーランド国立銀行" in label
    out2, rate2, label2 = core.fx_convert(D("100"), "EUR", "VND", "ref", {"bundle": m})
    assert "公式基準レートではありません" in label2  # one Tier-3 leg poisons the pair label


def test_fred_parser_fixture():
    text = ("observation_date,DEXUSEU,DEXJPUS,DEXUSUK\n"
            "2026-11-05,1.1200,158.00,1.3400\n"
            "2026-11-06,1.1154,158.23,1.3371\n")
    b = core.parse_fred_csv(text)
    assert b["date"] == "2026-11-06"
    assert b["rates"]["JPY"] == D("158.23")
    # usd_per series are inverted to per-USD
    assert abs(b["rates"]["EUR"] - (D(1) / D("1.1154"))) < D("0.000001")
    assert b["prov"]["EUR"] == ("fred", 1)


def test_nbp_parser_fixture():
    text = ('[{"table":"A","effectiveDate":"2026-11-13","rates":['
            '{"currency":"x","code":"USD","mid":4.0},'
            '{"currency":"y","code":"EUR","mid":4.4}]}]')
    b = core.parse_nbp_json(text)
    assert b["rates"]["PLN"] == D("4.0")
    assert abs(b["rates"]["EUR"] - D("0.9090909090909090909090909091")) < D("1e-20")


def test_norges_parser_fixture():
    import json as _json
    doc = {"data": {
        "dataSets": [{"series": {
            "0:0:0:0": {"observations": {"0": ["9.5"]}},
            "0:1:0:0": {"observations": {"0": ["0.0070"]}}}}],
        "structure": {"dimensions": {
            "series": [
                {"id": "FREQ", "values": [{"id": "B"}]},
                {"id": "BASE_CUR", "values": [{"id": "USD"}, {"id": "KRW"}]},
                {"id": "QUOTE_CUR", "values": [{"id": "NOK"}]},
                {"id": "TENOR", "values": [{"id": "SP"}]}],
            "observation": [
                {"id": "TIME_PERIOD", "values": [{"id": "2026-11-12"}]}]}}}}
    b = core.parse_norges_json(_json.dumps(doc))
    assert b["rates"]["NOK"] == D("9.5")
    # NOK per KRW = 0.0070 -> KRW per USD = 9.5 / 0.0070 = 1357.14
    assert abs(b["rates"]["KRW"] - D("1357.142857")) < D("0.01")
    assert b["date"] == "2026-11-12"


def test_hkma_parser_fixture():
    text = ('{"result":{"records":['
            '{"end_of_day":"2026-11-10","usd":7.80,"jpy":0.0490},'
            '{"end_of_day":"2026-11-12","usd":7.85,"jpy":0.0495}]}}')
    b = core.parse_hkma_json(text)
    assert b["date"] == "2026-11-12"
    assert b["rates"]["HKD"] == D("7.85")
    assert abs(b["rates"]["JPY"] - (D("7.85") / D("0.0495"))) < D("0.01")
