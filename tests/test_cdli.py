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
    assert words("1(N01) , |NI~bxX| [...] 3(gesz')#") == [("1(N01)", "none"), ("|NI~b×X|", "none"), ("x", "missing"), ("3(geš')", "damaged")]
    assert signs("[x (x)]") == [("x", "unknown", "missing", ""), ("x", "unknown", "missing", "(")] and signs("<ma>") == [("ma", "syllabic", "none", "<")]
    assert words("($ blank space $) 1(N01) , (EN~a TI)a") == [("1(N01)", "none"), ("EN~a", "none"), ("TI", "none")]


def test_what_is_not_understood_is_reported():
    w, s, lang, odd = cdli.parse_text("P1", ["&P1 = test", "#atf: lang sux", "@reverse", "@column 2", "3'. lugal", "no number here"]); assert w[0][5] == "r 2 3'" and lang == "sux" and odd == [("P1", "no number here", "line")]


def test_loading(cache):
    t = cl.load("cdli:P270838", "cdli:P000001", cache=cache, download=False); assert sorted(t["texts"].text_id) == ["P000001", "P270838"]
    raw = json.loads(t["texts"].set_index("text_id").raw["P270838"]); assert "[a-na {disz}]_lugal# en#_-ia" in raw["atf"] and raw["catalogue"]["designation"] == "EA 268"
    assert set(cl.load("cdli:akk", cache=cache, download=False)["texts"].text_id) == {"P270838"}
    with pytest.raises(KeyError): cl.load("cdli:P999999", cache=cache, download=False)


@pytest.mark.parametrize("line, forms", [                    # faults found by a separate check of 50 tablets, 2026-12-29
    ("|KA2xLAM| |U4x3(N01)| M297", ["|KA₂×LAM|", "|U₄×3(N01)|", "M297"]), ("MIN<(za-mar)>", ["MIN", "za-mar"]), ("_{disz}lugal {1(disz)}a {DISZ}ba_", ["{m}LUGAL", "{m}A", "{m}BA"]),
    ("ar3–ti3", ["ar₃-ti₃"]), ("lugal{{%a la-sa-mu-um#}} ba", ["lugal", "la-sa-mu-um", "ba"]), ("marx#(BAR)-has, kux[(DU)]", ["marₓ-haṣ", "kuₓ"]), ("5#(ban2) 2(barig#)", ["5(ban₂)", "2(barig)"]), ("[......] x(?)", ["x", "x"])])
def test_faults_found_by_checking(line, forms): assert [f for f, *_ in cdli.parse_line(line)[0]] == forms


def test_damage_faults_found_by_checking():
    assert words("|[KI].KAL| ba") == [("|KI.KAL|", "missing"), ("ba", "none")] and words("[|A.B]| a-na") == [("|A.B|", "missing"), ("a-na", "none")]
    assert words("5#(ban2) 2(barig#)") == [("5(ban₂)", "damaged"), ("2(barig)", "damaged")] and signs("<...>") == [("x", "unknown", "none", "...<")]
    assert cdli.parse_line("a-ku-u-n-v", "peo")[0][0][0] == "a-ku-u-n-v" and cdli.parse_line("lugal_ ba")[1] == ["_"]
    w = cdli.parse_line("lugal{{%a la-ba#}} ba")[0]; assert [x[3] for x in w] == [None, "akk", None]
    e = cdli.parse_text("P1", ["&P1", "@tablet", "@obverse", "1. a", "@envelope", "@obverse", "1. a"])[0]; assert [x[5] for x in e] == ["o 1", "envelope o 1"]
