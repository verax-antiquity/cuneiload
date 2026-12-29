import copy, types
import pandas as pd, pytest
import cuneiload as cl
from cuneiload import cli, legacy, oracc, schema


def broken(t, name, change):
    t = {k: v.copy() for k, v in t.items()}; t[name] = change(t[name]); return t


def test_names_must_say_the_source():
    for bad in ("saao/saa01", "nowhere:x", "oracc:"):
        with pytest.raises(ValueError): cl.load(bad)
    with pytest.raises(TypeError): cl.register(types.ModuleType("half"))


def test_strings_unless_asked(tables):
    w = cl.text.first_lemmas(tables, tables["words"]); assert not any(isinstance(d, pd.CategoricalDtype) for t in tables.values() for d in t.dtypes); (w.form == w.lemma).any(); w.lemma.fillna("")


def test_not_in_cache(tmp_path):
    with pytest.raises(FileNotFoundError): cl.load("oracc:saao/saa01", cache=str(tmp_path), download=False)


@pytest.mark.parametrize("name, change, says", [
    ("words", lambda d: pd.concat([d, d.iloc[[0]]]), "duplicate"), ("words", lambda d: d.assign(damage="broken"), "unknown damage"), ("words", lambda d: d.assign(damage=None), "no damage value"),
    ("words", lambda d: d.iloc[1:], "without a word"), ("texts", lambda d: d.iloc[1:], "without a text"), ("sources", lambda d: d.iloc[1:], "without a source"),
    ("sources", lambda d: d.assign(records_damage=False), "says it does not"), ("signs", lambda d: d.assign(sign_type="odd"), "unknown sign_type"), ("words", lambda d: d.assign(word_ref="same"), "one written word on two rows")])
def test_validate_catches(tables, name, change, says):
    with pytest.raises(ValueError, match=says): schema.validate(broken(tables, name, change))


def test_written_word_with_two_dictionary_words(tables):
    l = tables["lemmas"]; two = l[l.lemma_index == 1]; assert len(two)          # {LU₂}EN.NAM = bēl pīhāti
    r = two.iloc[0]; w = tables["words"]; assert len(w[(w.text_id == r.text_id) & (w.word_index == r.word_index)]) == 1
    old = legacy.tables(tables); d = old["words"]; assert len(d) == len(w) + len(two)
    second = d[d.word_ref.notna() & d.duplicated(["text_id", "word_ref"])]; keyed = set(zip(old["signs"].text_id, old["signs"].word_index)); assert not any(k in keyed for k in zip(second.text_id, second.word_index)); assert len(old["signs"]) == len(tables["signs"])


def test_command_line(cache, tmp_path, capsys):
    assert cli.main(["load", "oracc:saao/saa01", "--cache", cache, "--no-download", "--out", str(tmp_path / "t")]) == 0; assert (tmp_path / "t" / "lemmas.parquet").exists()
    assert cli.main(["sources"]) == 0 and "oracc" in capsys.readouterr().out


def test_version_is_the_same_everywhere():
    import pathlib, re
    assert re.search(r'version = "(.*?)"', (pathlib.Path(__file__).parents[1] / "pyproject.toml").read_text())[1] == cl.__version__
