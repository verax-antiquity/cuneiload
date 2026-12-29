"""Command line: cuneiload sources | list | load | glossary | conllu."""
import argparse, os, sys
from . import api, core, oracc, schema, text


def main(argv=None):
    try: return _run(argv)
    except (ValueError, KeyError, FileNotFoundError) as e: print(f"cuneiload: {e.args[0] if not isinstance(e, FileNotFoundError) or e.errno is None else e}", file=sys.stderr); return 2


def _run(argv):
    ap = argparse.ArgumentParser(prog="cuneiload", description="Load cuneiform texts into tables."); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sources", help="the sources this version can read")
    p = sub.add_parser("list", help="what a source offers"); p.add_argument("source", nargs="?", default="oracc")
    for name, hlp in (("load", "load items and write the tables as Parquet"), ("conllu", "load items and write their words as CoNLL-U")):
        p = sub.add_parser(name, help=hlp); p.add_argument("items", nargs="+", help="e.g. oracc:rinap/rinap4 oracc:saao/saa01"); p.add_argument("--cache", default=core.DEFAULT_CACHE)
        p.add_argument("--period", help="only texts whose period begins so, e.g. 'Old Babylonian'")
        p.add_argument("--no-download", action="store_true"); p.add_argument("--out", default="out/tables" if name == "load" else "out/words.conllu")
    g = sub.add_parser("glossary", help="write an Oracc project's glossary as CSV"); g.add_argument("project"); g.add_argument("--cache", default=core.DEFAULT_CACHE); g.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    if a.cmd == "sources": print("\n".join(f"{n}: {m.ABOUT}" for n, m in api.SOURCES.items())); return 0
    if a.cmd == "list" and a.source not in api.SOURCES: raise ValueError(f"no source {a.source!r}; there are {sorted(api.SOURCES)}")
    if a.cmd == "list": print("\n".join(api.available(a.source))); return 0
    if a.cmd == "glossary":
        name = a.project.removeprefix("oracc:"); df = oracc.glossary(name, a.cache); out = a.out or name.replace("/", "-") + "-glossary.csv"; os.makedirs(os.path.dirname(out) or ".", exist_ok=True); df.to_csv(out, index=False); print(f"{out}: {len(df):,} rows"); return 0
    t = api.load(*a.items, cache=a.cache, download=not a.no_download, where={"period": a.period} if a.period else None)
    if a.cmd == "load":
        schema.to_parquet(t, a.out)
        for k, df in t.items(): print(f"{k}: {len(df):,} rows")
    else: os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True); text.to_conllu(t, a.out); print(a.out)
    for k, v in api.versions(t).items(): print(f"{k}: built {v}")
    return 0


if __name__ == "__main__": sys.exit(main())
