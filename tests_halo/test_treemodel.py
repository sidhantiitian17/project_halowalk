"""The router build's pure-Python classifier (halo/treemodel.py + halo/model.json) must match the XGBoost path."""
import json, random
from pathlib import Path

import pytest

from halo import classifier, treemodel

ROOT = Path(__file__).resolve().parents[1]
PKL, JSON = ROOT / "halo/model.pkl", ROOT / "halo/model.json"
np = pytest.importorskip("numpy")
pytest.importorskip("xgboost")


@pytest.fixture(scope="module")
def models():
    return classifier.Model(PKL), classifier.Model(JSON)


def _rows(n, nf, seed):
    r = random.Random(seed)
    pick = [lambda: 0.0, lambda: r.uniform(0, 5), lambda: r.uniform(0, 200), lambda: r.uniform(0, 2000),
            lambda: r.uniform(-1, 1), lambda: float("nan")]
    return [[r.choice(pick)() for _ in range(nf)] for _ in range(n)]


@pytest.mark.parametrize("stage,nf", [(1, 18), (2, 30)])
def test_pure_python_matches_xgboost(models, stage, nf):
    ref, lite = models
    for x in _rows(1500, nf, stage):
        c1, p1, a1 = ref._predict(stage, x)
        c2, p2, a2 = lite._predict(stage, x)
        assert c1 == c2
        assert max(abs(u - v) for u, v in zip(a1, a2)) < 1e-6


def test_json_is_current_export_of_pkl(tmp_path):
    from scripts import export_model_json
    out = tmp_path / "m.json"
    export_model_json.main(PKL, out)
    assert json.loads(out.read_text())["sha256"] == json.loads(JSON.read_text())["sha256"]


def test_checksum_rejects_edited_file(tmp_path):
    doc = json.loads(JSON.read_text())
    doc["bundle"]["m1"]["base_score"][0] = 1.0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        treemodel.load(bad)


def test_no_numpy_falls_back_to_json(monkeypatch):
    monkeypatch.setattr(classifier, "_have_numpy", lambda: False)
    m = classifier.Model(PKL)
    assert isinstance(m.b["m1"], treemodel.Booster)


def test_isotonic_interpolates_and_clips():
    iso = treemodel.Isotonic([0.0, 0.5, 1.0], [0.1, 0.3, 0.9])
    assert iso.predict([-1])[0] == 0.1 and iso.predict([2])[0] == 0.9
    assert abs(iso.predict([0.75])[0] - 0.6) < 1e-12
