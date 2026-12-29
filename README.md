# cuneiload

Loads cuneiform texts into one set of tables (pandas DataFrames, also written as Parquet), whatever the source. This version reads [Oracc](https://oracc.museum.upenn.edu). CDLI is next.

| table | one row per | main columns |
|---|---|---|
| `texts` | text | designation, period, genre, provenience, ruler, sender, recipient, cdli_id, raw (everything else the source says) |
| `words` | **written** word | line_ref, form (transliteration), language, damage |
| `lemmas` | dictionary word | lemma, guideword, pos, sense, norm (normalised Akkadian) |
| `signs` | sign | sign_value, sign_type, damage, flags, utf8 (the cuneiform character) |
| `sources` | source and project | snapshot (build date), licence, and what the source does and does not record |

**An empty cell means the source gives nothing there.** `sources.records_damage`, `records_lemmas` and so on say whether it could have. The full rules are in `schema.py`, and every load is checked against them.

## Install
```bash
pip install .
```

## Use
```python
import cuneiload as cl

cl.available("oracc")                                   # what can be loaded
t = cl.load("oracc:rinap/rinap4", "oracc:saao/saa01")   # downloads once, then reads from the cache
t["words"].head()

cl.text.plain_text(t, "P224395")                        # transliteration, one line per tablet line
cl.text.plain_text(t, "P224395", field="norm")          # normalised Akkadian ("lemma" for dictionary forms)
cl.text.to_conllu(t, "words.conllu")                    # CoNLL-U, one sentence per tablet line
cl.oracc.glossary("saao/saa01")                         # headwords and every spelling, with counts
cl.versions(t)                                          # what was loaded and when it was built, to cite
```

Command line:
```bash
cuneiload sources
cuneiload list oracc
cuneiload load oracc:rinap/rinap4 oracc:saao/saa01 --out tables/
```

Downloads are cached in `data/` (set `CUNEILOAD_CACHE` or `--cache` to change this). If a download is blocked, put the file in the cache yourself and pass `--no-download` (`download=False` in Python).

## Adding a source
Write a module with the functions listed at the top of `api.py`, call `cl.register(module)`, and add one item to `ITEMS` in `tests/test_every_source.py`. A source may leave tables empty, as long as it says so in `sources`.

## Coming from 1.0
`cl.legacy.tables(t)` gives the three old tables. In them a written word holding two dictionary words has two rows, and the second looks like a separate word. Counting neighbours in that form gives wrong answers.

## What the Oracc source decides for you
Use **sub-project** names (`rinap/rinap4`, `saao/saa01`): umbrella projects can have empty texts.

- **Sign types** come from Oracc's own markup of each word (its `gdl` node), not from capital letters. Broken signs (`x`) are `unknown`.
- **Damage:** `missing` = restored by the editor (square brackets); `damaged` = partly preserved (half brackets). A word takes its worst sign.
- **Sign flags:** `?` queried, `*` collated, `!` emended.
- **One written word with two lemmas** (e.g. `{LU₂}EN.NAM` = *bēl pīhāti* "governor") is one row in `words` and two in `lemmas`.
- **Tablets in more than one project** are kept once: the first project in your list that has words for the tablet wins. Pass `options={"oracc": {"keep_shared": True}}` to `load` to keep every copy.
- **SAAo letters edited in two volumes:** the later edition is kept, and the earlier one has `texts.superseded_by` set (the option `keep_superseded` keeps both).
- **Catalogue-only projects** (texts listed with no edition) give `texts` rows with `has_edition = False` and no words.
- Ambiguous lemmatisations: the first choice is kept.

## Not included
- **Translations.** They are not in Oracc's JSON downloads, and their licence is unclear (the data files say CC0, while the web pages say CC BY-SA 3.0).
- **Other sources** (CDLI, eBL): to be added one version at a time.

## Code licence
Apache License 2.0 (see `LICENSE`). The three test texts in `tests/fixtures/` are Oracc editions under CC BY-SA 3.0 (see `tests/fixtures/README.md`).

## Data licence
Oracc project data is published by each project. Check `licence` in the `sources` table, and cite the project and its build date (`cl.versions(t)`).
