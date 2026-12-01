"""Dense linear algebra for small sketch systems (tens of variables), standard library only."""
from typing import List, Optional, Sequence

Matrix = List[List[float]]
Vector = List[float]


def zeros(rows: int, cols: int) -> Matrix:
    return [[0.0] * cols for _ in range(rows)]


def transpose(a: Matrix) -> Matrix:
    return [list(col) for col in zip(*a)] if a else []


def matvec(a: Matrix, x: Sequence[float]) -> Vector:
    return [sum(r * v for r, v in zip(row, x)) for row in a]


def norm_inf(x: Sequence[float]) -> float:
    return max((abs(v) for v in x), default=0.0)


def norm2(x: Sequence[float]) -> float:
    return sum(v * v for v in x) ** 0.5


def solve(a: Matrix, b: Sequence[float]) -> Optional[Vector]:
    """Gaussian elimination with partial pivoting. Returns None when a is singular."""
    n = len(a)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-14:
            return None
        m[col], m[piv] = m[piv], m[col]
        for r in range(col + 1, n):
            f = m[r][col] / m[col][col]
            if f:
                row, prow = m[r], m[col]
                for c in range(col, n + 1):
                    row[c] -= f * prow[c]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][c] * x[c] for c in range(r + 1, n))) / m[r][r]
    return x


def row_echelon(a: Matrix, tol: float = 1e-9) -> Matrix:
    """Reduced row echelon form, scaled per row so tol is relative."""
    m = []
    for row in a:
        s = norm_inf(row)
        if s > 0:
            m.append([v / s for v in row])
    if not m:
        return []
    rows, cols = len(m), len(m[0])
    r = 0
    for c in range(cols):
        if r >= rows:
            break
        piv = max(range(r, rows), key=lambda i: abs(m[i][c]))
        if abs(m[piv][c]) <= tol:
            continue
        m[r], m[piv] = m[piv], m[r]
        p = m[r][c]
        m[r] = [v / p for v in m[r]]
        for i in range(rows):
            if i != r and m[i][c]:
                f = m[i][c]
                m[i] = [vi - f * vr for vi, vr in zip(m[i], m[r])]
        r += 1
    return m[:r]


def rank(a: Matrix, tol: float = 1e-9) -> int:
    return len(row_echelon(a, tol))


def in_row_space(a: Matrix, v: Sequence[float], tol: float = 1e-9) -> bool:
    """True when v is a combination of the rows of a (the quantity v.x is determined by a.x)."""
    return rank(a + [list(v)], tol) == rank(a, tol)


def null_space(a: Matrix, cols: int, tol: float = 1e-9) -> Matrix:
    """Basis vectors of {x : a x = 0}."""
    rref = row_echelon(a, tol)
    pivots = []
    for row in rref:
        for c, v in enumerate(row):
            if abs(v) > tol:
                pivots.append(c)
                break
    free = [c for c in range(cols) if c not in pivots]
    basis = []
    for f in free:
        x = [0.0] * cols
        x[f] = 1.0
        for row, p in zip(rref, pivots):
            x[p] = -row[f]
        basis.append(x)
    return basis
