# cuneiload

Loads cuneiform texts into one set of tables (pandas DataFrames, also written as Parquet), whatever the source. This version reads [Oracc](https://oracc.museum.upenn.edu) (expert editions with dictionary words) and [CDLI](https://cdli.earth) (about 135,000 transliterations, all periods, no dictionary words).

| table | one row per | main columns |
|---|---|---|
| `texts` | text | designation, period, genre, provenience, ruler, sender, recipient, cdli_id, raw (everything else the source says) |
| `words` | **written** word | line_ref, form (transliteration), language, damage |
| `lemmas` | dictionary word | lemma, guideword, pos, sense, norm (normalised Akkadian) |
| `signs` | sign | sign_value, sign_type, damage, flags, utf8 (the cuneiform character) |
| `sources` | source and project | snapshot (build date), licence, and what the source does and does not record |

**An empty cell means the source gives nothing there.** `sources.records_damage`, `records_lemmas` and so on say whether it could have. The full rules are in `schema.py`, and every source is checked against them when it is read.

## Install
```bash
pip install cuneiload
```
Python 3.11 or newer, with pandas 3.

## Use
```python
import cuneiload as cl

cl.available("oracc")                                   # what can be loaded
c = cl.load("cdli:P270838", "cdli:akk")                 # tablets by number, or all transliterations marked as Akkadian
t = cl.load("oracc:rinap/rinap4", "oracc:saao/saa01")   # downloads once, then reads from the cache
t["words"].head()

cl.text.plain_text(t, "P224395")                        # transliteration, one line per tablet line
cl.text.plain_text(t, "P224395", field="norm")          # normalised Akkadian ("lemma" for dictionary forms)
cl.text.to_conllu(t, "words.conllu")                    # CoNLL-U, one sentence per tablet line
cl.oracc.glossary("saao/saa01")                         # headwords and every spelling, with counts
cl.versions(t)                                          # what was loaded and when it was built, to cite
```

## Big loads
The first time you load something, it is read from the raw files and a compact copy is saved in `<cache>/store`. For CDLI this takes about 3 minutes and 1.6 GB of memory, once. After that only what you ask for is read:

```python
cl.load("cdli:all", where={"period": "Old Babylonian", "genre": ["Letter", "Legal"]})   # columns of texts that begin so, whatever the capitals
cl.load("cdli:all", compact=True, raw=False)    # the smallest whole load: no original text, repetition stored once
for t in cl.batches("cdli:all", texts=2000):    # whole texts, a batch at a time
    ...
```

| CDLI, after the first time | time | highest memory | the tables themselves |
|---|---|---|---|
| everything (353,000 texts, 6.8 million words) | 5 s | 4.5 GB | 2.5 GB |
| everything, `compact=True` | 14 s | 2.9 GB | 0.9 GB |
| everything, `compact=True, raw=False` | 13 s | 2.6 GB | 0.5 GB |
| everything, in batches | 14 s | 0.7 GB | |

**`compact=True`** makes repetitive columns pandas *categories*. Use it for big loads, with care: two such columns cannot be compared with each other, a value not in the list cannot be filled in or assigned, and `value_counts()` after filtering also lists what is no longer there. `df.col.astype(str)` gives strings back.

A copy is made again when its raw files or the code change. Whenever one is made, older copies of the same item that have not been opened for a day are cleared, so do not keep a `batches()` loop open for longer than that while other programs use the same cache. If the cache cannot be written to, everything is read into memory each time, with a warning.

To leave out words, filter `t["words"]`: the lines stay right, because a line is the words with the same `word_index - position` (labels can repeat).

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

## What the CDLI source decides for you
- **Where it comes from:** CDLI's bulk copy on GitHub (240 MB, downloaded once). Its README gives August 2022 as the last update. CDLI's site asks programs not to fetch its text files one by one, and this package does not.
- **Notation** is turned into Oracc's, so one search works on both: `sz` is `š`, `e2` is `e₂`, `_lugal_` is `LUGAL`, `{disz}` before a name is `{m}`. The original lines are in `texts.raw`.
- **More flags:** `<` supplied by the editor, `<<` to be deleted, `(` a sign that may not be there, `...` a break of unknown length.
- **`cdli:akk`** means marked `akk` in the transliteration. The catalogue also calls some 72,000 other tablets Akkadian, nearly all without a transliteration: `cl.load("cdli:all", where={"language": "Akkadian"})`. The two do not always agree.
- **Sumerian:** word-signs are not marked, so nearly all signs are `syllabic`. In some Sumerian texts CDLI's underscores mean Akkadian words instead; these come out as word-signs.
- **Mistakes in the source:** about 4,100 lines have an unpaired `_`, so which words are word-signs is a guess there. `cl.cdli.not_understood()` lists them, and the 126 lines that could not be read.
- **About 50 tablet numbers occur twice** in the file. The copy with most words is kept, and `not_understood()` lists them.
- **`cdli:all` also has about 218,000 tablets known only from the catalogue** (`has_edition` is False).
- The same tablet in Oracc and CDLI is two editions and often reads differently. Both are kept. Link them by `texts.cdli_id`.

## Not included
- **Translations.** They are not in Oracc's JSON downloads, and their licence is unclear (the data files say CC0, while the web pages say CC BY-SA 3.0).
- **Other sources** (eBL, Hittite): to be added one version at a time.

## How far it has been checked
- On the 67 Oracc projects we use (19,589 texts), the tables were compared cell by cell with those of an earlier loader, and match.
- The CDLI reader was compared with Oracc on 200 tablets that are in both: 86% of signs match. Part of the rest is real difference between the editions.
- Claude (Anthropic) wrote the code and this page under the author's direction, and separate Claude sessions tried to break it. No Assyriologist has reviewed it.

## Cite
C. J. Tyrie, Verax Antiquity. *cuneiload*. https://doi.org/10.5281/zenodo.25745147 (all versions). Please also cite the Oracc projects or CDLI.

## Code licence
Apache License 2.0 (see `LICENSE`). The test texts in `tests/fixtures/` are three Oracc editions under CC BY-SA 3.0 and three CDLI tablets with their catalogue rows (see `tests/fixtures/README.md`).

## Data licence
CDLI: "may be freely copied, aggregated and re-used according to common and fair academic practice"; mention CDLI and https://cdli.earth.

Oracc project data is published by each project. Check `licence` in the `sources` table, and cite the project and its build date (`cl.versions(t)`).
