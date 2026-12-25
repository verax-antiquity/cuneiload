import os, sys, zipfile, glob
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cuneiload import oracc, spelling, schema

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture(scope="module")
def tables(tmp_path_factory):
    cache = tmp_path_factory.mktemp("cache")
    projects = []
    for d in sorted(glob.glob(os.path.join(FIX, "*-*"))):
        name = os.path.basename(d); proj = name.replace("-", "/")
        zp = oracc.zip_path(proj, str(cache)); os.makedirs(os.path.dirname(zp), exist_ok=True)
        with zipfile.ZipFile(zp, "w") as z:
            for f in os.listdir(d):
                sub = "" if f in ("metadata.json", "catalogue.json") else "corpusjson/"
                z.write(os.path.join(d, f), f"{proj}/{sub}{f}")
        projects.append(proj)
    return oracc.load(projects, cache=str(cache), download_missing=False)


# ---- sign-type rules on hand-made gdl ----
def types(gdl):
    return [(v, t) for v, t, _, _ in oracc.parse_gdl(gdl)]

def test_logogram_and_syllable():
    g = [{"gg": "logo", "group": [{"s": "EN", "role": "logo"}]}, {"v": "ia"}]
    assert types(g) == [("EN", "logogram"), ("ia", "syllabic")]

def test_determinative_and_complement():
    g = [{"det": "semantic", "pos": "pre", "seq": [{"s": "LU₂", "role": "logo"}]},
         {"s": "GAL", "role": "logo"},
         {"det": "phonetic", "pos": "post", "seq": [{"v": "u₂"}]}]
    assert types(g) == [("LU₂", "determinative"), ("GAL", "logogram"), ("u₂", "phonetic complement")]

def test_number_broken_and_variant():
    g = [{"n": "n", "r": "2"}, {"x": "1", "v": "x"}, {"form": "TA@v", "role": "logo", "mods": []}]
    assert types(g) == [("2", "number"), ("x", "unknown"), ("TA@v", "logogram")]

def test_lowercase_form_is_syllabic():
    assert types([{"form": "ša", "mods": [{"b": "ša"}]}]) == [("ša", "syllabic")]

def test_damage_and_flags():
    (_, _, d1, f1), (_, _, d2, _) = oracc.parse_gdl([{"v": "a", "break": "missing", "queried": "1"}, {"v": "b", "break": "damaged"}])
    assert (d1, f1, d2) == ("missing", "?", "damaged")


# ---- whole-text loading ----
def test_schema_and_counts(tables):
    schema.validate(tables)
    assert set(tables["texts"].text_id) == {"P313523", "P313497", "Q003242"}
    assert tables["texts"].has_edition.all()
    assert tables["texts"].snapshot.notna().all()
    assert len(tables["words"]) > 0 and len(tables["signs"]) > 0

def test_line_refs(tables):
    w = tables["words"]
    assert w.line_ref.notna().mean() > 0.95

def test_two_lemma_word_counted_once(tables):
    w, s = tables["words"], tables["signs"]
    dup = w[w.word_ref.notna() & w.duplicated(["text_id", "word_ref"], keep=False)]
    assert len(dup) >= 2                                   # EN.NAM = bel pihati in P313523
    second = dup[dup.duplicated(["text_id", "word_ref"])]
    keyed = set(zip(s.text_id, s.word_index))
    assert not any((t, i) in keyed for t, i in zip(second.text_id, second.word_index))
    c = spelling.countable(w)
    assert not (c.word_ref.notna() & c.duplicated(["text_id", "word_ref"])).any()

def test_spelling_classes(tables):
    c = spelling.classify_words(spelling.countable(tables["words"]), tables["signs"])
    eni = c[c.form == "EN-ia"]
    assert len(eni) and (eni.spelling == "logo-syllabic").all() and eni.logo_tail.all()
    assert set(c.spelling.dropna()) <= {"logographic", "logo-syllabic", "syllabic"}
    assert not c.pos.isin(spelling.PROPER).any()


def test_drop_superseded():
    import json, pandas as pd
    from cuneiload import schema
    c = '{"editorial_comments": "[JN]: This text is edited twice in the SAA series: SAA 01 175 (P1) and SAA 19 174 (X9)."}'
    j = '{"editorial_comments": "[JN] Join: SAA 08 475 (P5) and SAA 08 510 (X5)."}'
    texts = pd.DataFrame([dict(text_id=i, has_edition=True, raw=r) for i, r in
                          [("P1", c), ("X9", c), ("P5", j), ("X5", j)]])
    words = pd.DataFrame({"text_id": ["P1", "X9", "P5", "X5"]})
    t = oracc.drop_superseded({"texts": texts, "words": words, "signs": words.copy()})
    sup = t["texts"].set_index("text_id").superseded_by
    assert sup["P1"] == "X9" and sup.drop("P1").isna().all()
    assert list(t["words"].text_id) == ["X9", "P5", "X5"]


def test_rules_v1_numbers_and_ditto():
    import pandas as pd
    from cuneiload import spelling
    w = pd.DataFrame({"text_id": ["T"] * 3, "word_index": [0, 1, 2], "word_ref": ["a", "b", "c"],
                      "language": ["akk-x-neoass"] * 3, "lemma": ["tašlīšu", "KI.MIN", "šarru"], "pos": ["N", "J", "N"]})
    s = pd.DataFrame({"text_id": ["T"] * 5, "word_index": [0, 0, 0, 1, 2], "sign_index": [0, 1, 2, 0, 0],
                      "sign_type": ["determinative", "number", "syllabic", "logogram", "logogram"]})
    v0 = spelling.classify_words(spelling.countable(w, "v0"), s, "v0").set_index("word_index").spelling
    v1 = spelling.classify_words(spelling.countable(w, "v1"), s, "v1").set_index("word_index").spelling
    assert v0[0] == "syllabic" and v1[0] == "logo-syllabic"
    assert 1 in v0.index and 1 not in v1.index


def test_features():
    import pandas as pd
    from cuneiload import spelling
    w = pd.DataFrame({"text_id": ["T"] * 3, "word_index": [0, 1, 2], "word_ref": ["a", "b", "c"],
                      "language": ["akk"] * 3, "lemma": ["ištēn", "bēlu", "kūdanu"], "pos": ["NU", "N", "N"]})
    s = pd.DataFrame({"text_id": ["T"] * 6, "word_index": [0, 0, 1, 1, 2, 2], "sign_index": [0, 1, 0, 1, 0, 1],
                      "sign_value": ["01", "en", "EN", "ia", "ku", "MEŠ"],
                      "sign_type": ["number", "syllabic", "logogram", "syllabic", "syllabic", "logogram"]})
    t = pd.DataFrame({"text_id": ["T"], "genre": ["Administrative Letter"]})
    f = spelling.features(spelling.classify_words(w, s), s, t).set_index("word_index")
    assert f.number_sign[0] and f.digit_numeral[0] and not f.digit_numeral[1]
    assert f.formula[1] and not f.formula[2]
    assert f.plural_only[2] and not f.plural_only[1]


def test_drop_shared():
    import pandas as pd
    from cuneiload.oracc import drop_shared
    tx = pd.DataFrame({"source": ["oracc"] * 3, "text_id": ["P1", "P2", "P1"], "project": ["a", "a", "b"]})
    w = pd.DataFrame({"source": ["oracc"] * 4, "text_id": ["P1", "P2", "P1", "P1"], "project": ["a", "a", "b", "b"],
                      "word_index": [0, 0, 0, 1]})
    t = drop_shared({"texts": tx, "words": w, "signs": w.assign(sign_index=0)})
    assert len(t["texts"]) == 2 and set(t["words"].project) == {"a"} and len(t["signs"]) == 2


def test_broad_genre():
    import pandas as pd
    from cuneiload.labels import broad_genre
    t = pd.DataFrame({"genre": ["Legal Transaction", None, "Uncertain"],
                      "raw": [None, '{"genres": "Letter"}', None]})
    assert broad_genre(t).genre_broad.tolist()[:2] == ["Legal", "Letter"]
    assert pd.isna(broad_genre(t).genre_broad.iloc[2])


def test_bilingual_flag():
    import pandas as pd
    from cuneiload.labels import bilingual
    w = pd.DataFrame({"text_id": ["A"] * 4 + ["B"] * 4, "lemma": ["x"] * 8,
                      "language": ["sux", "akk", "sux", "akk", "akk", "akk", "akk", "akk"]})
    b = bilingual(w).set_index("text_id").bilingual
    assert b["A"] and not b["B"]


def test_cached_projects(tmp_path):
    from cuneiload import oracc
    (tmp_path / "oracc").mkdir()
    for n in ("rinap-rinap1.zip", "riao.zip", "atae-kalhu.zip", "notes.txt"):
        (tmp_path / "oracc" / n).write_bytes(b"")
    assert oracc.cached_projects(str(tmp_path)) == ["atae/kalhu", "riao", "rinap/rinap1"]


def test_places():
    import pandas as pd
    from cuneiload.labels import places
    t = pd.DataFrame({"provenience": ["Kuyunjik (Nineveh)", "Nineveh (mod. Kuyunjik)", "Ugarit (mod. Ras Shamra)",
                                      "unclear"], "lat": [36.36, None, None, None], "lon": [43.15, None, None, None]})
    r = places(t)
    assert r.place.tolist()[:3] == ["Nineveh", "Nineveh", "Ugarit"] and pd.isna(r.place[3])
    assert r.place_lat[1] == 36.36 and r.coord_source.tolist()[:3] == ["oracc", "oracc", "added"]


def test_drop_shared_prefers_copy_with_words():
    import pandas as pd
    from cuneiload.oracc import drop_shared
    tx = pd.DataFrame({"source": "oracc", "text_id": ["P1", "P1", "P2", "P2", "P3", "P3"], "project": ["a", "b"] * 3})
    w = pd.DataFrame({"source": "oracc", "text_id": ["P1", "P2", "P2"], "project": ["b", "a", "b"], "word_index": 0})
    t = drop_shared({"texts": tx, "words": w, "signs": w.assign(sign_index=0)})
    kept = dict(zip(t["texts"].text_id, t["texts"].project))
    assert kept == {"P1": "b", "P2": "a", "P3": "a"}      # empty first copy loses; else first wins
    assert sorted(zip(t["words"].text_id, t["words"].project)) == [("P1", "b"), ("P2", "a")]
    assert len(t["signs"]) == 2 and list(t["texts"].columns) == list(tx.columns)


def test_bilingual_leaves_administrative_unflagged():
    import pandas as pd
    from cuneiload.labels import bilingual
    w = pd.DataFrame({"text_id": ["A", "A", "L", "L"], "lemma": "x", "language": ["sux", "akk"] * 2})
    tx = pd.DataFrame({"text_id": ["A", "L"], "genre_broad": ["Administrative", "Literary"]})
    assert bilingual(w).bilingual.tolist() == [True, True]
    assert bilingual(w, tx).set_index("text_id").bilingual.to_dict() == {"A": False, "L": True}
