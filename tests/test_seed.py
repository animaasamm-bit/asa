import ast
from pathlib import Path

source = (Path(__file__).parents[1] / "db.py").read_text(encoding="utf-8")
tree = ast.parse(source)
seed_node = next(n for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "SEED_SERIES" for t in n.targets))
SEED_SERIES = ast.literal_eval(seed_node.value)

def test_seed_catalog_has_29_unique_titles():
    titles = [row[0] for row in SEED_SERIES]
    assert len(titles) == 29
    assert len({title.casefold() for title in titles}) == 29

def test_seed_availability_values_are_valid():
    allowed = {"free", "basic", "premium", "vip", "vvip", "updating"}
    assert all(row[2] in allowed for row in SEED_SERIES)
    assert all(row[2] == "updating" for row in SEED_SERIES if row[0] not in {"Black Dynamite", "The Venture Bros.", "Captain Fall", "Scooby-Doo", "Common Side Effects", "Primal"})
