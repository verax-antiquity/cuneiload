"""The saved copy. Each source is read from its raw files once, a piece at a time, and kept as Parquet in <cache>/store.
Loading then takes from it only the texts asked for. A piece is made again if its raw files or this package's code change.
Repeated words ("syllabic", a tablet's number) are stored once and pointed to, on disk and in memory."""
import hashlib, os, pathlib, shutil, sys
import pandas as pd, pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
from . import schema

_INT, _BOOL = {"word_index", "sign_index", "lemma_index", "position"}, {"has_edition"} | {"records_" + x for x in schema.CAN_RECORD}
PLAIN = {"raw", "url", "designation"}                # different in nearly every row: pointing to them would save nothing
ARROW = {t: pa.schema([(c, pa.int32() if c in _INT else pa.bool_() if c in _BOOL else pa.string()) for c in cols]) for t, cols in schema.COLUMNS.items()}


def to_arrow(df, name):
    d = {}
    for f in ARROW[name]:
        x = df[f.name]; x = x.astype(object).where(x.notna(), None) if f.type == pa.string() else x
        a = pa.array(x, type=f.type, from_pandas=True); d[f.name] = a if f.type != pa.string() or f.name in PLAIN else a.dictionary_encode()
    return pa.table(d)


def blank(t, column, name): return t.append_column(ARROW[name].field(column), pa.nulls(len(t), pa.string())).select(schema.COLUMNS[name])


def to_pandas(tables, name, compact):
    """Join Arrow tables of one kind into a DataFrame. name: which kind, or a list of text columns."""
    if not tables: tables = [to_arrow(schema.empty(name), name)]
    t = pa.concat_tables(tables, promote_options="permissive")
    if not compact: kind = ARROW["texts" if isinstance(name, list) else name]; return pa.table({c: t[c].cast(kind.field(c).type) for c in t.column_names}).to_pandas()
    del tables; t = t.unify_dictionaries(); df = t.to_pandas(self_destruct=True, split_blocks=True); del t
    for c in df:
        if isinstance(df[c].dtype, pd.CategoricalDtype): x = df[c].cat.remove_unused_categories(); df[c] = x.cat.set_categories(sorted(x.cat.categories))
    return df


class Piece:
    """Part of a source: in memory, or saved in a folder."""
    def __init__(self, tables=None, folder=None): self.t, self.folder = None if tables is None else {k: to_arrow(v, k) for k, v in tables.items()}, folder

    def get(self, name, ids=None, columns=None):
        """An Arrow table; ids: only these texts."""
        cols = columns or schema.COLUMNS[name]; want = None if ids is None or name == "sources" else pc.field("text_id").isin(pa.array(sorted(ids), pa.string()))
        if self.t is not None: t = self.t[name].select(cols); return t if want is None else t.filter(want)
        return pq.read_table(self.folder / f"{name}.parquet", columns=cols, filters=want, read_dictionary=[c for c in cols if ARROW[name].field(c).type == pa.string() and c not in PLAIN])

    def tags(self): return pq.read_table(self.folder / "tags.parquet").to_pandas()


def _code():
    h = hashlib.sha256()
    for f in sorted(pathlib.Path(__file__).parent.glob("*.py")): h.update(f.read_bytes())
    return h.hexdigest()


def key(paths):
    """Changes when the raw files or the code do."""
    s = [(os.path.basename(p), os.stat(p).st_size, os.stat(p).st_mtime_ns) for p in paths]; return hashlib.sha256(repr((s, _code())).encode()).hexdigest()[:20]


def _save(tables, folder, tags=None):
    schema.validate(tables); folder.mkdir(parents=True)
    for k in schema.COLUMNS: pq.write_table(to_arrow(tables[k], k), folder / f"{k}.parquet", compression="zstd", row_group_size=50000)
    if tags is not None: pq.write_table(pa.Table.from_pandas(tags, preserve_index=False), folder / "tags.parquet")


def pieces(cache, source, name, paths, make):
    """The saved pieces of `name`, made now if need be. make() yields tables, or (tables, tags), one piece at a time."""
    home = pathlib.Path(cache) / "store" / source; base = name.replace("/", "-"); want = home / f"{base}.{key(paths)}"
    if not want.exists():
        tmp = home / f"{base}.{os.getpid()}.part"; shutil.rmtree(tmp, ignore_errors=True)
        try:
            for n, x in enumerate(make()): _save(*(x if isinstance(x, tuple) else (x,))[:1], tmp / f"{n:04}", *(x[1:] if isinstance(x, tuple) else ())); print(f"\r{source}: saving a compact copy of {name}, part {n + 1} (once only)", end="", file=sys.stderr, flush=True)
            print(file=sys.stderr); old = [p for p in home.glob(f"{base}.*") if p != tmp and not p.name.endswith(".part") and p.name.rpartition(".")[0] == base]
            if not want.exists(): os.replace(tmp, want)
            for p in old: shutil.rmtree(p, ignore_errors=True)            # copies made from older files or code
        finally: shutil.rmtree(tmp, ignore_errors=True)
    return [Piece(folder=p) for p in sorted(want.iterdir())]
