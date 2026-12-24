import os, sys, glob, zipfile, json
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cuneiload import oracc, text, schema, cli

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    cache = str(tmp_path_factory.mktemp("cache")); projects = []
    for d in sorted(glob.glob(os.path.join(FIX, "*-*"))):
        proj = os.path.basename(d).replace("-", "/")
        zp = oracc.zip_path(proj, cache); os.makedirs(os.path.dirname(zp), exist_ok=True)
        with zipfile.ZipFile(zp, "w") as z:
            for f in os.listdir(d):
                sub = "" if f in ("metadata.json", "catalogue.json") else "corpusjson/"
                z.write(os.path.join(d, f), f"{proj}/{sub}{f}")
            z.writestr(f"{proj}/gloss-akk.json", json.dumps({"lang": "akk", "entries": [
                {"cf": "šarru", "gw": "king", "pos": "N", "icount": "3",
                 "forms": [{"n": "LUGAL", "icount": "2"}, {"n": "šar-ru", "icount": "1"}]}]}))
        projects.append(proj)
    return cache, projects, oracc.load(projects, cache=cache, download_missing=False)


def test_utf8_column(setup):
    s = setup[2]["signs"]
    assert list(s.columns) == schema.SIGNS and "utf8" in s

def test_glossary(setup):
    cache, projects, _ = setup
    g = oracc.glossary(projects[0], cache, download_missing=False)
    assert list(g.form) == ["LUGAL", "šar-ru"] and set(g.cf) == {"šarru"} and g.form_count.sum() == 3

def test_plain_text_and_lines(setup):
    t = setup[2]; tid = t["words"].text_id.iloc[0]
    ls = text.lines(t, tid)
    assert ls and all(isinstance(s, str) and s for _, s in ls)
    assert text.plain_text(t, tid).count("\n") == len(ls) - 1
    assert text.plain_text(t, tid, "lemma")

def test_conllu(setup, tmp_path):
    t = setup[2]; p = text.to_conllu(t, str(tmp_path / "x.conllu"))
    rows = [l.split("\t") for l in open(p, encoding="utf-8") if l.strip() and not l.startswith("#")]
    assert rows and all(len(r) == 10 for r in rows)
    w = t["words"]; one = w[~(w.word_ref.notna() & w.duplicated(["text_id", "word_ref"]))]
    assert len(rows) == len(one)

def test_versions(setup):
    v = oracc.versions(setup[2]); assert set(v) <= set(setup[1])

def test_cli_load(setup, tmp_path):
    cache, projects, _ = setup
    assert cli.main(["load", *projects, "--cache", cache, "--no-download", "--out", str(tmp_path / "t")]) == 0
    assert os.path.exists(tmp_path / "t" / "words.parquet")
