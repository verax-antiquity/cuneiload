"""Faults found by a separate review of 2.2 (2026-12-29), and the planted faults that the tests then missed."""
import json, multiprocessing, os, shutil, types, zipfile
import pandas as pd, pytest
import cuneiload as cl
from cuneiload import cdli, cli, oracc, schema, store

CAT = "id_text,designation,language,period,genre\n1,one,Akkadian,Old Babylonian (ca. 1900-1600 BC),Letter\n2,two,,Ur III,legal\n3,only listed,Akkadian,Old Babylonian (ca. 1900-1600 BC),Letter\n4,four,Sumerian,Ur III,Legal\n"
ATF = "&P000001 = one\n#atf: lang akk\n@obverse\n1. a-na\n@reverse\n1. _lugal_\n\n&P000002 = two\n#atf: lang akk\n1. ba\n\n&P000004 = four\n#atf: lang sux\n1. lugal\n\n"


@pytest.fixture
def small(tmp_path):
    d = tmp_path / "cdli"; d.mkdir(); (d / cdli.CAT).write_text(CAT); (d / cdli.ATF).write_text(ATF); return str(tmp_path)


def go(cache, *names, **kw): return cl.load(*names, cache=cache, download=False, **kw)
def ids(t): return sorted(t["texts"].text_id)


def test_items_and_catalogue(small):
    t = go(small, "cdli:all"); assert ids(t) == ["P000001", "P000002", "P000003", "P000004"]; e = t["texts"].set_index("text_id").has_edition; assert not e["P000003"] and e["P000001"]
    assert ids(go(small, "cdli:akk", "cdli:P000004", "cdli:P000001", "cdli:akk")) == ["P000001", "P000002", "P000004"]; assert list(t["texts"].set_index("text_id").language[["P000001", "P000002"]]) == ["Akkadian", "Akkadian"]


def test_where(small):
    w = lambda **k: ids(go(small, "cdli:all", where=k))
    assert w(has_edition=True) == ["P000001", "P000002", "P000004"] and w(has_edition=False) == ["P000003"] and w(genre="LEGAL") == ["P000002", "P000004"] and w(period="Babylonian") == [] and w(ruler=None) == ids(go(small, "cdli:all")) and w(period="Ur III", genre=["Letter", "legal"]) == ["P000002", "P000004"]
    for bad in ({"has_edition": "yes"}, {"period": 3}):
        with pytest.raises(ValueError, match="where"): go(small, "cdli:all", where=bad)
    with pytest.raises(ValueError): next(cl.batches("cdli:all", texts=0, cache=small, download=False))


def project(cache, name, texts):
    """An Oracc zip with one-word texts: {id: (word, catalogue entry)}"""
    p = oracc.zip_path(name, cache); os.makedirs(os.path.dirname(p), exist_ok=True)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(f"{name}/metadata.json", "{}"); z.writestr(f"{name}/catalogue.json", json.dumps({"members": {t: c for t, (w, c) in texts.items()}}))
        for t, (w, c) in texts.items():
            if w: z.writestr(f"{name}/corpusjson/{t}.json", json.dumps({"textid": t, "cdl": [{"node": "l", "ref": f"{t}.1", "f": {"form": w, "lang": "akk", "cf": w, "gdl": [{"v": w}]}}]}))


def test_project_names(tmp_path):
    c = str(tmp_path); project(c, "aemw/alalakh/idrimi", {"P1": ("a", {})}); assert cl.cached(c) == ["oracc:aemw/alalakh/idrimi"]; assert len(go(c, "oracc:aemw/alalakh/idrimi")["words"]) == 1
    with pytest.raises(ValueError, match="no project"): oracc.read("aemw/alalakh-idrimi", c)
    with pytest.raises(FileNotFoundError): go(c, "oracc:aemw-alalakh-idrimi")


def test_oracc_rules_through_load(tmp_path):
    c = str(tmp_path); note = {"notes": "edited twice in the SAA series: SAA 5 10 (P1) and SAA 19 20 (P2)"}; project(c, "saao/saa05", {"P1": ("x", note), "P9": ("a", {"period": "Old"})}); project(c, "saao/saa19", {"P2": ("y", {}), "P9": ("b", {"period": "New"})}); N = ("oracc:saao/saa05", "oracc:saao/saa19")
    t = go(c, *N); assert sorted(t["words"].form) == ["a", "y"] and sorted(t["signs"].sign_value) == ["a", "y"] and sorted(t["lemmas"].lemma) == ["a", "y"] and t["texts"].set_index("text_id").superseded_by["P1"] == "P2"
    assert sorted(go(c, *N[::-1])["words"].form) == ["b", "y"]; assert sorted(go(c, *N, options={"oracc": {"keep_shared": True, "keep_superseded": True}})["words"].form) == ["a", "b", "x", "y"]
    k = {"oracc": {"keep_shared": True}}; assert list(go(c, *N, options=k, where={"period": "New"})["words"].form) == ["b"]; assert sorted(f for b in cl.batches(*N, cache=c, download=False, options=k, texts=1) for f in b["words"].form) == ["a", "b", "y"]


def test_two_projects_in_one_item(with_toy):
    m = cl.SOURCES["toy"]; one = m.read; m.read = lambda item, cache: schema.concat([one("a", cache), one("b", cache)]); t = cl.load("toy:one"); assert len(t["words"]) == 4
    B = list(cl.batches("toy:one", texts=1)); assert [len(b["words"]) for b in B] == [2, 2] and [b["words"].project.iloc[0] for b in B] == ["a", "b"]; assert set(cl.load("toy:one", where={"project": "a"})["words"].project) == {"a"}


def copies(cache): return sorted(os.listdir(os.path.join(cache, "store", "cdli")))


def test_a_damaged_copy_is_made_again(small):
    whole = len(go(small, "cdli:all")["words"]); f = os.path.join(small, "store", "cdli", copies(small)[0]); os.remove(os.path.join(f, "0000", "signs.parquet")); open(os.path.join(f, ".DS_Store"), "w").close(); assert len(go(small, "cdli:all")["signs"]) == 5 and len(go(small, "cdli:all")["words"]) == whole and len(copies(small)) == 1


def test_code_changes_and_other_folders(small, monkeypatch):
    go(small, "cdli:all"); first = copies(small); os.mkdir(os.path.join(small, "store", "cdli", "all.mybackup")); monkeypatch.setattr(store, "_code", lambda m: "new"); go(small, "cdli:all"); assert len(copies(small)) == 3       # the older copy may still be in use
    monkeypatch.setattr(store, "_code", lambda m: "newer"); monkeypatch.setattr(store, "DAY", -1); go(small, "cdli:all"); now = copies(small); assert "all.mybackup" in now and len(now) == 2 and first[0] not in now


def test_a_sources_own_code_counts(tmp_path):
    f = tmp_path / "m.py"; f.write_text("x"); m = types.SimpleNamespace(__file__=str(f)); a = store._code(m); f.write_text("y"); assert store._code(m) != a


def test_other_items_keep_their_copies(cache):
    go(cache, "oracc:rinap/rinap4"); go(cache, "oracc:saao/saa01"); assert len(os.listdir(os.path.join(cache, "store", "oracc"))) == 2


def _load(a): c, wait = a; wait.wait(); return len(cl.load("cdli:all", cache=c, download=False)["words"])


def test_several_programs_at_once(small):
    x = multiprocessing.get_context("fork")
    with x.Manager() as m, x.Pool(4) as p: b = m.Barrier(4); assert p.map(_load, [(small, b)] * 4, chunksize=1) == [4] * 4
    assert len(copies(small)) == 1


def test_nowhere_to_write(small, monkeypatch):
    def no(*a, **k): raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(store.tempfile, "mkdtemp", no)
    with pytest.warns(UserWarning, match="cannot save"): assert ids(go(small, "cdli:akk")) == ["P000001", "P000002"]


def test_bad_tables_are_not_saved(small, monkeypatch):
    real = cdli.parts
    def bad(c):
        for t, g in real(c): t["words"]["damage"] = "odd"; yield t, g
    monkeypatch.setattr(cdli, "parts", bad)
    with pytest.raises(ValueError, match="unknown damage"): go(small, "cdli:all")
    assert copies(small) == []; monkeypatch.setattr(cdli, "parts", lambda c: iter(()))
    with pytest.raises(ValueError, match="no texts"): go(small, "cdli:all")


def test_same_label_twice(tmp_path, small):
    p = os.path.join(small, "cdli", cdli.ATF); open(p, "a").write("&P000005 = x\n#atf: lang sux\n1. a\n1. ba\n"); t = go(small, "cdli:P000005"); assert cl.text.plain_text(t, "P000005") == "a\nba"
    s = open(cl.text.to_conllu(t, tmp_path / "x")).read(); assert "P000005.1\n" in s and "P000005.1#2\n" in s and "Damage=none" in s


def test_batches_join_again(small): schema.validate(schema.concat(cl.batches("cdli:all", texts=1, cache=small, download=False)))


def test_command_line(small, tmp_path, capsys):
    out = str(tmp_path / "new" / "x.conllu"); assert cli.main(["conllu", "cdli:all", "--period", "ur iii", "--cache", small, "--no-download", "--out", out]) == 0; s = open(out).read(); assert "P000004" in s and "P000001" not in s
    assert cli.main(["load", "cdli:P999999", "--cache", small, "--no-download"]) == 2
    assert "not in CDLI" in capsys.readouterr().err


def test_wrong_type_names_the_column():
    with pytest.raises(ValueError, match="words.line_ref"): store.to_arrow(schema.empty("words").reindex(range(1)).assign(line_ref=[3]), "words")


def test_same_size_edit_is_noticed(small):
    go(small, "cdli:all"); p = os.path.join(small, "cdli", cdli.ATF); open(p, "w").write(ATF.replace("1. ba", "1. bu")); os.utime(p, ns=(1, 1)); assert "bu" in set(go(small, "cdli:all")["words"].form)


def test_names_that_look_alike_keep_apart(tmp_path, with_toy):
    f = tmp_path / "raw"; f.write_text("x"); m = cl.SOURCES["toy"]; make = lambda: [(m.read("one", None), None)]
    for n in ("a/b", "a-b", "a/b"): store.pieces(str(tmp_path), "toy", n, [str(f)], make, m)
    assert len(os.listdir(tmp_path / "store" / "toy")) == 2


def test_repeats(small, with_toy):
    assert len(cl.load("toy:one", "toy:one")["words"]) == 2; m = cl.SOURCES["toy"]; one = m.read; m.read = lambda item, cache: one("one", cache); m.cached = lambda cache: ["one", "two"]
    with pytest.raises(ValueError, match="twice in one project"): cl.load("toy:one", "toy:two")
    with pytest.raises(ValueError): list(cl.batches("cdli:all", texts=-1, cache=small, download=False))


def test_longest_copy_wherever_it_stands(small):
    p = os.path.join(small, "cdli", cdli.ATF); open(p, "w").write("&P000001 = x\n1. a\n2. a\n\n&P000001 = x\n1. ba bu bi\n\n&P000001 = x\n1. e\n"); assert list(go(small, "cdli:P000001")["words"].form) == ["ba", "bu", "bi"]


def test_another_programs_folder_may_vanish(small, monkeypatch):
    d = os.path.join(small, "store", "cdli"); os.makedirs(d); real = store.pathlib.Path.iterdir
    monkeypatch.setattr(store.pathlib.Path, "iterdir", lambda self: iter([*real(self), self / "all.gone.part"])); assert len(go(small, "cdli:all")["words"]) == 4
    old = os.path.join(d, "all.dead.part"); os.mkdir(old); os.utime(old, (1, 1)); monkeypatch.setattr(store, "_code", lambda m: "new"); go(small, "cdli:all"); assert not os.path.exists(old)


def test_lines_survive_filtering(small, tmp_path):
    p = os.path.join(small, "cdli", cdli.ATF); open(p, "w").write("&P000001 = x\n1. a ba\n1. bu bi\n2. e\n\n&P000002 = y\n1. u i\n"); t = go(small, "cdli:P000001", "cdli:P000002"); w = t["words"]
    t["words"] = w[~w.form.isin(["a", "bu", "u"])]; assert cl.text.plain_text(t, "P000001") == "ba\nbi\ne"
    s = open(cl.text.to_conllu(t, tmp_path / "x")).read(); assert s.count("# sent_id") == 4 and "P000002.1\n" in s
    t["words"] = w[::-1]; assert cl.text.plain_text(t, "P000001") == "a ba\nbu bi\ne"


def test_same_text_in_two_projects_stays_apart(with_toy, tmp_path):
    t = cl.load("toy:a", "toy:b"); s = open(cl.text.to_conllu(t, tmp_path / "x")).read(); assert "#2" not in s and s.count("# sent_id") == len(t["words"].groupby(["project", "text_id", "line_ref"]))


def test_numbering_is_checked(small):
    t = go(small, "cdli:P000001"); w = t["words"]; schema.validate(t, whole=True); schema.validate({**t, "words": w[1:], "lemmas": t["lemmas"][:0], "signs": t["signs"][:0]})
    for bad in (w.assign(position=w.position + 1), w[1:], w.assign(word_index=w.word_index * 2)):
        with pytest.raises(ValueError, match="position"): schema.validate({**t, "words": bad, "lemmas": t["lemmas"][:0], "signs": t["signs"][:0]}, whole=True)


@pytest.mark.parametrize("how", ["cut", "empty", "tags", "json", "none", "zero"])
def test_any_damage_is_mended(small, how):
    whole = len(go(small, "cdli:all")["words"]); f = os.path.join(small, "store", "cdli", copies(small)[0]); q = os.path.join(f, "0000", "words.parquet"); c = os.path.join(f, "complete.json")
    if how == "cut": b = open(q, "rb").read(); open(q, "wb").write(b[:len(b) // 2])
    elif how == "empty": open(q, "w").close()
    elif how == "tags": os.remove(os.path.join(f, "0000", "tags.parquet"))
    elif how == "json": open(c, "w").write("[1]")
    elif how == "none": os.remove(c)
    else: open(c, "w").write('{"files": {}}')
    assert len(go(small, "cdli:all")["words"]) == whole and len(copies(small)) == 1


def test_a_quicker_program_wins(small, monkeypatch):
    go(small, "cdli:all"); real = store._whole; seen = []
    def late(f): seen.append(f); return None if len(seen) < 3 else real(f)      # looks missing until our own copy is ready
    monkeypatch.setattr(store, "_whole", late); monkeypatch.setattr(store, "_set_aside", lambda f: None); assert len(go(small, "cdli:all")["words"]) == 4 and len(copies(small)) == 1


def test_unknown_languages_stay(small): 
    p = os.path.join(small, "cdli", cdli.ATF); open(p, "a").write("&P000009 = z\n#atf: lang zzz\n1. a\n"); t = go(small, "cdli:P000009")["texts"]; assert t.language[0] == "zzz"


def test_command_line_errors(tmp_path, small, capsys, monkeypatch):
    assert cli.main(["list", "nosuch"]) == 2 and "no source" in capsys.readouterr().err
    monkeypatch.setattr(cl.core, "fetch", lambda *a, **k: pytest.fail("downloaded")); assert cli.main(["load", "oracc:rimanum", "--cache", str(tmp_path / "none"), "--no-download"]) == 2
    monkeypatch.chdir(tmp_path); assert cli.main(["conllu", "cdli:all", "--cache", small, "--no-download", "--out", "here.conllu"]) == 0 and os.path.exists("here.conllu")


def test_line_labels_and_gaps_in_numbering(small, monkeypatch):
    p = os.path.join(small, "cdli", cdli.ATF); open(p, "w").write("&P000001 = x\n1. a ba\n2. bu bi\n3. e\n"); t = go(small, "cdli:P000001"); assert [l[0] for l in cl.text.lines(t, "P000001")] == ["1", "2", "3"]
    t["words"].loc[4, "position"] = 3
    with pytest.raises(ValueError, match="skips"): schema.validate(t, whole=True)
    real = cdli.parts
    def bad(c):
        for u, g in real(c): u["words"] = u["words"][1:]; u["signs"] = u["signs"][u["signs"].word_index > 0]; yield u, g
    monkeypatch.setattr(cdli, "parts", bad); monkeypatch.setattr(store, "_code", lambda m: "new")
    with pytest.raises(ValueError, match="skips"): go(small, "cdli:P000001")


def test_a_good_copy_is_not_set_aside(small):
    go(small, "cdli:all"); f = store.pathlib.Path(small, "store", "cdli", copies(small)[0]); store._set_aside(f); assert store._whole(f); (f / "complete.json").write_text("x"); store._set_aside(f); assert copies(small) == []


def test_compact_batches_join(small):
    t = schema.concat([go(small, "cdli:all", compact=True)]); assert not any(isinstance(d, pd.CategoricalDtype) for x in t.values() for d in x.dtypes); schema.validate(schema.concat(cl.batches("cdli:all", texts=1, cache=small, download=False, compact=True)))


def test_uncatalogued_texts_come_in_order(tmp_path):
    c = str(tmp_path); T = {f"P{i}": ("a", {}) for i in range(100, 160)}; project(c, "x", T); z = oracc.zip_path("x", c)
    with zipfile.ZipFile(z) as a: files = {n: a.read(n) for n in a.namelist() if "catalogue" not in n}
    with zipfile.ZipFile(z, "w") as b: b.writestr("x/catalogue.json", '{"members": {}}'); [b.writestr(n, v) for n, v in files.items()]
    assert list(go(c, "oracc:x")["texts"].text_id) == sorted(T)


# the third review, of 2.2.2
def test_long_lines_stay_whole(small, tmp_path):
    p = os.path.join(small, "cdli", cdli.ATF); open(p, "w").write("&P000001 = x\n1. a ba bu bi\n2. e u i\n"); t = go(small, "cdli:P000001"); assert cl.text.plain_text(t, "P000001") == "a ba bu bi\ne u i"
    assert open(cl.text.to_conllu(t, tmp_path / "x")).read().count("# sent_id") == 2


@pytest.mark.parametrize("change", [lambda w: w.assign(position=None), lambda w: w.assign(position=float("nan")), lambda w: w.assign(position=pd.array([None] * len(w), dtype="Int64")), lambda w: w.assign(position=w.position + 1), lambda w: w.assign(position=w.position - 1), lambda w: w.assign(position=w.word_index + 1)])
def test_a_source_must_number_its_words(with_toy, change):
    m = cl.SOURCES["toy"]; one = m.read
    def bad(item, cache): t = one(item, cache); t["words"] = change(t["words"]); return t
    m.read = bad
    with pytest.raises(ValueError, match="position"): cl.load("toy:a")


def test_unreadable_copy_says_so_and_is_made_again(small, capsys):
    whole = len(go(small, "cdli:all")["words"]); q = os.path.join(small, "store", "cdli", copies(small)[0], "0000", "words.parquet"); n = os.path.getsize(q); open(q, "wb").write(bytes(n))
    with pytest.raises(OSError, match="load again"): go(small, "cdli:all")
    assert len(go(small, "cdli:all")["words"]) == whole


def test_copies_in_use_are_kept(small, monkeypatch):
    go(small, "cdli:all"); d = os.path.join(small, "store", "cdli"); a = copies(small)[0]; mark = os.path.join(d, a, "complete.json")
    old = lambda t: [os.utime(x, (t, t)) for x in (mark, os.path.join(d, a))]; now = store.time.time()
    old(1); go(small, "cdli:all"); assert os.stat(mark).st_mtime > now - 60                       # opening it marks it
    os.utime(os.path.join(d, a), (1, 1)); monkeypatch.setattr(store, "_code", lambda m: "2"); go(small, "cdli:all"); assert a in copies(small)
    old(now - 80000); monkeypatch.setattr(store, "_code", lambda m: "3"); go(small, "cdli:all"); assert a in copies(small)      # under a day
    old(now - 90000); monkeypatch.setattr(store, "_code", lambda m: "4"); go(small, "cdli:all"); assert a not in copies(small)


def test_a_longer_file_is_damage_too(small):
    go(small, "cdli:all"); q = os.path.join(small, "store", "cdli", copies(small)[0], "0000", "words.parquet"); open(q, "ab").write(b"x"); f = store.pathlib.Path(q).parents[1]; assert store._whole(f) is None


def test_a_copy_that_cannot_be_marked_still_works(small, monkeypatch):
    go(small, "cdli:all"); monkeypatch.setattr(store.os, "utime", lambda *a: (_ for _ in ()).throw(PermissionError(13, "no"))); assert len(go(small, "cdli:all")["words"]) == 4


def test_glossary_makes_its_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(oracc, "glossary", lambda *a, **k: pd.DataFrame({"a": [1]}), raising=False); out = tmp_path / "new" / "x.csv"
    assert cli.main(["glossary", "rinap/rinap4", "--out", str(out)]) == 0 and out.exists()


def test_words_may_not_be_missing_when_read(with_toy):
    m = cl.SOURCES["toy"]; one = m.read
    def bad(item, cache):
        t = one(item, cache)
        for k in ("words", "lemmas", "signs"): t[k] = t[k].assign(word_index=t[k].word_index + 1)
        return t
    m.read = bad
    with pytest.raises(ValueError, match="skips"): cl.load("toy:a")
