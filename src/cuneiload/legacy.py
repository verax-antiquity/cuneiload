"""The three tables of cuneiload 1.0, rebuilt from the 2.0 tables, for work begun with them.
There a written word holding two dictionary words had two rows, with all its signs on the first. **Do not count neighbours or
undamaged words in that form** without joining such rows: the second row looks like a separate word."""
import pandas as pd
from .schema import KEY, plain

TEXTS = ["source", "project", "text_id", "designation", "language", "period", "genre", "subgenre", "provenience", "ruler", "date_of_origin", "sender", "recipient", "snapshot", "has_edition", "superseded_by", "raw"]
WORDS = ["source", "project", "text_id", "word_index", "word_ref", "line_ref", "position", "form", "lemma", "guideword", "pos", "sense", "norm", "language", "damage"]
SIGNS = ["source", "project", "text_id", "word_index", "sign_index", "sign_value", "sign_type", "damage", "flags", "utf8"]


def tables(t):
    t = {k: plain(v) for k, v in t.items()}
    on = KEY + ["word_index"]; w, l = t["words"], t["lemmas"].rename(columns={"language": "lemma_language"}); first = l.lemma_index == 0
    a = w.merge(l[first].drop(columns="lemma_index"), on=on, how="left").assign(lemma_index=0); b = w.merge(l[~first], on=on)
    x = pd.concat([a, b]); x["language"] = x.lemma_language.where(x.lemma_index > 0, x.language); x = x.reset_index(drop=True)
    order = w[on].assign(_n=range(len(w))); x = x.merge(order, on=on).sort_values(["_n", "lemma_index"], kind="stable").reset_index(drop=True); x["new"] = x.groupby(KEY, sort=False).cumcount()
    s = t["signs"].merge(x.loc[x.lemma_index == 0, on + ["new"]], on=on); s["word_index"] = s["new"]; x["word_index"] = x["new"]
    texts = t["texts"].merge(t["sources"][["source", "project", "snapshot"]], on=["source", "project"], how="left")
    return {"texts": texts[TEXTS], "words": x[WORDS], "signs": s[SIGNS]}
