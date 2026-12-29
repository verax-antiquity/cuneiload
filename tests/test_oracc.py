import pandas as pd
import cuneiload as cl
from cuneiload import oracc, schema

types = lambda gdl: [(v, t) for v, t, _, _ in oracc.parse_gdl(gdl)]


def test_sign_types():
    assert types([{"gg": "logo", "group": [{"s": "EN", "role": "logo"}]}, {"v": "ia"}]) == [("EN", "logogram"), ("ia", "syllabic")]
    assert types([{"det": "semantic", "pos": "pre", "seq": [{"s": "LU₂", "role": "logo"}]}, {"s": "GAL", "role": "logo"}, {"det": "phonetic", "pos": "post", "seq": [{"v": "u₂"}]}]) == [("LU₂", "determinative"), ("GAL", "logogram"), ("u₂", "phonetic complement")]
    assert types([{"n": "n", "r": "2"}, {"x": "1", "v": "x"}, {"form": "TA@v", "role": "logo", "mods": []}]) == [("2", "number"), ("x", "unknown"), ("TA@v", "logogram")]
    assert types([{"form": "ša", "mods": [{"b": "ša"}]}]) == [("ša", "syllabic")]


def test_damage_and_flags():
    (_, _, d1, f1), (_, _, d2, _) = oracc.parse_gdl([{"v": "a", "break": "missing", "queried": "1"}, {"v": "b", "break": "damaged"}]); assert (d1, f1, d2) == ("missing", "?", "damaged")


def test_whole_texts(tables):
    assert set(tables["texts"].text_id) == {"P313523", "P313497", "Q003242"} and tables["texts"].has_edition.all(); assert tables["words"].line_ref.notna().mean() > .95; assert tables["sources"].licence.notna().all()


def test_glossary(cache):
    g = oracc.glossary("saao/saa01", cache, download_missing=False); assert list(g.form) == ["LUGAL", "šar-ru"] and g.form_count.sum() == 3


def small(project, tid, words, raw=None):
    k = ["oracc", project, tid]; t = pd.DataFrame([dict(zip(schema.KEY, k), has_edition=bool(words), raw=raw)]).reindex(columns=schema.TEXTS)
    w = pd.DataFrame([k + [i, None, "1", i, x, "akk", "none"] for i, x in enumerate(words)], columns=schema.WORDS); l = pd.DataFrame([k + [i, 0, x, None, None, None, None, "akk"] for i, x in enumerate(words)], columns=schema.LEMMAS)
    return {"texts": t, "words": w, "lemmas": l, "signs": schema.empty("signs"), "sources": pd.DataFrame([dict(source="oracc", project=project)]).reindex(columns=schema.SOURCES)}


def test_shared_tablet_keeps_the_copy_with_words():
    t = oracc.tidy(schema.concat([small("a", "P1", []), small("b", "P1", ["x"]), small("c", "P1", ["y", "z"])])); assert list(t["texts"].project) == ["b"] and list(t["words"].form) == ["x"] and list(t["lemmas"].lemma) == ["x"]
    assert len(oracc.tidy(schema.concat([small("b", "P1", ["x"]), small("c", "P1", ["y"])]), keep_shared=True)["texts"]) == 2


def test_letter_edited_twice_keeps_the_later():
    note = "edited twice in the SAA series: SAA 5 10 (P1) and SAA 19 20 (P2)"; two = lambda: schema.concat([small("saao/saa05", "P1", ["x"], note), small("saao/saa19", "P2", ["y"])])
    t = oracc.tidy(two()); assert list(t["words"].text_id) == ["P2"] == list(t["lemmas"].text_id); assert t["texts"].set_index("text_id").superseded_by["P1"] == "P2"; assert len(oracc.tidy(two(), keep_superseded=True)["words"]) == 2
