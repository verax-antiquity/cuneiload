"""One way in for every source. A source is a module with:

    NAME                    the word before the colon, e.g. "oracc"
    ABOUT                   one line for people
    available()             names that can be loaded
    fetch(item, cache)      download one item, unless it is in the cache
    cached(cache)           items already downloaded
    tidy(tables, **options) optional: rules this source needs once all its items are together. It sees all of `texts`, but
                            of `words` only which texts have any; it drops rows, and changes no values except in `texts`

and one of these two ways of reading, both giving the five tables of schema.py:

    read(item, cache)       one item. With files(item, cache), its raw files, a compact copy is saved, and
                            made again when one of them or the module itself changes (list helper modules there too)
  or, for a source that comes as one big file:
    parts(cache)            yields (tables, tags), a few thousand texts at a time; tags: a DataFrame of text_id and what select needs
    files(item, cache)      the raw files
    select(tags, items)     the text_ids that the items stand for"""
import pandas as pd
from . import cdli, core, oracc, schema, store

SOURCES = {}


def register(module):
    """Add a source. Also open to modules outside this package."""
    missing = [x for x in ("NAME", "ABOUT", "available", "fetch", "cached") if not hasattr(module, x)]
    if not hasattr(module, "read") and not all(hasattr(module, x) for x in ("parts", "files", "select")): missing.append("read, or parts + files + select")
    if missing: raise TypeError(f"not a source: lacks {missing}")
    SOURCES[module.NAME] = module; return module


register(oracc)
register(cdli)


def split(name):
    """'oracc:saao/saa01' -> (the oracc module, 'saao/saa01')."""
    s, colon, item = name.partition(":")
    if not colon or not item: raise ValueError(f"{name!r}: write it as source:item, e.g. oracc:saao/saa01")
    if s not in SOURCES: raise ValueError(f"no source {s!r}; there are {sorted(SOURCES)}")
    return SOURCES[s], item


def available(source): return [f"{source}:{x}" for x in SOURCES[source].available()]


def cached(cache=None): return [f"{n}:{x}" for n, m in SOURCES.items() for x in m.cached(cache or core.DEFAULT_CACHE)]


def _by(t): return {p: set(x.text_id) for p, x in t.groupby("project")}


def _fits(col, want, name):
    """Which cells begin with any of the wanted strings, whatever the capitals; True, False and None must be equal."""
    want = [want] if want is None or not isinstance(want, (list, tuple, set)) else list(want)
    if bad := [v for v in want if not (v is None or isinstance(v, (str, bool)))]: raise ValueError(f"where: {name} can be compared with strings, True, False or None, not {bad[0]!r}")
    if name == "has_edition" and any(isinstance(v, str) for v in want): raise ValueError("where: has_edition is True or False")
    text = tuple(v.lower() for v in want if isinstance(v, str)); return [(isinstance(x, str) and bool(text) and x.lower().startswith(text)) or (pd.isna(x) and None in want) or (not isinstance(x, str) and not pd.isna(x) and any(isinstance(v, bool) and v == x for v in want)) for x in col]


def _plan(names, cache, download, options, where, raw):
    """What to take from where: [(piece, its texts, ids of texts whose words are wanted)]. The texts are a whole table if the source tidies, else only names."""
    cache = cache or core.DEFAULT_CACHE; items, plan = {}, []
    if len(names) == 1 and not isinstance(names[0], str): names = names[0]
    for n in names: m, i = split(n); items.setdefault(m.NAME, []); items[m.NAME] += [i] if i not in items[m.NAME] else []
    if set(options or {}) - set(items): raise ValueError(f"options for sources not loaded: {sorted(set(options) - set(items))}")
    if set(where or {}) - set(schema.TEXTS): raise ValueError(f"where: no such columns in texts: {sorted(set(where) - set(schema.TEXTS))}")
    for s, mine in items.items():
        m = SOURCES[s]; have = m.cached(cache)
        for i in mine:
            if i in have: continue
            if not download: raise FileNotFoundError(f"{s}:{i} is not in the cache {cache!r}")
            m.fetch(i, cache); have = m.cached(cache)
        if hasattr(m, "parts"):
            P = store.pieces(cache, s, "all", m.files(None, cache), lambda: m.parts(cache), m); T = [p.tags() for p in P]; ids = m.select(pd.concat(T, ignore_index=True), mine)
            P = [(p, None if ids is None else {s: set(t.text_id) & ids}) for p, t in zip(P, T)]; P = [(p, x) for p, x in P if x is None or x[s]]
        elif hasattr(m, "files"): P = [(p, None) for i in mine for p in store.pieces(cache, s, i, m.files(i, cache), lambda i=i: [(m.read(i, cache), None)], m)]
        else: P = [(store.Piece(schema.validate(m.read(i, cache), whole=True)), None) for i in mine]
        tidy = getattr(m, "tidy", None); opts = (options or {}).get(s, {}); cols = schema.TEXTS if tidy else schema.KEY + [c for c in where or {} if c not in schema.KEY]; X = [store.to_pandas([p.get("texts", x, cols)], cols, False).assign(_piece=n) for n, (p, x) in enumerate(P)]
        t = pd.concat(X, ignore_index=True) if X else schema.empty("texts").assign(_piece=0); keep = None
        if opts and not tidy: raise ValueError(f"{s} takes no options")
        if tidy:
            none = pd.DataFrame(columns=schema.KEY); k = [p.get("words", x, schema.KEY).group_by(schema.KEY).aggregate([]) for p, x in P]; w = pd.concat([a.to_pandas().astype(str) for a in k], ignore_index=True) if k else none
            who = t[schema.KEY + ["_piece"]]; got = tidy({"texts": t[schema.TEXTS], "words": w, "lemmas": none, "signs": none, "sources": schema.empty("sources")}, **opts); t = got["texts"].merge(who, on=schema.KEY); keep = got["words"][schema.KEY].drop_duplicates()
        for c, v in (where or {}).items(): t = t[_fits(t[c], v, c)]
        if t.duplicated(schema.KEY).any(): raise ValueError(f"{s}: the same text twice in one project")
        if tidy and not raw: t["raw"] = None
        with_words = t[schema.KEY + ["_piece"]] if keep is None else t[schema.KEY + ["_piece"]].merge(keep, on=schema.KEY); ids = {n: _by(x) for n, x in with_words.groupby("_piece")}
        plan += [(P[n][0], x[cols], ids.get(n, {})) for n, x in t.groupby("_piece", sort=True)]
    return plan


def _tables(plan, compact, raw):
    """The five tables for a plan, piece by piece."""
    texts = lambda p, x: store.to_arrow(x, "texts") if list(x) == schema.TEXTS else p.get("texts", _by(x)) if raw else store.blank(p.get("texts", _by(x), [c for c in schema.TEXTS if c != "raw"]), "raw", "texts")
    out = {"texts": store.to_pandas([texts(p, x) for p, x, _ in plan], "texts", compact)}
    for k in ("words", "lemmas", "signs"): out[k] = store.to_pandas([p.get(k, ids) for p, _, ids in plan if ids], k, compact)
    out["sources"] = store.to_pandas([p.get("sources") for p, _, _ in plan], "sources", False).drop_duplicates(["source", "project"], ignore_index=True)
    return {k: out[k] for k in schema.COLUMNS}


def load(*names, cache=None, download=True, options=None, where=None, compact=False, raw=True):
    """Load items of any sources into one set of tables: {'texts', 'words', 'lemmas', 'signs', 'sources'}.

    where    only texts whose columns begin so, whatever the capitals, e.g. {"period": "Old Babylonian", "genre": ["Letter", "Legal"]};
             True, False and None (nothing given) must match exactly, e.g. {"has_edition": True}
    compact  True: columns with much repetition become pandas categories, about a third of the memory for a big load, but they do not
             behave like strings in everything (see the README)
    raw      False leaves texts.raw empty, which saves memory in big loads
    options  per source, e.g. {"oracc": {"keep_shared": True}}

    A tablet found in two sources is kept from both; link them by texts.cdli_id."""
    return _tables(_plan(names, cache, download, options, where, raw), compact, raw)


def batches(*names, texts=2000, cache=None, download=True, options=None, where=None, compact=False, raw=True):
    """The same, a batch at a time: yields sets of tables of up to `texts` whole texts each. No text is split."""
    if texts < 1: raise ValueError("texts: at least 1 in a batch")
    plan = _plan(names, cache, download, options, where, raw)
    for p, t, ids in plan:
        for n in range(0, len(t), texts): x = t.iloc[n:n + texts]; yield _tables([(p, x, {q: s & ids.get(q, set()) for q, s in _by(x).items()})], compact, raw)


def versions(tables):
    """What was loaded and when it was built, to cite with results: {'oracc:saao/saa01': '2024-06-07T07:23:25'}."""
    return {f"{r.source}:{r.project}": r.snapshot for r in tables["sources"].itertuples()}
