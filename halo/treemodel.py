"""Pure-Python evaluator for the exported classifier (halo/model.json): no numpy, xgboost or scikit-learn.

Used on small routers (OpenWrt) where those libraries do not exist. `scripts/export_model_json.py` writes the
JSON from halo/model.pkl; tests_halo/test_treemodel.py checks it against the XGBoost path row by row.
XGBoost compares features and sums leaves in float32, so both are rounded to float32 here as well.
"""
import bisect, hashlib, json, math, struct

_F = struct.Struct("<f")


def f32(x):
    return _F.unpack(_F.pack(x))[0]


def _compile(node):
    """dump node -> flat tuple tree: leaf -> float, split -> (feature, threshold, yes, no, missing)"""
    if "leaf" in node:
        return f32(node["leaf"])
    kids = {c["nodeid"]: _compile(c) for c in node["children"]}
    return (int(node["split"][1:]), f32(node["split_condition"]), kids[node["yes"]], kids[node["no"]], kids[node["missing"]])


def _leaf(t, x):
    while type(t) is tuple:
        v = x[t[0]]
        if v != v:  # NaN -> missing branch
            t = t[4]
        else:
            t = t[2] if v < t[1] else t[3]
    return t


class Booster:
    def __init__(self, spec):
        self.k = spec["num_class"]
        self.base = [f32(b) for b in spec["base_score"]]
        self.trees = [_compile(t) for t in spec["trees"]]

    def predict_proba(self, x):
        x = [f32(float(v)) if v is not None else float("nan") for v in x]
        m = list(self.base)
        for i, t in enumerate(self.trees):
            j = i % self.k
            m[j] = f32(m[j] + _leaf(t, x))
        top = max(m)
        e = [math.exp(v - top) for v in m]
        s = sum(e)
        return [v / s for v in e]


class Isotonic:
    """sklearn IsotonicRegression(out_of_bounds='clip') from its threshold arrays"""

    def __init__(self, xs, ys):
        self.xs, self.ys = xs, ys

    def predict(self, v):
        xs, ys = self.xs, self.ys
        x = v[0]
        if x <= xs[0]:
            return [ys[0]]
        if x >= xs[-1]:
            return [ys[-1]]
        i = bisect.bisect_right(xs, x)
        x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
        return [y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)]


def load(path):
    """model.json -> bundle dict shaped like model.pkl (m1/m2 boosters, cal1/cal2), sha256-checked"""
    with open(path, "rb") as f:
        raw = f.read()
    doc = json.loads(raw)
    body = json.dumps(doc["bundle"], sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(body).hexdigest() != doc["sha256"]:
        raise ValueError("model.json checksum mismatch")
    b = dict(doc["bundle"])
    for s in (1, 2):
        b["m%d" % s] = Booster(b["m%d" % s])
        cal = dict(b["cal%d" % s])
        if cal["kind"] != "temperature":
            cal["iso"] = [Isotonic(i["x"], i["y"]) for i in cal["iso"]]
        b["cal%d" % s] = cal
    return b
