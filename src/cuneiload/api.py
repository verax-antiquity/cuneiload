"""One way in for every source. A source is a module with:

    NAME                         the word before the colon, e.g. "oracc"
    ABOUT                        one line for people
    available()                  names that can be loaded
    fetch(item, cache)           download one item, unless it is in the cache; returns its path
    read(item, cache)            one item from the cache as the five tables of schema.py
    tidy(tables, **options)      optional: rules this source needs once all its items are together
    cached(cache)                items already downloaded"""
from . import core, oracc, schema

SOURCES = {}


def register(module):
    """Add a source. Also open to modules outside this package."""
    missing = [x for x in ("NAME", "ABOUT", "available", "fetch", "read", "cached") if not hasattr(module, x)]
    if missing: raise TypeError(f"not a source: lacks {missing}")
    SOURCES[module.NAME] = module; return module


register(oracc)


def split(name):
    """'oracc:saao/saa01' -> (the oracc module, 'saao/saa01')."""
    s, colon, item = name.partition(":")
    if not colon or not item: raise ValueError(f"{name!r}: write it as source:item, e.g. oracc:saao/saa01")
    if s not in SOURCES: raise ValueError(f"no source {s!r}; there are {sorted(SOURCES)}")
    return SOURCES[s], item


def available(source): return [f"{source}:{x}" for x in SOURCES[source].available()]


def cached(cache=None): return [f"{n}:{x}" for n, m in SOURCES.items() for x in m.cached(cache or core.DEFAULT_CACHE)]


def load(*names, cache=None, download=True, options=None):
    """Load items of any sources into one set of tables: {'texts', 'words', 'lemmas', 'signs', 'sources'}.
    options: per source, e.g. {"oracc": {"keep_shared": True}}. A tablet found in two sources is kept from both; link them by texts.cdli_id."""
    cache = cache or core.DEFAULT_CACHE; items = {}
    if len(names) == 1 and not isinstance(names[0], str): names = names[0]
    for n in names: m, i = split(n); items.setdefault(m.NAME, []); items[m.NAME] += [i] if i not in items[m.NAME] else []
    parts = []
    for s, mine in items.items():
        m = SOURCES[s]; got = []
        for i in mine:
            if i not in m.cached(cache):
                if not download: raise FileNotFoundError(f"{s}:{i} is not in the cache {cache!r}")
                m.fetch(i, cache)
            got.append(m.read(i, cache))
        t = schema.concat(got); parts.append(m.tidy(t, **(options or {}).get(s, {})) if hasattr(m, "tidy") else t)
    return schema.validate(schema.concat(parts))


def versions(tables):
    """What was loaded and when it was built, to cite with results: {'oracc:saao/saa01': '2024-06-07T07:23:25'}."""
    return {f"{r.source}:{r.project}": r.snapshot for r in tables["sources"].itertuples()}
