"""Plain-text views of loaded tables, and export to CoNLL-U."""
import pandas as pd

from .schema import KEY, plain

FIELDS = {"form": "form", "lemma": "lemma", "norm": "norm"}


def line_of(words):
    """A number for each word's line, the same whichever words have been filtered out: where its line began in the text."""
    return words.word_index - words.position


def first_lemmas(tables, words):
    """Written words with their first dictionary word beside them (columns lemma, guideword, pos, norm)."""
    l = tables["lemmas"]; l = l[(l.lemma_index == 0) & l.text_id.isin(set(words.text_id))]
    return plain(words).merge(plain(l[KEY + ["word_index", "lemma", "guideword", "pos", "norm"]]), on=KEY + ["word_index"], how="left")


def lines(tables, text_id, field="form", missing="_", project=None, source=None):
    """One text as [(line_label, 'word word ...')], in the editors' order.
    field: 'form' (transliteration), 'lemma' (dictionary forms) or 'norm' (normalised Akkadian).
    If the text was loaded from several projects or sources, name one; else the first is used."""
    w = tables["words"]; w = w[w.text_id == text_id]
    for col, want in (("source", source), ("project", project)):
        if len(w): w = w[w[col] == (want or w[col].iloc[0])]
    w = first_lemmas(tables, w).sort_values("word_index"); out = []
    for _, g in w.groupby(line_of(w), sort=False): lab = g.line_ref.iloc[0]; out.append((lab, " ".join(x if isinstance(x, str) and x else missing for x in g[FIELDS[field]])))
    return out


def plain_text(tables, text_id, field="form", missing="_", project=None, source=None):
    """One text as a string, one line per tablet line."""
    return "\n".join(s for _, s in lines(tables, text_id, field, missing, project, source))


def to_conllu(tables, path, text_ids=None):
    """Write words as CoNLL-U, one sentence per tablet line (Akkadian has no punctuation, so lines are the
    only units the data gives). FORM = transliteration, LEMMA = dictionary form, XPOS = Oracc's part of
    speech; UPOS, syntax and features are left empty ('_'). MISC holds guideword, normalisation and damage."""
    w = tables["words"]
    if text_ids is not None: w = w[w.text_id.isin(set(text_ids))]
    w = first_lemmas(tables, w).sort_values(KEY + ["word_index"])
    multi = w[KEY].drop_duplicates().duplicated("text_id").any()   # copies from several projects or sources
    clean = lambda x: "_" if not isinstance(x, str) or not x else x.replace(" ", "_")
    with open(path, "w", encoding="utf-8") as f:
        times = {}
        for (src, proj, tid, _), g in w.groupby(KEY + [line_of(w)], sort=False):       # by line, not by label: some texts use a label twice
            lab = g.line_ref.iloc[0]; k = (src, proj, tid, lab if isinstance(lab, str) else None); times[k] = n = times.get(k, 0) + 1
            pre = f"{src}:" + proj.replace("/", "-") + ":" if multi else ""
            again = f"#{n}" if n > 1 else ""; f.write(f"# sent_id = {pre}{tid}.{clean(lab)}{again}\n")
            for i, r in enumerate(g.itertuples(), 1):
                misc = "|".join(f"{k}={clean(v)}" for k, v in (("Gw", r.guideword), ("Norm", r.norm), ("Damage", r.damage))
                                if isinstance(v, str) and v)
                f.write("\t".join([str(i), clean(r.form), clean(r.lemma), "_", clean(r.pos), "_", "_", "_", "_",
                                   misc or "_"]) + "\n")
            f.write("\n")
    return path
