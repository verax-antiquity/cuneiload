"""The tables every source is read into. Column order is fixed.

word_index counts a text's words from 0, and position the words of each line from 0, neither skipping a number.
A line of a text is the words with the same word_index - position: labels (line_ref) can repeat.

texts    one row per text in a project       key: source, project, text_id
words    one row per WRITTEN word            key: text + word_index
lemmas   one row per dictionary word         key: word + lemma_index  (a written word can hold two: {LU₂}EN.NAM = bēl pīhāti)
signs    one row per sign                    key: word + sign_index
sources  one row per source and project      what it is, its version, its licence, and what it records

An empty cell means the source gives nothing there. Whether it could have is in `sources`: if records_damage is False,
damage is empty everywhere, which is not the same as "none" (undamaged). Whatever fits no column is kept in texts.raw."""
import os
import pandas as pd

KEY = ["source", "project", "text_id"]
TEXTS = KEY + ["cdli_id", "designation", "language", "period", "genre", "subgenre", "provenience", "ruler", "date_of_origin",
               "sender", "recipient", "has_edition", "superseded_by", "url", "raw"]
WORDS = KEY + ["word_index", "word_ref", "line_ref", "position", "form", "language", "damage"]
LEMMAS = KEY + ["word_index", "lemma_index", "lemma", "guideword", "pos", "sense", "norm", "language"]
SIGNS = KEY + ["word_index", "sign_index", "sign_value", "sign_type", "damage", "flags", "utf8"]
CAN_RECORD = ["lemmas", "signs", "sign_types", "damage", "utf8"]
SOURCES = ["source", "project", "snapshot", "licence", "licence_url", "url"] + ["records_" + x for x in CAN_RECORD] + ["notes"]

COLUMNS = {"texts": TEXTS, "words": WORDS, "lemmas": LEMMAS, "signs": SIGNS, "sources": SOURCES}
SIGN_TYPES = ["logogram", "syllabic", "determinative", "phonetic complement", "number", "unknown"]
DAMAGE = ["none", "damaged", "missing"]   # damaged = half-brackets, missing = square brackets (restored)


def empty(name): return pd.DataFrame(columns=COLUMNS[name])


def concat(parts):
    """Join several sets of tables into one."""
    parts = list(parts)
    out = {k: pd.concat([plain(p[k]) for p in parts], ignore_index=True) if parts else empty(k) for k in COLUMNS}; out["sources"] = out["sources"].drop_duplicates(["source", "project"], ignore_index=True)
    for k, cols in (("words", ["word_index", "position"]), ("lemmas", ["word_index", "lemma_index"]), ("signs", ["word_index", "sign_index"])):
        for c in cols: out[k][c] = out[k][c].astype("int64")
    return out


def _inside(a, b, on):
    """Are all of a's keys among b's?"""
    if not len(a): return True
    return bool((a[on].drop_duplicates().merge(b[on].drop_duplicates(), on=on, how="left", indicator=True)["_merge"] == "both").all())


def validate(tables, whole=False):
    """Raise ValueError if the tables break the rules above. Returns them unchanged.
    whole: also check that no word of a text is missing, as when a source is first read."""
    errs = []
    for name, cols in COLUMNS.items():
        if name not in tables: errs.append(f"missing table {name}")
        elif list(tables[name].columns) != cols: errs.append(f"{name}: columns {list(tables[name].columns)} != {cols}")
    if errs: raise ValueError("; ".join(errs))
    t, w, l, s, so = (tables[k] for k in ("texts", "words", "lemmas", "signs", "sources")); word = KEY + ["word_index"]
    for n, df, key in (("texts", t, KEY), ("words", w, word), ("lemmas", l, word + ["lemma_index"]), ("signs", s, word + ["sign_index"]), ("sources", so, ["source", "project"])):
        if df[key].isna().any(axis=None): errs.append(f"{n}: empty key")
        if df.duplicated(key).any(): errs.append(f"{n}: duplicate keys")
    if w.position.isna().any(): errs.append("words: empty position")
    elif len(w) and ((w.position < 0) | (w.position > w.word_index)).any(): errs.append("words: position must count from 0 in each line, and word_index from 0 in each text")
    elif whole and len(w):
        x = w.sort_values(word); new = x.duplicated(KEY).map({True: False, False: True}); step = x.word_index.diff().where(~new, 1) == 1; start = ~new | (x.word_index == 0); along = (x.position == 0) | (x.position.diff() == 1) & ~new
        if not (step & start & along).all(): errs.append("words: word_index or position skips a number")
    ref = w[w.word_ref.notna()]
    if ref.duplicated(KEY + ["word_ref"]).any(): errs.append("words: one written word on two rows")
    if set(s.sign_type.dropna()) - set(SIGN_TYPES): errs.append(f"signs: unknown sign_type {set(s.sign_type.dropna()) - set(SIGN_TYPES)}")
    for n, df in (("words", w), ("signs", s)):
        if set(df.damage.dropna()) - set(DAMAGE): errs.append(f"{n}: unknown damage {set(df.damage.dropna()) - set(DAMAGE)}")
    for n, a, b, on in (("words without a text", w, t, KEY), ("lemmas without a word", l, w, word), ("signs without a word", s, w, word), ("texts without a source", t, so, ["source", "project"])):
        if not _inside(a, b, on): errs.append(n)
    for r in so.itertuples():                       # a source may not leave blank what it says it records, nor fill what it says it does not
        mine = lambda df: df[(df.source == r.source) & (df.project == r.project)]
        for what, df, col in (("lemmas", l, None), ("signs", s, None), ("sign_types", s, "sign_type"), ("damage", w, "damage"), ("damage", s, "damage"), ("utf8", s, "utf8")):
            x = mine(df); has = len(x) if col is None else x[col].notna().sum()
            if has and not getattr(r, "records_" + what): errs.append(f"{r.source}:{r.project} gives {what} but says it does not")
            if what == "damage" and getattr(r, "records_damage") and x[col].isna().any(): errs.append(f"{r.source}:{r.project} has rows with no damage value")
    if errs: raise ValueError("; ".join(dict.fromkeys(errs)))
    return tables


def plain(df):
    """Categories back to ordinary strings."""
    return df.astype({c: object for c in df if isinstance(df[c].dtype, pd.CategoricalDtype)})


def to_parquet(tables, outdir):
    os.makedirs(outdir, exist_ok=True)
    for name in COLUMNS: tables[name].to_parquet(os.path.join(outdir, f"{name}.parquet"), index=False)


def from_parquet(folder): return {k: pd.read_parquet(os.path.join(folder, f"{k}.parquet")) for k in COLUMNS}
