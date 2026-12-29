import glob, json, os, shutil, sys, types, zipfile
import pandas as pd, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import cuneiload as cl
from cuneiload import oracc, schema

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture(scope="session")
def cache(tmp_path_factory):
    c = str(tmp_path_factory.mktemp("cache"))
    for d in sorted(glob.glob(os.path.join(FIX, "*-*"))):
        proj = os.path.basename(d).replace("-", "/"); zp = oracc.zip_path(proj, c); os.makedirs(os.path.dirname(zp), exist_ok=True)
        with zipfile.ZipFile(zp, "w") as z:
            for f in os.listdir(d): z.write(os.path.join(d, f), f"{proj}/{'' if f in ('metadata.json', 'catalogue.json') else 'corpusjson/'}{f}")
            z.writestr(f"{proj}/gloss-akk.json", json.dumps({"lang": "akk", "entries": [{"cf": "šarru", "gw": "king", "pos": "N", "icount": "3", "forms": [{"n": "LUGAL", "icount": "2"}, {"n": "šar-ru", "icount": "1"}]}]}))
    shutil.copytree(os.path.join(FIX, "cdli"), os.path.join(c, "cdli")); return c


@pytest.fixture(scope="session")
def tables(cache): return cl.load("oracc:rinap/rinap4", "oracc:saao/saa01", cache=cache, download=False)


def toy():
    """A source that gives signs and lines, but no dictionary words, damage or sign types: a plain transliteration."""
    m = types.ModuleType("toy"); m.NAME, m.ABOUT = "toy", "invented, for tests"; m.available = lambda: ["one"]; m.cached = lambda cache: ["one"]; m.fetch = lambda item, cache: None
    def read(item, cache):
        k = ["toy", item, "P313523"]; T = schema.empty; t = pd.DataFrame([dict(zip(schema.KEY, k), cdli_id="P313523", has_edition=True)]).reindex(columns=schema.TEXTS)
        w = pd.DataFrame([k + [0, None, "1", 0, "a-na", None, None], k + [1, None, "1", 1, "LUGAL", None, None]], columns=schema.WORDS)
        s = pd.DataFrame([k + [0, 0, "a", None, None, "", None], k + [0, 1, "na", None, None, "", None], k + [1, 0, "LUGAL", None, None, "", None]], columns=schema.SIGNS)
        o = pd.DataFrame([dict(source="toy", project=item, records_lemmas=False, records_signs=True, records_sign_types=False, records_damage=False, records_utf8=False)]).reindex(columns=schema.SOURCES)
        return {"texts": t, "words": w, "lemmas": T("lemmas"), "signs": s, "sources": o}
    m.read = read; return m


@pytest.fixture
def with_toy(): cl.register(toy()); yield; cl.SOURCES.pop("toy")
