"""The saved copy. Each source is read from its raw files once, a piece at a time, and kept as Parquet in <cache>/store.
Loading then takes from it only the texts asked for. A piece is made again if its raw files or this package's code change.
Repeated words ("syllabic", a tablet's number) are stored once and pointed to, on disk and in memory."""
import hashlib, inspect, json, os, pathlib, re, shutil, sys, tempfile, time, warnings
import pandas as pd, pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
from . import schema

_INT, _BOOL = {"word_index", "sign_index", "lemma_index", "position"}, {"has_edition"} | {"records_" + x for x in schema.CAN_RECORD}
PLAIN = {"raw", "url", "designation"}                # different in nearly every row: pointing to them would save nothing
ARROW = {t: pa.schema([(c, pa.int32() if c in _INT else pa.bool_() if c in _BOOL else pa.string()) for c in cols]) for t, cols in schema.COLUMNS.items()}


def to_arrow(df, name):
    d = {}
    for f in ARROW[name]:
        x = df[f.name]; x = x.astype(object).where(x.notna(), None) if f.type == pa.string() else x
        try: a = pa.array(x, type=f.type, from_pandas=True)
        except (pa.ArrowInvalid, pa.ArrowTypeError) as e: raise ValueError(f"{name}.{f.name} should hold {f.type}: {e}") from e
        d[f.name] = a if f.type != pa.string() or f.name in PLAIN else a.dictionary_encode()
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
    def __init__(self, tables=None, folder=None, tags=None): self.t, self.folder, self._tags = None if tables is None else {k: to_arrow(v, k) for k, v in tables.items()}, folder, tags

    def get(self, name, ids=None, columns=None):
        """An Arrow table. ids: only these texts, {project: text_ids}."""
        cols = columns or schema.COLUMNS[name]; want = None
        if ids is not None and name != "sources":
            want = pc.scalar(False)
            for p, x in ids.items(): want = want | ((pc.field("project") == p) & pc.field("text_id").isin(pa.array(sorted(x), pa.string())))
        if self.t is not None: t = self.t[name]; return (t if want is None else t.filter(want)).select(cols)
        return self._read(name, columns=cols, filters=want, read_dictionary=[c for c in cols if ARROW[name].field(c).type == pa.string() and c not in PLAIN])

    def tags(self): return self._tags if self.folder is None else self._read("tags").to_pandas()

    def _read(self, name, **kw):
        try: return pq.read_table(self.folder / f"{name}.parquet", **kw)
        except (pa.ArrowInvalid, OSError) as e:
            copy = self.folder.parent
            try: (copy / "complete.json").unlink(missing_ok=True)              # so that the next load makes it again
            except OSError: raise OSError(f"the saved copy {copy} cannot be read ({e}); delete it and load again") from e
            raise OSError(f"the saved copy {copy} could not be read ({e}); load again and it will be made afresh") from e


def _code(module):
    """This package's code, and the source's own if it is not part of it."""
    h = hashlib.sha256(); here = pathlib.Path(__file__).parent; own = getattr(module, "__file__", None)
    for f in sorted(here.glob("*.py")) + ([pathlib.Path(own)] if own and pathlib.Path(own).parent != here else []): h.update(f.read_bytes())
    return h.hexdigest()


def key(name, paths, module):
    """Changes when the item, its raw files or the code do."""
    s = [(os.path.basename(p), os.stat(p).st_size, os.stat(p).st_mtime_ns) for p in paths]; return hashlib.sha256(repr((name, s, _code(module))).encode()).hexdigest()[:20]


def _save(tables, folder, tags):
    folder.mkdir(parents=True)
    for k in schema.COLUMNS: pq.write_table(to_arrow(tables[k], k), folder / f"{k}.parquet", compression="zstd", row_group_size=50000)
    if tags is not None: pq.write_table(pa.Table.from_pandas(tags, preserve_index=False), folder / "tags.parquet")


def _whole(folder):
    """The pieces of a finished copy, or None if it is missing or lacks something."""
    try:
        size = json.loads((folder / "complete.json").read_text())["files"]
        if not size or any((folder / f).stat().st_size != n for f, n in size.items()): return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError): return None
    try: os.utime(folder / "complete.json")                                     # in use: see the clearing in pieces
    except OSError: pass
    return sorted({folder / f.split("/")[0] for f in size})


DAY = 86400


def _age(p, gone=0):
    """Seconds since it was changed; `gone` if it is not there, as when another program has just taken it away."""
    try: return time.time() - p.stat().st_mtime
    except OSError: return gone


def _set_aside(folder):
    """Remove a damaged copy, but put it back if another program has mended it in the meantime."""
    aside = folder.with_name(folder.name + f".{os.getpid()}-{time.time_ns()}.part")
    try: os.replace(folder, aside)
    except OSError: return
    if _whole(aside) is not None:
        try: os.replace(aside, folder); return
        except OSError: pass
    shutil.rmtree(aside, ignore_errors=True)


def pieces(cache, source, name, paths, make, module):
    """The saved pieces of `name`, made now if need be. make() yields (tables, tags or None), one piece at a time.
    Where nothing can be written, the pieces stay in memory. Several programs may do this at once: each makes its own copy and the first one stays."""
    home = pathlib.Path(cache) / "store" / source; base = re.sub(r"[^\w-]", "-", name) + "~" + hashlib.sha256(name.encode()).hexdigest()[:8]; want = home / f"{base}.{key(name, paths, module)}"; P = _whole(want)
    if P is None:
        def made():
            n = 0
            for n, (t, tags) in enumerate(make(), 1): yield schema.validate(t, whole=True), tags
            if not n: raise ValueError(f"{source}:{name} gave no texts")
        try: home.mkdir(parents=True, exist_ok=True); tmp = pathlib.Path(tempfile.mkdtemp(prefix=f"{base}.", suffix=".part", dir=home))
        except OSError as e: warnings.warn(f"cannot save a compact copy in {home} ({e.strerror}); reading {source}:{name} into memory each time"); return [Piece(t, tags=g) for t, g in made()]
        try:
            for n, (t, g) in enumerate(made()): _save(t, tmp / f"{n:04}", g); print(f"\r{source}: saving a compact copy of {name}, part {n + 1} (once only)", end="", file=sys.stderr, flush=True)
            print(file=sys.stderr); (tmp / "complete.json").write_text(json.dumps({"item": name, "files": {f.relative_to(tmp).as_posix(): f.stat().st_size for f in sorted(tmp.rglob("*.parquet"))}})); os.chmod(tmp, 0o755)
            if _whole(want) is None:
                if want.exists(): _set_aside(want)                             # damaged
                try: os.replace(tmp, want)
                except OSError:
                    if _whole(want) is None: raise                             # else another program was quicker
        finally: shutil.rmtree(tmp, ignore_errors=True)
        for p in home.iterdir():                                                # copies from older files or code, and what a killed run left, unless used in the last day
            if (p != want and re.fullmatch(re.escape(base) + r"\.[0-9a-f]{20}", p.name) or p.name.endswith(".part")) and min(_age(p), _age(p / "complete.json", 1e9)) > DAY: shutil.rmtree(p, ignore_errors=True)
        P = _whole(want)
        if P is None: raise OSError(f"the saved copy {want} was removed while in use; try again")
    return [Piece(folder=p) for p in P]
