"""Train and evaluate the intent models; write a versioned artifact and an evaluation report.

Protocol (plan, "Keep evaluation independent"):
  - split by participant (train / validation / test), so a learner never spans splits
  - hold out one design family entirely as an unfamiliar task
  - fit the static model on train; fit temperatures, the HMM stay probability and the abstention
    gate on validation only; report test and unfamiliar results once
  - compare static and temporal variants on identical action prefixes
  - report the identifiability slice (observationally ambiguous checkpoints) separately
"""
import json
import random
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from . import model as M
from .features import FEATURES, vector
from .synth import CLASSES, UNFAMILIAR, Session, generate

ARTIFACT_VERSION = "intent-0.1.0-synthetic"
TARGET_RISK = 0.05
DEFAULT_ARTIFACT = Path(__file__).with_name("models") / "intent_model.json"


def split(sessions: List[Session], seed: int = 11) -> Dict[str, List[Session]]:
    familiar = [s for s in sessions if s.family != UNFAMILIAR]
    participants = sorted({s.participant for s in familiar})
    rng = random.Random(seed)
    rng.shuffle(participants)
    n = len(participants)
    train_p = set(participants[:int(0.6 * n)])
    val_p = set(participants[int(0.6 * n):int(0.8 * n)])
    return {"train": [s for s in familiar if s.participant in train_p],
            "validation": [s for s in familiar if s.participant in val_p],
            "test": [s for s in familiar if s.participant not in train_p | val_p],
            "unfamiliar": [s for s in sessions if s.family == UNFAMILIAR]}


def flat(sessions: Sequence[Session]) -> Tuple[List[List[float]], List[int], List[bool]]:
    X, y, amb = [], [], []
    for s in sessions:
        for c in s.checkpoints:
            X.append(vector(c.features))
            y.append(CLASSES.index(c.label))
            amb.append(c.ambiguous)
    return X, y, amb


def static_probs(m: M.SoftmaxModel, sessions, T: float = 1.0) -> List[List[float]]:
    return [m.proba(vector(c.features), T) for s in sessions for c in s.checkpoints]


def temporal_probs(m: M.SoftmaxModel, f: M.TemporalFilter, sessions, T: float = 1.0) -> List[List[float]]:
    out = []
    for s in sessions:
        seq = [m.proba(vector(c.features)) for c in s.checkpoints]
        out += [M.temper(b, T) for b in f.run(seq)]
    return out


def choose_gate(probs, y, target_risk: float = TARGET_RISK) -> Dict:
    """Largest validation coverage whose selective risk stays within the target."""
    best = {"min_p": 0.99, "min_margin": 0.9, "coverage": 0.0, "risk": 0.0}
    for min_p in [0.4 + 0.05 * i for i in range(12)]:
        for min_margin in [0.05 * i for i in range(12)]:
            sel = M.selective(probs, y, min_p, min_margin)
            if sel["kept"] and sel["risk"] <= target_risk and sel["coverage"] > best["coverage"]:
                best = {"min_p": round(min_p, 3), "min_margin": round(min_margin, 3),
                        "coverage": sel["coverage"], "risk": sel["risk"]}
    return best


def evaluate_variant(probs, y, amb, gate) -> Dict:
    report = M.metrics(probs, y, CLASSES)
    report["selective"] = M.selective(probs, y, gate["min_p"], gate["min_margin"])
    report["risk_coverage"] = M.risk_coverage(probs, y)
    amb_idx = [i for i, a in enumerate(amb) if a]
    if amb_idx:
        abstained = sum(1 for i in amb_idx if M.decide(probs[i], gate["min_p"], gate["min_margin"])[0] is None)
        report["identifiability_slice"] = {"n": len(amb_idx), "abstention_rate": abstained / len(amb_idx),
                                           "mean_top_p": sum(max(probs[i]) for i in amb_idx) / len(amb_idx)}
    return report


def train(n_participants: int = 60, sessions_per_participant: int = 10, seed: int = 7,
          iters: int = 300) -> Dict:
    t0 = time.time()
    sessions = generate(n_participants, sessions_per_participant, seed)
    parts = split(sessions)
    Xtr, ytr, _ = flat(parts["train"])
    priors = [ytr.count(k) / len(ytr) for k in range(len(CLASSES))]
    model = M.SoftmaxModel(list(CLASSES), list(FEATURES), l2=0.01)
    losses = model.fit(Xtr, ytr, iters=iters)

    _, yv, _ = flat(parts["validation"])
    T_static = M.fit_temperature(static_probs(model, parts["validation"]), yv)
    best_stay, best_nll, T_temporal = 0.85, float("inf"), 1.0
    for stay in (0.6, 0.7, 0.8, 0.85, 0.9, 0.95):
        f = M.TemporalFilter(priors, stay)
        raw = temporal_probs(model, f, parts["validation"])
        T = M.fit_temperature(raw, yv)
        nll = M.metrics([M.temper(p, T) for p in raw], yv, CLASSES)["nll"]
        if nll < best_nll:
            best_stay, best_nll, T_temporal = stay, nll, T
    filt = M.TemporalFilter(priors, best_stay)
    gates = {"static": choose_gate(static_probs(model, parts["validation"], T_static), yv),
             "temporal": choose_gate(temporal_probs(model, filt, parts["validation"], T_temporal), yv)}

    evaluation = {}
    for name in ("test", "unfamiliar"):
        _, y, amb = flat(parts[name])
        evaluation[name] = {
            "static": evaluate_variant(static_probs(model, parts[name], T_static), y, amb, gates["static"]),
            "temporal": evaluate_variant(temporal_probs(model, filt, parts[name], T_temporal), y, amb,
                                         gates["temporal"]),
            "uncalibrated_static_ece": M.ece(static_probs(model, parts[name]), y)}
    return {
        "version": ARTIFACT_VERSION,
        "data": "synthetic (apex.brain.intent.synth); NOT evidence about real learners",
        "classes": list(CLASSES), "features": list(FEATURES), "weights": model.weights,
        "l2": model.l2, "prior": priors,
        "static": {"temperature": T_static, "gate": gates["static"]},
        "temporal": {"stay": best_stay, "temperature": T_temporal, "gate": gates["temporal"]},
        "target_risk": TARGET_RISK,
        "splits": {k: {"sessions": len(v), "checkpoints": sum(len(s.checkpoints) for s in v),
                       "participants": len({s.participant for s in v})} for k, v in parts.items()},
        "generator": {"participants": n_participants, "sessions_per_participant": sessions_per_participant,
                      "seed": seed, "unfamiliar_family": UNFAMILIAR},
        "training": {"iterations": iters, "final_loss": losses[-1] if losses else None,
                     "seconds": round(time.time() - t0, 2)},
        "evaluation": evaluation,
    }


def save(artifact: Dict, path=DEFAULT_ARTIFACT) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artifact, indent=1) + "\n")
    return path


def summary(artifact: Dict) -> str:
    lines = ["%s (%s)" % (artifact["version"], artifact["data"]), ""]
    for split_name, variants in artifact["evaluation"].items():
        lines.append("%s split:" % split_name)
        for v in ("static", "temporal"):
            r = variants[v]
            sel = r["selective"]
            line = ("  %-8s acc %.3f  macroF1 %.3f  NLL %.3f  Brier %.3f  ECE %.3f  | gate coverage %.2f risk %.3f"
                    % (v, r["accuracy"], r["macro_f1"], r["nll"], r["brier"], r["ece"], sel["coverage"], sel["risk"]))
            if "identifiability_slice" in r:
                sl = r["identifiability_slice"]
                line += "  | ambiguous n=%d abstain %.2f" % (sl["n"], sl["abstention_rate"])
            lines.append(line)
    lines.append("")
    lines.append("weights (centred / fixed-left / free):")
    for j, name in enumerate(artifact["features"]):
        lines.append("  %-20s %s" % (name, "  ".join("%+6.2f" % artifact["weights"][k][j]
                                                    for k in range(len(artifact["classes"])))))
    return "\n".join(lines)
