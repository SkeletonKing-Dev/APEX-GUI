"""A small, safe evaluator for the subset of FreeCAD expressions that bind sketch datums.

Supported: numbers with optional length/angle units, + - * / and parentheses, unary minus, and
references to other constraints of the same sketch written as `Constraints.Name`,
`.Constraints.Name`, `<Sketch>.Constraints.Name` or `Constraints[index]`. Anything else (other
objects, spreadsheets, functions) raises ExpressionError so callers can report an unsupported
external dependency instead of guessing.
"""
import re
from typing import Callable, List, Optional, Set, Tuple

UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "deg": 3.141592653589793 / 180.0,
         "°": 3.141592653589793 / 180.0, "rad": 1.0}

_TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)"
                    r"|(?P<ref>[A-Za-z_.][A-Za-z0-9_.]*(?:\[\d+\])?)"
                    r"|(?P<op>[-+*/()°]))")

Resolver = Callable[[str], float]
"""Maps a constraint reference (a name, or '#<index>') to its current value."""


class ExpressionError(ValueError):
    pass


def tokenize(text: str) -> List[Tuple[str, str]]:
    pos, out = 0, []
    text = text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ExpressionError("cannot parse %r at %d" % (text, pos))
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        pos = m.end()
        while pos < len(text) and text[pos].isspace():
            pos += 1
    return out


def reference_of(token: str) -> str:
    """Normalize a reference token to a constraint name or '#<index>'."""
    m = re.fullmatch(r"(?:[A-Za-z_][A-Za-z0-9_]*)?\.?Constraints(?:\.([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)\])",
                     token)
    if not m:
        raise ExpressionError("unsupported reference %r (only this sketch's Constraints)" % token)
    return m.group(1) if m.group(1) else "#" + m.group(2)


def references(text: str) -> Set[str]:
    return {reference_of(v) for k, v in tokenize(text) if k == "ref" and v not in UNITS}


def evaluate(text: str, resolve: Resolver) -> float:
    parser = _Parser(tokenize(text), resolve)
    value = parser.expr()
    if parser.peek() is not None:
        raise ExpressionError("unexpected %r in %r" % (parser.peek()[1], text))
    return value


class _Parser:
    def __init__(self, tokens, resolve: Resolver):
        self.tokens = tokens
        self.i = 0
        self.resolve = resolve

    def peek(self) -> Optional[Tuple[str, str]]:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self) -> Tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise ExpressionError("unexpected end of expression")
        self.i += 1
        return tok

    def expr(self) -> float:
        value = self.term()
        while self.peek() in (("op", "+"), ("op", "-")):
            op = self.take()[1]
            rhs = self.term()
            value = value + rhs if op == "+" else value - rhs
        return value

    def term(self) -> float:
        value = self.unary()
        while self.peek() in (("op", "*"), ("op", "/")):
            op = self.take()[1]
            rhs = self.unary()
            if op == "/" and rhs == 0:
                raise ExpressionError("division by zero")
            value = value * rhs if op == "*" else value / rhs
        return value

    def unary(self) -> float:
        if self.peek() == ("op", "-"):
            self.take()
            return -self.unary()
        if self.peek() == ("op", "+"):
            self.take()
            return self.unary()
        return self.atom()

    def atom(self) -> float:
        kind, text = self.take()
        if kind == "num":
            value = float(text)
            nxt = self.peek()
            if nxt and (nxt[1] in UNITS):
                self.take()
                value *= UNITS[nxt[1]]
            return value
        if kind == "ref":
            if text in UNITS:
                raise ExpressionError("unit %r without a number" % text)
            return float(self.resolve(reference_of(text)))
        if text == "(":
            value = self.expr()
            if self.take() != ("op", ")"):
                raise ExpressionError("missing )")
            return value
        raise ExpressionError("unexpected %r" % text)
