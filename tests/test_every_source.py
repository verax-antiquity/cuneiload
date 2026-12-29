"""What every source must do. Add a line to ITEMS for a new source."""
import pytest
import cuneiload as cl
from cuneiload import schema

s_of = lambda item: cl.SOURCES[item.split(":")[0]]
ITEMS = ["oracc:saao/saa01", "oracc:rinap/rinap4", "cdli:P270838", "cdli:all", "toy:one"]


@pytest.mark.parametrize("item", ITEMS)
def test_contract(item, cache, with_toy, tmp_path):
    t = cl.load(item, cache=cache, download=False); assert set(t) == set(schema.COLUMNS); schema.validate(t)
    s = t["sources"].iloc[0]; tid = t["words"].text_id.iloc[0]; assert len(cl.versions(t)) == 1 and item.split(":")[1] in s_of(item).cached(cache)
    assert len(t["lemmas"]) > 0 if s.records_lemmas else len(t["lemmas"]) == 0
    assert t["words"].damage.notna().all() if s.records_damage else t["words"].damage.isna().all()
    assert cl.text.plain_text(t, tid); p = cl.text.to_conllu(t, tmp_path / "x"); rows = [l for l in open(p, encoding="utf-8") if l.strip() and l[0] != "#"]; assert len(rows) == len(t["words"])
    schema.to_parquet(t, tmp_path / "t"); schema.validate(schema.from_parquet(tmp_path / "t"))


def test_same_tablet_from_two_sources_is_kept_twice(cache, with_toy):
    t = cl.load("oracc:saao/saa01", "toy:one", cache=cache, download=False); x = t["texts"][t["texts"].cdli_id == "P313523"]; assert sorted(x.source) == ["oracc", "toy"]
    assert cl.text.plain_text(t, "P313523", source="toy") == "a-na LUGAL" != cl.text.plain_text(t, "P313523", source="oracc")
