import os, shutil
import pandas as pd, pytest
import cuneiload as cl
from cuneiload import cdli, oracc, schema, store

ALL = ("oracc:rinap/rinap4", "oracc:saao/saa01", "cdli:all")
same = lambda a, b: list(a) == list(b) and len(a) == len(b) and all(((a[c].astype(object).reset_index(drop=True) == b[c].astype(object).reset_index(drop=True)) | (a[c].isna().reset_index(drop=True) & b[c].isna().reset_index(drop=True))).all() for c in a)


@pytest.fixture
def own(cache, tmp_path): shutil.copytree(cache, tmp_path / "c", ignore=shutil.ignore_patterns("store")); return str(tmp_path / "c")


def test_saved_copy_equals_the_source(cache):
    t = cl.load("oracc:saao/saa01", cache=cache, download=False, options={"oracc": {"keep_superseded": True, "keep_shared": True}}); raw = oracc.read("saao/saa01", cache); assert all(same(t[k], raw[k]) for k in schema.COLUMNS)
    c = cl.load("cdli:all", cache=cache, download=False); raw = next(cdli.parts(cache))[0]; assert all(same(c[k], raw[k]) for k in schema.COLUMNS)


def test_compact_and_plain_hold_the_same(cache):
    a, b = (cl.load(*ALL, cache=cache, download=False, compact=x) for x in (True, False)); assert all(same(a[k], b[k]) for k in a); schema.validate(a); schema.validate(b)
    assert isinstance(a["signs"].damage.dtype, pd.CategoricalDtype) and not isinstance(b["signs"].damage.dtype, pd.CategoricalDtype); assert list(a["words"].text_id.cat.categories) == sorted(a["words"].text_id.unique())
    assert cl.text.plain_text(a, "P270838") == cl.text.plain_text(b, "P270838"); x, y = cl.legacy.tables(a), cl.legacy.tables(b); assert all(same(x[k], y[k]) for k in x)


@pytest.mark.parametrize("n", [1, 2, 100])
def test_batches_add_up_to_the_whole(cache, n, monkeypatch):
    whole = cl.load(*ALL, cache=cache, download=False, compact=n == 2); B = list(cl.batches(*ALL, cache=cache, download=False, texts=n, compact=n == 2)); assert all(len(b["texts"]) <= n for b in B); [schema.validate(b) for b in B]
    for k in ("texts", "words", "lemmas", "signs"): by = schema.KEY + [c for c in ("word_index", "lemma_index", "sign_index") if c in whole[k]]; assert same(pd.concat([schema.plain(b[k]) for b in B]).sort_values(by), schema.plain(whole[k]).sort_values(by))      # texts come in catalogue order


def test_small_pieces_give_the_same(own, cache, monkeypatch):
    monkeypatch.setattr(cdli, "PART", 1); a = cl.load("cdli:all", cache=own, download=False); assert len([x for x in os.listdir(next(os.scandir(own + "/store/cdli")).path) if x.isdigit()]) == 3
    b = cl.load("cdli:all", cache=cache, download=False); assert all(same(a[k], b[k]) for k in a)


def test_where_and_raw(cache):
    t = cl.load(*ALL, cache=cache, download=False, where={"period": ["Ur III", "Uruk"]}, raw=False); assert set(t["texts"].text_id) == {"P100003", "P000001"} == set(t["words"].text_id); assert t["texts"].raw.isna().all(); schema.validate(t)
    with pytest.raises(ValueError, match="no such columns"): cl.load(*ALL, cache=cache, download=False, where={"era": "x"})
    none = cl.load("cdli:all", cache=cache, download=False, where={"period": "nothing"}); assert all(len(none[k]) == 0 for k in ("texts", "words", "signs"))


def test_made_once_and_again_when_the_file_changes(own, monkeypatch):
    made = []; real = cdli.parts; monkeypatch.setattr(cdli, "parts", lambda c: made.append(1) or real(c)); go = lambda: cl.load("cdli:P100003", cache=own, download=False)
    go(); go(); assert len(made) == 1
    p = os.path.join(own, "cdli", cdli.ATF); s = open(p, encoding="utf-8").read(); open(p, "w", encoding="utf-8").write(s.replace("da-da-ga", "da-da-da-ga")); assert "da-da-da-ga" in set(go()["words"].form) and len(made) == 2; monkeypatch.setattr(store, "DAY", -1); open(p, "a").write("\n"); go(); assert len(os.listdir(own + "/store/cdli")) == 1       # older ones go after a day unused


def test_a_broken_conversion_leaves_nothing(own, monkeypatch):
    real = cdli.parts
    def bad(c): yield from real(c); raise RuntimeError("stopped")
    monkeypatch.setattr(cdli, "parts", bad)
    with pytest.raises(RuntimeError): cl.load("cdli:all", cache=own, download=False)
    assert os.listdir(own + "/store/cdli") == []
