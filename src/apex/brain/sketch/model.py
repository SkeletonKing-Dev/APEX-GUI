"""Numeric model of a supported sketch: variables, constraint equations and a damped solver.

The model follows FreeCAD Sketcher semantics for the constraint subset it supports. It is used
by the analytic probe backend to reproduce a counterfactual edit on a detached copy, and to tell
whether a coordinate is determined by the constraints (rank test on the Jacobian). Results are
cross-checked against FreeCAD itself by the FreeCAD probe backend.
"""
import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..contracts import AXIS_H, AXIS_V, ORIGIN, Constraint, Geometry, Ref, SketchSnapshot
from . import expressions, linalg

Point = Tuple[float, float]
_VARS = {"line": ("x1", "y1", "x2", "y2"), "circle": ("cx", "cy", "r"),
         "arc": ("cx", "cy", "r", "a0", "a1"), "point": ("x", "y")}

RESIDUAL_TOL = 1e-7  # mm


class UnsupportedSketch(Exception):
    def __init__(self, reasons: List[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


@dataclass
class Equation:
    constraint: str
    fn: Callable[[Sequence[float]], List[float]]


@dataclass
class SolveResult:
    x: List[float]
    residual: float
    converged: bool
    iterations: int
    constraint_residuals: Dict[str, float] = field(default_factory=dict)


def _initial(g: Geometry) -> List[float]:
    p = g.params
    if g.kind == "line":
        return [p["start"][0], p["start"][1], p["end"][0], p["end"][1]]
    if g.kind == "circle":
        return [p["center"][0], p["center"][1], p["radius"]]
    if g.kind == "arc":
        return [p["center"][0], p["center"][1], p["radius"], p["start_angle"], p["end_angle"]]
    if g.kind == "point":
        return [p["at"][0], p["at"][1]]
    return []


class SketchModel:
    """Build with a snapshot and optional datum overrides {constraint key: new value}."""

    def __init__(self, snapshot: SketchSnapshot, overrides: Optional[Dict[str, float]] = None):
        self.snapshot = snapshot
        self.overrides = dict(overrides or {})
        self.geometry: Dict[str, Geometry] = snapshot.geometry_by_key()
        self.constraints: Dict[str, Constraint] = snapshot.constraint_by_key()
        self.index: Dict[Tuple[str, str], int] = {}
        self.x0: List[float] = []
        self.constants: Dict[str, Geometry] = {}
        for g in snapshot.geometry:
            if g.key.startswith("ext"):
                self.constants[g.key] = g
                continue
            for name, value in zip(_VARS.get(g.kind, ()), _initial(g)):
                self.index[(g.key, name)] = len(self.x0)
                self.x0.append(float(value))
        self.scale = max(1.0, self._extent())
        self.values = self._resolve_values()
        self.reasons: List[str] = []
        self.equations: List[Equation] = []
        for c in snapshot.constraints:
            if not (c.driving and c.active):
                continue
            try:
                eq = self._equation(c)
            except UnsupportedSketch as exc:
                self.reasons.extend(exc.reasons)
                continue
            if eq is not None:
                self.equations.append(eq)

    # ----- values and expressions -------------------------------------------------------

    def _resolve_values(self) -> Dict[str, Optional[float]]:
        by_name = {c.name: c.key for c in self.snapshot.constraints if c.name}
        values: Dict[str, Optional[float]] = {}
        visiting = set()

        def key_of(ref: str) -> str:
            if ref.startswith("#"):
                key = "c" + ref[1:]
            else:
                key = by_name.get(ref, "")
            if key not in self.constraints:
                raise expressions.ExpressionError("unknown constraint %r" % ref)
            return key

        def value(key: str) -> Optional[float]:
            if key in values:
                return values[key]
            if key in visiting:
                raise expressions.ExpressionError("circular expression at %s" % key)
            c = self.constraints[key]
            if key in self.overrides:
                v = float(self.overrides[key])
            elif c.expression:
                visiting.add(key)
                v = expressions.evaluate(c.expression, lambda ref: _need(value(key_of(ref)), ref))
                visiting.discard(key)
            else:
                v = c.value
            values[key] = v
            return v

        out = {}
        for key in self.constraints:
            try:
                out[key] = value(key)
            except expressions.ExpressionError as exc:
                raise UnsupportedSketch(["expression on %s: %s" % (key, exc)]) from exc
        return out

    def depends_on(self, key: str) -> List[str]:
        """Constraint keys whose value is computed from the given constraint through expressions."""
        out = []
        for c in self.snapshot.constraints:
            if not c.expression:
                continue
            try:
                refs = expressions.references(c.expression)
            except expressions.ExpressionError:
                continue
            target = self.constraints[key]
            if (target.name and target.name in refs) or ("#" + key[1:]) in refs:
                out.append(c.key)
        return out

    # ----- geometry accessors ------------------------------------------------------------

    def _extent(self) -> float:
        xs = [v for (k, n), i in self.index.items() for v in [self.x0[i]] if n in ("x1", "x2", "cx", "x")]
        ys = [v for (k, n), i in self.index.items() for v in [self.x0[i]] if n in ("y1", "y2", "cy", "y")]
        if not xs:
            return 1.0
        return max(max(xs) - min(xs), max(ys) - min(ys))

    def var(self, geometry: str, name: str) -> int:
        try:
            return self.index[(geometry, name)]
        except KeyError:
            raise UnsupportedSketch(["no variable %s.%s" % (geometry, name)]) from None

    def point(self, x: Sequence[float], ref: Ref) -> Point:
        g = ref.geometry
        if g == ORIGIN or (g in (AXIS_H, AXIS_V) and ref.role != "edge"):
            return 0.0, 0.0
        if g in self.constants:
            p = self.constants[g].point(ref.role)
            if p is None:
                raise UnsupportedSketch(["external %s has no %s" % (g, ref.role)])
            return p
        geo = self.geometry.get(g)
        if geo is None:
            raise UnsupportedSketch(["unknown geometry %s" % g])
        role = ref.role
        if geo.kind == "line":
            i = self.var(g, "x1")
            if role == "start":
                return x[i], x[i + 1]
            if role == "end":
                return x[i + 2], x[i + 3]
            if role == "center":
                return (x[i] + x[i + 2]) / 2, (x[i + 1] + x[i + 3]) / 2
        elif geo.kind in ("circle", "arc"):
            i = self.var(g, "cx")
            if role == "center":
                return x[i], x[i + 1]
            if geo.kind == "arc" and role in ("start", "end"):
                a = x[i + 3] if role == "start" else x[i + 4]
                return x[i] + x[i + 2] * math.cos(a), x[i + 1] + x[i + 2] * math.sin(a)
        elif geo.kind == "point":
            i = self.var(g, "x")
            return x[i], x[i + 1]
        raise UnsupportedSketch(["%s %s has no point %s" % (geo.kind, g, role)])

    def edge(self, x: Sequence[float], ref: Ref):
        """('line', p1, p2) or ('circle', center, radius)."""
        g = ref.geometry
        if g == AXIS_H:
            return "line", (0.0, 0.0), (1.0, 0.0)
        if g == AXIS_V:
            return "line", (0.0, 0.0), (0.0, 1.0)
        geo = self.geometry.get(g) or self.constants.get(g)
        if geo is None:
            raise UnsupportedSketch(["unknown geometry %s" % g])
        if geo.kind == "line":
            return "line", self.point(x, Ref(g, "start")), self.point(x, Ref(g, "end"))
        if geo.kind in ("circle", "arc"):
            if g in self.constants:
                return "circle", geo.point("center"), float(geo.params["radius"])
            return "circle", self.point(x, Ref(g, "center")), x[self.var(g, "r")]
        raise UnsupportedSketch(["%s %s has no edge" % (geo.kind, g)])

    # ----- constraint equations ----------------------------------------------------------

    def _equation(self, c: Constraint) -> Optional[Equation]:
        refs, kind = c.refs, c.kind
        v = self.values.get(c.key)
        L = self.scale
        P, E = self.point, self.edge

        def need_value():
            if v is None:
                raise UnsupportedSketch(["%s (%s) has no value" % (c.key, c.native_type)])
            return v

        def is_edge(r: Ref) -> bool:
            return r.role == "edge"

        if kind == "coincident" and len(refs) == 2:
            a, b = refs
            return Equation(c.key, lambda x: _sub(P(x, a), P(x, b)))
        if kind in ("horizontal", "vertical"):
            axis = 1 if kind == "horizontal" else 0
            if len(refs) == 1 and is_edge(refs[0]):
                r = refs[0]
                return Equation(c.key, lambda x: [_line_d(E(x, r))[axis]])
            if len(refs) == 2:
                a, b = refs
                return Equation(c.key, lambda x: [P(x, b)[axis] - P(x, a)[axis]])
        if kind in ("distance_x", "distance_y"):
            axis = 0 if kind == "distance_x" else 1
            d = need_value()
            if len(refs) == 1 and is_edge(refs[0]):
                r = refs[0]
                return Equation(c.key, lambda x: [_line_d(E(x, r))[axis] - d])
            if len(refs) == 1:
                r = refs[0]
                return Equation(c.key, lambda x: [P(x, r)[axis] - d])
            if len(refs) == 2:
                a, b = refs
                return Equation(c.key, lambda x: [P(x, b)[axis] - P(x, a)[axis] - d])
        if kind == "distance":
            d = need_value()
            if len(refs) == 1 and is_edge(refs[0]):
                r = refs[0]
                return Equation(c.key, lambda x: [_length(E(x, r)) - d])
            if len(refs) == 2 and not is_edge(refs[0]) and not is_edge(refs[1]):
                a, b = refs
                return Equation(c.key, lambda x: [_dist(P(x, a), P(x, b)) - d])
            if len(refs) == 2 and not is_edge(refs[0]) and is_edge(refs[1]):
                a, b = refs
                return Equation(c.key, lambda x: [abs(_point_line(P(x, a), E(x, b))) - d])
        if kind in ("radius", "diameter") and len(refs) == 1:
            d = need_value()
            f = 1.0 if kind == "radius" else 2.0
            r = refs[0]
            return Equation(c.key, lambda x: [f * _radius(E(x, r)) - d])
        if kind == "point_on_object" and len(refs) == 2:
            a, b = refs
            return Equation(c.key, lambda x: [_on_edge(P(x, a), E(x, b))])
        if kind == "symmetric" and len(refs) == 3:
            a, b, m = refs
            if is_edge(m):
                def sym_line(x):
                    p1, p2 = P(x, a), P(x, b)
                    mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
                    _, l1, l2 = E(x, m)
                    d = (l2[0] - l1[0], l2[1] - l1[1])
                    n = _hyp(d) or 1.0
                    return [_point_line(mid, ("line", l1, l2)),
                            ((p2[0] - p1[0]) * d[0] + (p2[1] - p1[1]) * d[1]) / n]
                return Equation(c.key, sym_line)
            return Equation(c.key, lambda x: [(P(x, a)[0] + P(x, b)[0]) / 2 - P(x, m)[0],
                                              (P(x, a)[1] + P(x, b)[1]) / 2 - P(x, m)[1]])
        if kind == "equal" and len(refs) == 2:
            a, b = refs

            def equal(x):
                ea, eb = E(x, a), E(x, b)
                if ea[0] != eb[0]:
                    raise UnsupportedSketch(["%s: equal between %s and %s" % (c.key, ea[0], eb[0])])
                if ea[0] == "line":
                    return [_length(ea) - _length(eb)]
                return [ea[2] - eb[2]]
            return Equation(c.key, equal)
        if kind in ("parallel", "perpendicular") and len(refs) == 2:
            a, b = refs

            def orient(x):
                d1, d2 = _line_d(E(x, a)), _line_d(E(x, b))
                n = (_hyp(d1) * _hyp(d2)) or 1.0
                if kind == "parallel":
                    return [L * (d1[0] * d2[1] - d1[1] * d2[0]) / n]
                return [L * (d1[0] * d2[0] + d1[1] * d2[1]) / n]
            return Equation(c.key, orient)
        if kind == "block" and len(refs) == 1:
            g = refs[0].geometry
            idx = [i for (k, _), i in self.index.items() if k == g]
            fixed = [(i, self.x0[i]) for i in idx]
            return Equation(c.key, lambda x: [x[i] - val for i, val in fixed])
        raise UnsupportedSketch(["%s: %s with %d refs is not supported" % (c.key, c.native_type, len(refs))])

    # ----- evaluation and solving --------------------------------------------------------

    def check(self) -> None:
        if self.reasons:
            raise UnsupportedSketch(self.reasons)
        # Evaluate once so equations that only fail at evaluation time report it now.
        self.residuals(self.x0)

    def residuals(self, x: Sequence[float]) -> List[float]:
        out: List[float] = []
        for eq in self.equations:
            out.extend(eq.fn(x))
        return out

    def constraint_residuals(self, x: Sequence[float]) -> Dict[str, float]:
        return {eq.constraint: linalg.norm_inf(eq.fn(x)) for eq in self.equations}

    def jacobian(self, x: Sequence[float], extra: Sequence[Tuple[int, float]] = ()) -> linalg.Matrix:
        n = len(x)
        base = list(x)
        cols = []
        for j in range(n):
            h = 1e-6 * max(1.0, abs(base[j]))
            xp, xm = base[:], base[:]
            xp[j] += h
            xm[j] -= h
            rp = self.residuals(xp) + [xp[i] - v for i, v in extra]
            rm = self.residuals(xm) + [xm[i] - v for i, v in extra]
            cols.append([(a - b) / (2 * h) for a, b in zip(rp, rm)])
        return linalg.transpose(cols) if cols else []

    def solve(self, x0: Optional[Sequence[float]] = None, pins: Sequence[Tuple[int, float]] = (),
              max_iter: int = 200, tol: float = 1e-10) -> SolveResult:
        """Damped minimum-norm Gauss-Newton from x0 (default: the snapshot geometry).

        Pins (variable index, value) are extra equations, used to build witnesses.
        Starting from the current geometry and taking minimum-norm steps mimics how a CAD
        solver moves as little as it can when a datum changes.
        """
        x = list(self.x0 if x0 is None else x0)

        def F(v):
            return self.residuals(v) + [v[i] - val for i, val in pins]

        r = F(x)
        cost = sum(e * e for e in r)
        lam = 1e-6
        it = 0
        for it in range(1, max_iter + 1):  # noqa: B007 - the count is read after the loop
            if linalg.norm_inf(r) < tol or not r:
                break
            J = self.jacobian(x, pins)
            m = len(r)
            JJt = [[sum(a * b for a, b in zip(J[i], J[k])) for k in range(m)] for i in range(m)]
            improved = False
            for _ in range(12):
                A = [row[:] for row in JJt]
                for i in range(m):
                    A[i][i] += lam
                y = linalg.solve(A, [-e for e in r])
                if y is None:
                    lam *= 10
                    continue
                step = [sum(J[i][j] * y[i] for i in range(m)) for j in range(len(x))]
                cand = [a + b for a, b in zip(x, step)]
                rc = F(cand)
                cc = sum(e * e for e in rc)
                if cc < cost:
                    x, r, cost = cand, rc, cc
                    lam = max(lam / 10, 1e-12)
                    improved = True
                    break
                lam *= 10
            if not improved:
                break
        res = linalg.norm_inf(self.residuals(x))
        return SolveResult(x, res, res < RESIDUAL_TOL * self.scale, it, self.constraint_residuals(x))

    def rank_info(self, x: Sequence[float]) -> Tuple[int, int]:
        """(number of variables, rank of the constraint Jacobian) at x."""
        J = self.jacobian(x)
        return len(x), linalg.rank(J, 1e-7) if J else 0

    def dof(self, x: Optional[Sequence[float]] = None) -> int:
        n, r = self.rank_info(self.x0 if x is None else x)
        return n - r

    def is_determined(self, x: Sequence[float], var_index: int) -> bool:
        """Whether the constraints fix this variable locally (it is in the Jacobian's row space)."""
        J = self.jacobian(x)
        e = [0.0] * len(x)
        e[var_index] = 1.0
        return bool(J) and linalg.in_row_space(J, e, 1e-7)

    def geometry_at(self, x: Sequence[float]) -> List[Geometry]:
        out = []
        for g in self.snapshot.geometry:
            if g.key in self.constants or g.kind not in _VARS:
                out.append(g)
                continue
            vals = [x[self.index[(g.key, n)]] for n in _VARS[g.kind]]
            if g.kind == "line":
                params = {"start": [vals[0], vals[1]], "end": [vals[2], vals[3]]}
            elif g.kind == "circle":
                params = {"center": [vals[0], vals[1]], "radius": vals[2]}
            elif g.kind == "arc":
                params = {"center": [vals[0], vals[1]], "radius": vals[2],
                          "start_angle": vals[3], "end_angle": vals[4]}
            else:
                params = {"at": [vals[0], vals[1]]}
            out.append(Geometry(g.key, g.kind, params, g.construction, g.tag))
        return out


def _need(v: Optional[float], ref: str) -> float:
    if v is None:
        raise expressions.ExpressionError("%s has no value" % ref)
    return v


def _sub(a: Point, b: Point) -> List[float]:
    return [a[0] - b[0], a[1] - b[1]]


def _hyp(d) -> float:
    return math.hypot(d[0], d[1])


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _line_d(edge) -> Point:
    if edge[0] != "line":
        raise UnsupportedSketch(["expected a line"])
    _, a, b = edge
    return b[0] - a[0], b[1] - a[1]


def _length(edge) -> float:
    return _hyp(_line_d(edge))


def _radius(edge) -> float:
    if edge[0] != "circle":
        raise UnsupportedSketch(["expected a circle or arc"])
    return edge[2]


def _point_line(p: Point, edge) -> float:
    _, a, b = edge
    d = (b[0] - a[0], b[1] - a[1])
    n = _hyp(d) or 1.0
    return ((p[0] - a[0]) * d[1] - (p[1] - a[1]) * d[0]) / n


def _on_edge(p: Point, edge) -> float:
    if edge[0] == "line":
        return _point_line(p, edge)
    _, c, r = edge
    return _dist(p, c) - r
