import json
import pytest
import cuneiload as cl
from cuneiload import cdli


def words(line): return [(f, d) for f, d, _, _ in cdli.parse_line(line)[0]]
def signs(line): return [x[:4] for _, _, S, _ in cdli.parse_line(line)[0] for x in S]


def test_notation_and_damage():
    assert words("[a-na {disz}]_lugal# en#_-ia _dingir#-[mesz_]-ia#") == [("a-na", "missing"), ("{m}LUGAL", "missing"), ("EN-ia", "damaged"), ("DINGIR.MEŠ-ia", "missing")]
    assert signs("szal-ma-[at _iri{ki?}]") == [("šal", "syllabic", "none", ""), ("ma", "syllabic", "none", ""), ("at", "syllabic", "missing", ""), ("IRI", "logogram", "missing", ""), ("KI", "determinative", "missing", "?")]
    assert words("_{d}utu dumu {lu2}kur2_") == [("{d}UTU", "none"), ("DUMU", "none"), ("{LU₂}KUR₂", "none")]
    assert signs("s,i-t,e4 i-qi2!-isz!(TA)") == [("ṣi", "syllabic", "none", ""), ("ṭe₄", "syllabic", "none", ""), ("i", "syllabic", "none", ""), ("qi₂", "syllabic", "none", "!"), ("iš", "syllabic", "none", "!")]


def test_numbers_breaks_and_dividers():
    assert words("1(N01) , |NI~bxX| [...] 3(gesz')#") == [("1(N01)", "none"), ("|NI~bxX|", "none"), ("x", "missing"), ("3(geš')", "damaged")]
    assert signs("[x (x)]") == [("x", "unknown", "missing", ""), ("x", "unknown", "missing", "(")] and signs("<ma>") == [("ma", "syllabic", "none", "<")]
    assert words("($ blank space $) 1(N01) , (EN~a TI)a") == [("1(N01)", "none"), ("EN~a", "none"), ("TI", "none")]


def test_what_is_not_understood_is_reported():
    w, s, lang, odd = cdli.parse_text("P1", ["&P1 = test", "#atf: lang sux", "@reverse", "@column 2", "3'. lugal", "no number here"]); assert w[0][5] == "r 2 3'" and lang == "sux" and odd == [("P1", "no number here", "line")]


def test_loading(cache):
    t = cl.load("cdli:P270838", "cdli:P000001", cache=cache, download=False); assert sorted(t["texts"].text_id) == ["P000001", "P270838"]
    raw = json.loads(t["texts"].set_index("text_id").raw["P270838"]); assert "[a-na {disz}]_lugal# en#_-ia" in raw["atf"] and raw["catalogue"]["designation"] == "EA 268"
    assert set(cl.load("cdli:akk", cache=cache, download=False)["texts"].text_id) == {"P270838"}
    with pytest.raises(KeyError): cl.load("cdli:P999999", cache=cache, download=False)
