"""Export halo/model.pkl (XGBoost + calibration) to halo/model.json for the pure-Python evaluator (halo/treemodel.py).

Run on a development machine that has xgboost and scikit-learn:  python scripts/export_model_json.py
"""
import hashlib, json, pickle, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = {"m1", "m2", "cal1", "cal2"}


def booster(m):
    bst = m.get_booster()
    cfg = json.loads(bst.save_config())["learner"]["learner_model_param"]
    base = json.loads(cfg["base_score"]) if cfg["base_score"].startswith("[") else [float(cfg["base_score"])]
    k = int(cfg["num_class"])
    if len(base) == 1:
        base = base * k
    return {"num_class": k, "base_score": base, "trees": [json.loads(t) for t in bst.get_dump(dump_format="json")]}


def calib(c):
    if c["kind"] == "temperature":
        return {"kind": "temperature", "T": float(c["T"])}
    return {"kind": c["kind"], "iso": [{"x": [float(v) for v in i.X_thresholds_], "y": [float(v) for v in i.y_thresholds_]}
                                       for i in c["iso"]]}


def main(src=ROOT / "halo/model.pkl", dst=ROOT / "halo/model.json"):
    b = pickle.load(open(src, "rb"))
    out = {k: v for k, v in b.items() if k not in SKIP}
    for s in (1, 2):
        out["m%d" % s] = booster(b["m%d" % s])
        out["cal%d" % s] = calib(b["cal%d" % s])
    out = json.loads(json.dumps(out, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
    body = json.dumps(out, sort_keys=True, separators=(",", ":")).encode()
    Path(dst).write_text(json.dumps({"sha256": hashlib.sha256(body).hexdigest(), "bundle": out}, sort_keys=True,
                                    separators=(",", ":")))
    print("wrote", dst, len(body), "bytes")


if __name__ == "__main__":
    main(*sys.argv[1:])
