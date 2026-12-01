"""Interpretable intent scoring, temporal filtering, calibration and abstention (standard library).

    static     regularized multinomial logistic regression over FEATURES
    temporal   HMM forward filter with one relationship variable per target: the previous belief
               is projected through a sticky transition matrix and multiplied by prior-corrected
               classifier scores (p(y|x) / p(y), proportional to the likelihood p(x|y))
    calibrate  temperature scaling fitted on validation data, separately for each variant
    abstain    a decision needs a minimum calibrated probability and margin over the runner-up
"""
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

Vector = List[float]


def softmax(z: Sequence[float]) -> Vector:
    m = max(z)
    e = [math.exp(v - m) for v in z]
    s = sum(e)
    return [v / s for v in e]


def temper(p: Sequence[float], T: float) -> Vector:
    """Temperature scaling of a probability vector (p^(1/T), renormalized)."""
    logs = [math.log(max(v, 1e-12)) / T for v in p]
    return softmax(logs)


@dataclass
class SoftmaxModel:
    classes: List[str]
    features: List[str]
    weights: List[Vector] = field(default_factory=list)   # K x D
    l2: float = 0.01

    def logits(self, x: Sequence[float]) -> Vector:
        return [sum(w * v for w, v in zip(row, x)) for row in self.weights]

    def proba(self, x: Sequence[float], T: float = 1.0) -> Vector:
        return softmax([z / T for z in self.logits(x)])

    def fit(self, X: List[Vector], y: List[int], iters: int = 400, lr: float = 0.5) -> List[float]:
        """Full-batch gradient descent with momentum on mean cross-entropy + L2 (bias excluded)."""
        K, D, n = len(self.classes), len(self.features), len(X)
        self.weights = [[0.0] * D for _ in range(K)]
        vel = [[0.0] * D for _ in range(K)]
        losses = []
        for _ in range(iters):
            grad = [[0.0] * D for _ in range(K)]
            loss = 0.0
            for x, t in zip(X, y):
                p = self.proba(x)
                loss -= math.log(max(p[t], 1e-12))
                for k in range(K):
                    g = p[k] - (1.0 if k == t else 0.0)
                    if g:
                        row = grad[k]
                        for j, v in enumerate(x):
                            if v:
                                row[j] += g * v
            for k in range(K):
                for j in range(D):
                    reg = self.l2 * self.weights[k][j] if j else 0.0
                    vel[k][j] = 0.9 * vel[k][j] - lr * (grad[k][j] / n + reg)
                    self.weights[k][j] += vel[k][j]
            losses.append(loss / n)
        return losses


def fit_temperature(probs: List[Vector], y: List[int], lo: float = 0.05, hi: float = 20.0) -> float:
    """Temperature minimising validation NLL (golden-section search on log T)."""
    def nll(logT):
        T = math.exp(logT)
        return -sum(math.log(max(temper(p, T)[t], 1e-12)) for p, t in zip(probs, y)) / max(len(y), 1)
    a, b = math.log(lo), math.log(hi)
    g = (math.sqrt(5) - 1) / 2
    c, d = b - g * (b - a), a + g * (b - a)
    for _ in range(60):
        if nll(c) < nll(d):
            b = d
        else:
            a = c
        c, d = b - g * (b - a), a + g * (b - a)
    return math.exp((a + b) / 2)


@dataclass
class TemporalFilter:
    """Sticky HMM over relationship hypotheses for one target."""
    prior: Vector
    stay: float = 0.85

    def transition(self) -> List[Vector]:
        K = len(self.prior)
        move = (1.0 - self.stay) / (K - 1) if K > 1 else 0.0
        return [[self.stay if i == j else move for j in range(K)] for i in range(K)]

    def start(self) -> Vector:
        return list(self.prior)

    def step(self, belief: Sequence[float], static_p: Sequence[float]) -> Vector:
        A = self.transition()
        K = len(belief)
        predicted = [sum(belief[i] * A[i][j] for i in range(K)) for j in range(K)]
        scaled = [static_p[j] / max(self.prior[j], 1e-9) for j in range(K)]
        post = [predicted[j] * scaled[j] for j in range(K)]
        s = sum(post)
        return [v / s for v in post] if s > 0 else list(self.prior)

    def run(self, sequence: Sequence[Sequence[float]]) -> List[Vector]:
        out, b = [], self.start()
        for p in sequence:
            b = self.step(b, p)
            out.append(b)
        return out


def decide(p: Sequence[float], min_p: float, min_margin: float) -> Tuple[Optional[int], float, float]:
    """(chosen class index or None to abstain, top probability, margin over the runner-up)."""
    order = sorted(range(len(p)), key=lambda k: -p[k])
    top = p[order[0]]
    margin = top - (p[order[1]] if len(p) > 1 else 0.0)
    if top >= min_p and margin >= min_margin:
        return order[0], top, margin
    return None, top, margin


# ----- metrics -------------------------------------------------------------------------------

def metrics(probs: List[Vector], y: List[int], classes: Sequence[str]) -> Dict:
    K, n = len(classes), len(y)
    pred = [max(range(K), key=lambda k: p[k]) for p in probs]
    acc = sum(a == b for a, b in zip(pred, y)) / n if n else 0.0
    recall, f1 = {}, []
    for k, name in enumerate(classes):
        tp = sum(1 for a, b in zip(pred, y) if a == k and b == k)
        fp = sum(1 for a, b in zip(pred, y) if a == k and b != k)
        fn = sum(1 for a, b in zip(pred, y) if a != k and b == k)
        r = tp / (tp + fn) if tp + fn else 0.0
        pr = tp / (tp + fp) if tp + fp else 0.0
        recall[name] = r
        f1.append(2 * pr * r / (pr + r) if pr + r else 0.0)
    brier = sum(sum((p[k] - (1.0 if k == t else 0.0)) ** 2 for k in range(K)) for p, t in zip(probs, y)) / n
    nll = -sum(math.log(max(p[t], 1e-12)) for p, t in zip(probs, y)) / n
    return {"n": n, "accuracy": acc, "macro_f1": sum(f1) / K, "recall": recall, "brier": brier,
            "nll": nll, "ece": ece(probs, y)}


def ece(probs: List[Vector], y: List[int], bins: int = 10) -> float:
    total, n = 0.0, len(y)
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, p in enumerate(probs) if lo < max(p) <= hi or (b == 0 and max(p) == 0)]
        if not idx:
            continue
        conf = sum(max(probs[i]) for i in idx) / len(idx)
        acc = sum(1 for i in idx if max(range(len(probs[i])), key=lambda k: probs[i][k]) == y[i]) / len(idx)
        total += len(idx) / n * abs(conf - acc)
    return total


def risk_coverage(probs: List[Vector], y: List[int], points: int = 11) -> List[Dict]:
    """Selective risk when keeping the most confident fraction of decisions."""
    order = sorted(range(len(y)), key=lambda i: -max(probs[i]))
    out = []
    for q in range(1, points + 1):
        keep = order[:max(1, round(len(order) * q / points))]
        err = sum(1 for i in keep if max(range(len(probs[i])), key=lambda k: probs[i][k]) != y[i])
        out.append({"coverage": len(keep) / len(order), "risk": err / len(keep)})
    return out


def selective(probs: List[Vector], y: List[int], min_p: float, min_margin: float) -> Dict:
    kept = [(i, decide(p, min_p, min_margin)[0]) for i, p in enumerate(probs)]
    kept = [(i, k) for i, k in kept if k is not None]
    errors = sum(1 for i, k in kept if k != y[i])
    return {"coverage": len(kept) / len(y) if y else 0.0, "risk": errors / len(kept) if kept else 0.0,
            "kept": len(kept), "n": len(y)}
