"""Oracc (oracc.org): project JSON zips -> the shared tables. Items are project names, e.g. "saao/saa01".

Zips are read in place (not unzipped). Sub-project zips are needed for per-text
JSON (umbrella zips such as rinap.zip can have an empty corpusjson/).

Sign types come from Oracc's own GDL markup in each word's `gdl` node:
  role=logo or an uppercase `s` value -> logogram; `v` -> syllabic;
  det=semantic -> determinative; det=phonetic -> phonetic complement;
  `n`/`r` -> number; broken `x` and anything else -> unknown.
"""
import json, os, re, zipfile
import urllib.error, warnings
import pandas as pd
from . import core, schema

BASE_URL = "https://build-oracc.museum.upenn.edu/json/"
PROJECTS_URL = "https://build-oracc.museum.upenn.edu/projects.json"
SOURCE = NAME = "oracc"
ABOUT = "Open Richly Annotated Cuneiform Corpus: expert editions with dictionary words"
NOTES = "Ambiguous readings: the first choice is kept. Licence as given in the data files; the web pages say CC BY-SA 3.0."
# catalogue field -> texts column
CAT_MAP = {"designation": "designation", "language": "language", "period": "period",
           "genre": "genre", "subgenre": "subgenre", "provenience": "provenience",
           "ruler": "ruler", "date_of_origin": "date_of_origin",
           "ancient_author": "sender", "ancient_recipient": "recipient"}


def zip_name(project):
    return project.replace("/", "-") + ".zip"


def zip_path(project, cache=core.DEFAULT_CACHE):
    return os.path.join(cache, "oracc", zip_name(project))


def fetch(project, cache=core.DEFAULT_CACHE, **kw):
    return core.fetch(BASE_URL + zip_name(project), zip_path(project, cache), **kw)


# ---------- signs ----------
def _damage(leaf):
    return {"missing": "missing", "damaged": "damaged"}.get(leaf.get("break"), "none")


def _flags(leaf):
    f = ""
    if leaf.get("queried"): f += "?"
    if leaf.get("gdl_collated"): f += "*"
    if leaf.get("gdl_em"): f += "!"
    return f


def _value(leaf):
    for k in ("v", "s", "form", "r"):
        if k in leaf: return leaf[k]
    if leaf.get("x") or "x" in leaf: return "x"
    return leaf.get("p", "")


def _leaf_type(leaf, ctx):
    if ctx: return ctx
    if "n" in leaf or "r" in leaf or "t" in leaf or "sexified" in leaf: return "number"
    if leaf.get("x") or leaf.get("v") == "x": return "unknown"
    if leaf.get("role") == "logo" or "s" in leaf: return "logogram"
    if "v" in leaf: return "syllabic"
    if "form" in leaf: return "logogram" if leaf["form"][:1].isupper() else "syllabic"
    return "unknown"


def parse_gdl(gdl):
    """Flatten a word's gdl list into [(value, sign_type, damage, flags)]."""
    return [x[:4] for x in _parse_gdl_full(gdl)]


def _parse_gdl_full(gdl):
    """As parse_gdl, plus each sign's cuneiform character (utf8) where the project gives it."""
    out = []

    def walk(g, ctx):
        if isinstance(g, list):
            for x in g: walk(x, ctx)
            return
        if not isinstance(g, dict): return
        c = ctx
        if g.get("det") == "semantic": c = "determinative"
        elif g.get("det") == "phonetic": c = "phonetic complement"
        kids = [g[k] for k in ("seq", "group", "gdl") if k in g]
        if kids:
            for k in kids: walk(k, c)
            return
        t = _leaf_type(g, None)
        if c and t not in ("number", "unknown"): t = c   # determinative/complement wins over logo/syll
        elif c == "determinative" and t == "unknown": t = c
        out.append((_value(g), t, _damage(g), _flags(g), g.get("utf8")))

    walk(gdl, None)
    return out


def _word_damage(signs):
    ds = {x[2] for x in signs}
    return "missing" if "missing" in ds else "damaged" if "damaged" in ds else "none"


# ---------- per-text JSON ----------
def parse_text(doc, project):
    """Rows for words, lemmas and signs from one corpusjson document."""
    tid = doc.get("textid"); words, lemmas, signs = [], [], []; state = {"line": None, "pos": 0}

    def word(l):
        f, ref = l.get("f", {}), l.get("ref"); key = [SOURCE, project, tid]
        if ref and words and words[-1][4] == ref:                # a second dictionary word in the same written word
            wi = words[-1][3]; k = 1 + max((x[4] for x in reversed(lemmas) if x[3] == wi), default=0); given = True
        else:
            wi, k = len(words), 0; sg = _parse_gdl_full(f.get("gdl", []))
            words.append(key + [wi, ref, state["line"], state["pos"], f.get("form"), f.get("lang"), _word_damage(sg)]); state["pos"] += 1
            signs.extend(key + [wi, si, v, ty, d, fl, u] for si, (v, ty, d, fl, u) in enumerate(sg))
            given = any(f.get(x) is not None for x in ("cf", "gw", "pos", "sense", "norm"))
        if given: lemmas.append(key + [wi, k, f.get("cf"), f.get("gw"), f.get("pos"), f.get("sense"), f.get("norm"), f.get("lang")])

    def walk(n):
        if isinstance(n, list):
            for x in n: walk(x)
            return
        if not isinstance(n, dict): return
        node = n.get("node")
        if node == "d" and n.get("type") == "line-start": state["line"], state["pos"] = n.get("label"), 0
        elif node == "l": word(n); return
        elif node == "ll":                      # ambiguous lemmatisation: keep the first
            ls = [x for x in n.get("choices", n.get("cdl", [])) if isinstance(x, dict) and x.get("node") == "l"]
            if ls: word(ls[0])
            return
        walk(n.get("cdl", []))

    walk(doc.get("cdl", [])); return words, lemmas, signs


# ---------- project ----------
def files(project, cache=core.DEFAULT_CACHE): return [zip_path(project, cache)]


def read(project, cache=core.DEFAULT_CACHE): return read_project(zip_path(project, cache), project)


def read_project(zpath, project):
    """Read one project zip into the shared tables."""
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
        if not any(n.startswith(project + "/") for n in names): raise ValueError(f"{zpath} holds no project called {project!r}")
        js = lambda n: json.loads(z.read(n)) if n in names else None
        meta = js(f"{project}/metadata.json") or {}; cat = (js(f"{project}/catalogue.json") or {}).get("members", {})
        words, lemmas, signs, edited = [], [], [], set(); pat = re.compile(re.escape(project) + r"/corpusjson/([^/]+)\.json$")
        for name in sorted(names):
            m = pat.match(name)
            if not m: continue
            try: doc = json.loads(z.read(name))
            except ValueError: continue          # Oracc ships some empty files
            w, l, s = parse_text(doc, project); edited.add(m.group(1)); words += w; lemmas += l; signs += s
    texts = []
    for tid, m in list(cat.items()) + [(x, None) for x in sorted(edited - set(cat))]:      # edited but not in the catalogue: kept, with nothing said about it
        row = {"source": SOURCE, "project": project, "text_id": tid, "cdli_id": tid if re.fullmatch(r"P\d{6}", tid) else None, "has_edition": tid in edited, "superseded_by": None,
               "url": f"http://oracc.org/{project}/{tid}", "raw": None if m is None else json.dumps(m, ensure_ascii=False)}
        texts.append(row | {col: (m or {}).get(k) for k, col in CAT_MAP.items()})
    about = {"source": SOURCE, "project": project, "snapshot": meta.get("UTC-timestamp"), "licence": meta.get("license"), "licence_url": meta.get("license-url"), "url": meta.get("source"), "notes": NOTES} | {"records_" + x: True for x in schema.CAN_RECORD}
    return {"texts": pd.DataFrame(texts, columns=None if texts else schema.TEXTS).reindex(columns=schema.TEXTS), "words": pd.DataFrame(words, columns=schema.WORDS), "lemmas": pd.DataFrame(lemmas, columns=schema.LEMMAS),
            "signs": pd.DataFrame(signs, columns=schema.SIGNS), "sources": pd.DataFrame([about])[schema.SOURCES]}


_TWICE = re.compile(r"edited twice in the SAA series: SAA (\d+) (\d+) \((\w+)\) and SAA (\d+) (\d+) \((\w+)\)")


def drop_superseded(t):
    """SAAo letters edited in two SAA volumes: keep the later edition.
    The earlier text keeps its texts row, with superseded_by set, but loses its words and signs
    when the later edition is loaded. Joins ('Join: ...') are different fragments, not duplicates."""
    texts = t["texts"]
    loaded = set(texts.text_id[texts.has_edition])
    sup = {}
    for raw in texts.raw.dropna():
        m = _TWICE.search(raw)
        if not m: continue
        a, b = (int(m[1]), int(m[2]), m[3]), (int(m[4]), int(m[5]), m[6])
        old, new = sorted([a, b])
        if new[2] in loaded: sup[old[2]] = new[2]
    texts["superseded_by"] = texts.text_id.map(sup)
    for k in ("words", "lemmas", "signs"):
        t[k] = t[k][~t[k].text_id.isin(sup)].reset_index(drop=True)
    return t


def drop_shared(t):
    """Some tablets are edited in two projects (e.g. cams/gkab and atae/huzirina). Keep the copy from the
    project listed first and drop the rest, so each tablet is counted once. A copy with no words (a catalogue
    entry only) is kept only if no project has words for that tablet. Prints what it drops."""
    x = t["texts"]
    has = t["words"][["source", "text_id", "project"]].drop_duplicates().assign(_empty=False)
    x = x.merge(has, on=["source", "text_id", "project"], how="left")
    x["_empty"] = x["_empty"].isna()
    x = x.sort_values("_empty", kind="stable").drop(columns="_empty")
    first = x.drop_duplicates(["source", "text_id"])[["source", "text_id", "project"]]
    dup = x[x.duplicated(["source", "text_id"])]
    if len(dup):
        print(f"shared texts: kept 1 copy of {dup.text_id.nunique()} texts edited in more than one project; dropped",
              dup.project.value_counts().to_dict())
        t["texts"] = t["texts"].merge(first, on=["source", "text_id", "project"]).reset_index(drop=True)
        for k in ("words", "lemmas", "signs"):
            m = t[k].merge(first, on=["source", "text_id"], suffixes=("", "_keep"))
            t[k] = m[m.project == m.project_keep].drop(columns="project_keep").reset_index(drop=True)
    return t


def available(url=BASE_URL):
    """Names of the projects Oracc offers for download, e.g. ['adsd', 'saao/saa01', ...], read from the
    server's file listing. Umbrella projects are listed too; load their sub-projects for texts.
    If the listing is down, Oracc's shorter list of public projects is given, with a warning."""
    try: html = core.get_text(url)
    except urllib.error.HTTPError as e:
        warnings.warn(f"Oracc's file listing is not working ({e}); giving its list of public projects, which leaves some out (e.g. riao/ria1) and may name some without a download")
        return sorted(json.loads(core.get_text(PROJECTS_URL))["public"])
    return sorted({m.replace("-", "/") for m in re.findall(r'href="([^"/]+)\.zip"', html)})


def glossary(project, cache=core.DEFAULT_CACHE, download_missing=True):
    """A project's dictionaries (gloss-*.json): one row per spelling of each headword.
    Columns: project, lang, cf (dictionary form), gw (guideword), pos, headword_count, form, form_count."""
    zp = zip_path(project, cache)
    if not os.path.exists(zp):
        if not download_missing: raise FileNotFoundError(zp)
        fetch(project, cache)
    rows = []
    with zipfile.ZipFile(zp) as z:
        for name in z.namelist():
            if not re.fullmatch(re.escape(project) + r"/gloss-[^/]+\.json", name): continue
            g = json.loads(z.read(name))
            for e in g.get("entries", []):
                forms = e.get("forms") or [{}]
                for f in forms:
                    rows.append([project, g.get("lang"), e.get("cf"), e.get("gw"), e.get("pos"),
                                 int(e.get("icount", 0) or 0), f.get("n"), int(f.get("icount", 0) or 0)])
    return pd.DataFrame(rows, columns=["project", "lang", "cf", "gw", "pos", "headword_count", "form", "form_count"])


def cached(cache=core.DEFAULT_CACHE):
    """Projects whose zips are already in the cache, e.g. ['rinap/rinap1', 'saao/saa01', 'riao']."""
    d = os.path.join(cache, "oracc")
    if not os.path.isdir(d): return []
    return sorted(f[:-4].replace("-", "/") for f in os.listdir(d) if f.endswith(".zip"))


def tidy(t, keep_superseded=False, keep_shared=False):
    """Oracc's own duplicates: letters edited in two SAA volumes, and tablets edited in two projects."""
    if not keep_superseded: t = drop_superseded(t)
    return t if keep_shared else drop_shared(t)
