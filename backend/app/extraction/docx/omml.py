"""Office Math (OMML) to LaTeX-style text, with a structure tree kept for formula comparison.

Constructs that are not handled are recorded in `unsupported` instead of being
silently dropped, so the caller can lower confidence or send the item to review.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from lxml import etree

from .ns import NS, local_name, qn

_ACCENT_COMMANDS = {
    "\u0302": r"\hat",
    "\u0304": r"\bar",
    "\u0307": r"\dot",
    "\u20d7": r"\vec",
    "\u0303": r"\tilde",
    "\u0301": r"\acute",
    "\u030c": r"\check",
    "\u0306": r"\breve",
    "\u0300": r"\grave",
}

_EMPTY: dict[str, Any] = {"op": "empty"}

# Containers that are walked generically without being reported as unsupported.
_CONTAINERS = {"oMathPara", "oMath", "e", "sup", "sub", "num", "den", "deg", "lim", "fName", "box", "borderBox"}


@dataclass
class OmmlResult:
    latex: str
    linear: str  # characters in document order, comparable with PDF text
    structure: dict[str, Any]
    unsupported: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _flag_value(pr: etree._Element | None, name: str, default: str) -> str:
    if pr is None:
        return default
    node = pr.find(f"m:{name}", NS)
    if node is None:
        return default
    value = node.get(qn("m", "val"))
    return default if value is None else value


def _on(pr: etree._Element | None, name: str) -> bool:
    if pr is None:
        return False
    node = pr.find(f"m:{name}", NS)
    if node is None:
        return False
    value = node.get(qn("m", "val"))
    return value is None or value.lower() not in ("0", "false", "off")


class _Parser:
    def __init__(self) -> None:
        self.unsupported: set[str] = set()
        self._handlers: dict[str, Callable[[etree._Element], dict[str, Any]]] = {
            "r": self._text,
            "t": self._text,
            "sSup": self._sup,
            "sSub": self._sub,
            "sSubSup": self._subsup,
            "sPre": self._pre,
            "f": self._frac,
            "rad": self._rad,
            "d": self._delim,
            "nary": self._nary,
            "acc": self._accent,
            "bar": self._bar,
            "func": self._func,
            "limLow": self._lim_low,
            "limUpp": self._lim_upp,
            "m": self._matrix,
            "eqArr": self._eqarr,
            "groupChr": self._group,
            "phant": lambda el: _EMPTY,
        }

    def parse(self, el: etree._Element) -> dict[str, Any]:
        name = local_name(el)
        if not name or name.endswith("Pr"):
            return _EMPTY  # property blocks carry formatting, not content
        handler = self._handlers.get(name)
        if handler is not None:
            return handler(el)
        if name not in _CONTAINERS:
            self.unsupported.add(name)
        return self._seq(el)

    def _seq(self, el: etree._Element) -> dict[str, Any]:
        items = []
        for child in el:
            if not isinstance(child.tag, str):
                continue
            node = self.parse(child)
            if node["op"] != "empty":
                items.append(node)
        return {"op": "seq", "items": items}

    def _arg(self, el: etree._Element, name: str) -> dict[str, Any]:
        child = el.find(f"m:{name}", NS)
        return _EMPTY if child is None else self._seq(child)

    def _text(self, el: etree._Element) -> dict[str, Any]:
        text = "".join(t.text or "" for t in el.iter(qn("m", "t")))
        return {"op": "text", "text": text}

    def _sup(self, el: etree._Element) -> dict[str, Any]:
        return {"op": "sup", "base": self._arg(el, "e"), "sup": self._arg(el, "sup")}

    def _sub(self, el: etree._Element) -> dict[str, Any]:
        return {"op": "sub", "base": self._arg(el, "e"), "sub": self._arg(el, "sub")}

    def _subsup(self, el: etree._Element) -> dict[str, Any]:
        return {
            "op": "subsup",
            "base": self._arg(el, "e"),
            "sub": self._arg(el, "sub"),
            "sup": self._arg(el, "sup"),
        }

    def _pre(self, el: etree._Element) -> dict[str, Any]:
        self.unsupported.add("sPre")  # pre-scripts: kept as plain sequence
        return {"op": "seq", "items": [self._arg(el, "sub"), self._arg(el, "sup"), self._arg(el, "e")]}

    def _frac(self, el: etree._Element) -> dict[str, Any]:
        pr = el.find("m:fPr", NS)
        linear = _flag_value(pr, "type", "bar") == "lin"
        return {"op": "frac", "num": self._arg(el, "num"), "den": self._arg(el, "den"), "linear": linear}

    def _rad(self, el: etree._Element) -> dict[str, Any]:
        pr = el.find("m:radPr", NS)
        deg = _EMPTY if _on(pr, "degHide") else self._arg(el, "deg")
        return {"op": "rad", "deg": deg, "e": self._arg(el, "e")}

    def _delim(self, el: etree._Element) -> dict[str, Any]:
        pr = el.find("m:dPr", NS)
        return {
            "op": "delim",
            "open": _flag_value(pr, "begChr", "("),
            "close": _flag_value(pr, "endChr", ")"),
            "sep": _flag_value(pr, "sepChr", "|"),
            "items": [self._seq(e) for e in el.findall("m:e", NS)],
        }

    def _nary(self, el: etree._Element) -> dict[str, Any]:
        pr = el.find("m:naryPr", NS)
        return {
            "op": "nary",
            "chr": _flag_value(pr, "chr", "\u222b"),
            "sub": _EMPTY if _on(pr, "subHide") else self._arg(el, "sub"),
            "sup": _EMPTY if _on(pr, "supHide") else self._arg(el, "sup"),
            "e": self._arg(el, "e"),
        }

    def _accent(self, el: etree._Element) -> dict[str, Any]:
        pr = el.find("m:accPr", NS)
        return {"op": "accent", "chr": _flag_value(pr, "chr", "\u0302"), "e": self._arg(el, "e")}

    def _bar(self, el: etree._Element) -> dict[str, Any]:
        pr = el.find("m:barPr", NS)
        return {"op": "bar", "pos": _flag_value(pr, "pos", "top"), "e": self._arg(el, "e")}

    def _func(self, el: etree._Element) -> dict[str, Any]:
        return {"op": "func", "name": self._arg(el, "fName"), "e": self._arg(el, "e")}

    def _lim_low(self, el: etree._Element) -> dict[str, Any]:
        return {"op": "lim", "kind": "low", "e": self._arg(el, "e"), "lim": self._arg(el, "lim")}

    def _lim_upp(self, el: etree._Element) -> dict[str, Any]:
        return {"op": "lim", "kind": "upp", "e": self._arg(el, "e"), "lim": self._arg(el, "lim")}

    def _matrix(self, el: etree._Element) -> dict[str, Any]:
        rows = [[self._seq(e) for e in row.findall("m:e", NS)] for row in el.findall("m:mr", NS)]
        return {"op": "matrix", "rows": rows}

    def _eqarr(self, el: etree._Element) -> dict[str, Any]:
        return {"op": "eqarr", "rows": [self._seq(e) for e in el.findall("m:e", NS)]}

    def _group(self, el: etree._Element) -> dict[str, Any]:
        pr = el.find("m:groupChrPr", NS)
        return {"op": "group", "chr": _flag_value(pr, "chr", "\u23df"), "e": self._arg(el, "e")}


def _group_braces(s: str) -> str:
    s = s.strip()
    return s if len(s) <= 1 else "{" + s + "}"


def _render(node: dict[str, Any]) -> str:
    op = node["op"]
    if op == "empty":
        return ""
    if op == "text":
        return node["text"]
    if op == "seq":
        return "".join(_render(i) for i in node["items"])
    if op == "sup":
        return _render(node["base"]) + "^" + _group_braces(_render(node["sup"]))
    if op == "sub":
        return _render(node["base"]) + "_" + _group_braces(_render(node["sub"]))
    if op == "subsup":
        return (
            _render(node["base"])
            + "_" + _group_braces(_render(node["sub"]))
            + "^" + _group_braces(_render(node["sup"]))
        )
    if op == "frac":
        num, den = _render(node["num"]), _render(node["den"])
        return f"({num})/({den})" if node["linear"] else "\\frac{" + num + "}{" + den + "}"
    if op == "rad":
        body = _render(node["e"])
        deg = _render(node["deg"]).strip()
        return "\\sqrt{" + body + "}" if not deg else "\\sqrt[" + deg + "]{" + body + "}"
    if op == "delim":
        inner = node["sep"].join(_render(i) for i in node["items"])
        return node["open"] + inner + node["close"]
    if op == "nary":
        out = node["chr"]
        sub, sup = _render(node["sub"]), _render(node["sup"])
        if sub:
            out += "_" + _group_braces(sub)
        if sup:
            out += "^" + _group_braces(sup)
        return out + " " + _render(node["e"])
    if op == "accent":
        body = _render(node["e"])
        cmd = _ACCENT_COMMANDS.get(node["chr"])
        return cmd + "{" + body + "}" if cmd else body + node["chr"]
    if op == "bar":
        cmd = "\\overline" if node["pos"] == "top" else "\\underline"
        return cmd + "{" + _render(node["e"]) + "}"
    if op == "func":
        return _render(node["name"]) + " " + _render(node["e"])
    if op == "lim":
        marker = "_" if node["kind"] == "low" else "^"
        return _render(node["e"]) + marker + "{" + _render(node["lim"]) + "}"
    if op == "matrix":
        rows = " \\\\ ".join(" & ".join(_render(c) for c in row) for row in node["rows"])
        return "\\begin{matrix} " + rows + " \\end{matrix}"
    if op == "eqarr":
        return " \\\\ ".join(_render(r) for r in node["rows"])
    if op == "group":
        return _render(node["e"])
    raise ValueError(f"Unknown OMML node: {op}")


def _plain(node: Any) -> str:
    if node is None:
        return ""
    if isinstance(node, list):
        return "".join(_plain(item) for item in node)
    if not isinstance(node, dict):
        return ""
    op = node.get("op")
    if op == "text":
        return node["text"]
    if op == "empty":
        return ""
    if op == "frac":
        return _plain(node["num"]) + "/" + _plain(node["den"])
    if op == "delim":
        return node["open"] + node["sep"].join(_plain(i) for i in node["items"]) + node["close"]
    if op == "nary":
        return node["chr"] + _plain(node["sub"]) + _plain(node["sup"]) + _plain(node["e"])
    if op == "accent":
        return _plain(node["e"]) + node["chr"]
    if op == "group":
        return _plain(node["e"]) + node["chr"]
    return "".join(_plain(v) for k, v in node.items() if k != "op" and isinstance(v, (dict, list)))


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def linearize(el: etree._Element) -> OmmlResult:
    """Convert an m:oMath element into LaTeX-style text, plain text and a structure tree."""
    parser = _Parser()
    tree = parser.parse(el)
    return OmmlResult(
        latex=_normalize(_render(tree)),
        linear=_normalize(_plain(tree)),
        structure=tree,
        unsupported=sorted(parser.unsupported),
    )
