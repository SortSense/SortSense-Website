"""
Lightweight, XSS-Safe Pure-Python HTML5 Element Builder.

Authors HTML components directly in typed Python modules with automatic HTML
escaping for text nodes and attributes, boolean attribute handling, and
seamless HTMX (`hx_get`, `hx_target`, `hx_swap`, `hx_trigger`, etc.) support.
Zero external template engine dependencies — ideal for Vercel serverless Python.
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, Iterable, List, Sequence, Tuple, Union

VOID_ELEMENTS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

ChildType = Union["Node", "RawHTML", "Fragment", str, int, float, None, Sequence[Any]]


class RawHTML:
    """Explicit wrapper for trusted pre-escaped HTML/SVG markup."""

    __slots__ = ("content",)

    def __init__(self, content: str) -> None:
        self.content = content

    def render(self) -> str:
        return self.content

    def __str__(self) -> str:
        return self.content


class Fragment:
    """Renders a sequence of child nodes without an enclosing wrapper tag."""

    __slots__ = ("children",)

    def __init__(self, children: Iterable[ChildType]) -> None:
        self.children = list(children)

    def render(self) -> str:
        return "".join(_render_child(c) for c in self.children)

    def __str__(self) -> str:
        return self.render()


class Node:
    """Represents a single HTML element with normalized attributes and children."""

    __slots__ = ("tag", "attrs", "children")

    def __init__(
        self,
        tag: str,
        attrs: Dict[str, Any],
        children: Tuple[ChildType, ...],
    ) -> None:
        self.tag = tag
        self.attrs = attrs
        self.children = children

    def render(self) -> str:
        attr_str = _render_attrs(self.attrs)
        if self.tag in VOID_ELEMENTS:
            return f"<{self.tag}{attr_str}>"
        inner = "".join(_render_child(c) for c in self.children)
        return f"<{self.tag}{attr_str}>{inner}</{self.tag}>"

    def __str__(self) -> str:
        return self.render()


def _normalize_attr_name(name: str) -> str:
    """Convert Python-safe kwarg names (`class_`, `for_`, `hx_get`) to HTML names."""
    if name in ("class_", "cls"):
        return "class"
    if name == "for_":
        return "for"
    if name == "http_equiv":
        return "http-equiv"
    cleaned = name.rstrip("_")
    return cleaned.replace("_", "-")


def _render_attrs(attrs: Dict[str, Any]) -> str:
    if not attrs:
        return ""
    parts: List[str] = []
    for raw_key, value in attrs.items():
        if value is None or value is False:
            continue
        key = _normalize_attr_name(raw_key)
        if value is True:
            parts.append(f" {key}")
        else:
            escaped = escape(str(value), quote=True)
            parts.append(f' {key}="{escaped}"')
    return "".join(parts)


def _render_child(child: ChildType) -> str:
    if child is None or child is False:
        return ""
    if isinstance(child, (Node, RawHTML, Fragment)):
        return child.render()
    if isinstance(child, (list, tuple)):
        return "".join(_render_child(item) for item in child)
    return escape(str(child), quote=False)


def el(tag: str, *children: ChildType, **attrs: Any) -> Node:
    """Create an HTML element node."""
    return Node(tag=tag, attrs=attrs, children=children)


def fragment(*children: ChildType) -> Fragment:
    """Combine multiple nodes without a wrapper element."""
    return Fragment(children)


def html_doc(*children: ChildType, lang: str = "en") -> str:
    """Render a complete HTML5 document string with DOCTYPE."""
    root = el("html", *children, lang=lang)
    return "<!DOCTYPE html>" + root.render()


def raw(markup: str) -> RawHTML:
    """Wrap trusted inline SVG/CSS/JS markup so it is not double-escaped."""
    return RawHTML(markup)


def head(*c: ChildType, **a: Any) -> Node: return el("head", *c, **a)
def body(*c: ChildType, **a: Any) -> Node: return el("body", *c, **a)
def meta(**a: Any) -> Node: return el("meta", **a)
def link(**a: Any) -> Node: return el("link", **a)
def title(*c: ChildType, **a: Any) -> Node: return el("title", *c, **a)
def style(css: str, **a: Any) -> Node: return el("style", RawHTML(css), **a)
def script(js: str = "", **a: Any) -> Node:
    return el("script", RawHTML(js) if js else None, **a)
def div(*c: ChildType, **a: Any) -> Node: return el("div", *c, **a)
def span(*c: ChildType, **a: Any) -> Node: return el("span", *c, **a)
def p(*c: ChildType, **a: Any) -> Node: return el("p", *c, **a)
def a(*c: ChildType, **a: Any) -> Node: return el("a", *c, **a)
def button(*c: ChildType, **a: Any) -> Node: return el("button", *c, **a)
def main_el(*c: ChildType, **a: Any) -> Node: return el("main", *c, **a)
def header(*c: ChildType, **a: Any) -> Node: return el("header", *c, **a)
def footer(*c: ChildType, **a: Any) -> Node: return el("footer", *c, **a)
def nav(*c: ChildType, **a: Any) -> Node: return el("nav", *c, **a)
def section(*c: ChildType, **a: Any) -> Node: return el("section", *c, **a)
def article(*c: ChildType, **a: Any) -> Node: return el("article", *c, **a)
def aside(*c: ChildType, **a: Any) -> Node: return el("aside", *c, **a)
def h1(*c: ChildType, **a: Any) -> Node: return el("h1", *c, **a)
def h2(*c: ChildType, **a: Any) -> Node: return el("h2", *c, **a)
def h3(*c: ChildType, **a: Any) -> Node: return el("h3", *c, **a)
def h4(*c: ChildType, **a: Any) -> Node: return el("h4", *c, **a)
def strong(*c: ChildType, **a: Any) -> Node: return el("strong", *c, **a)
def small(*c: ChildType, **a: Any) -> Node: return el("small", *c, **a)
def b(*c: ChildType, **a: Any) -> Node: return el("b", *c, **a)
def i_el(*c: ChildType, **a: Any) -> Node: return el("i", *c, **a)
def ul(*c: ChildType, **a: Any) -> Node: return el("ul", *c, **a)
def li(*c: ChildType, **a: Any) -> Node: return el("li", *c, **a)
def img(**a: Any) -> Node: return el("img", **a)
def form(*c: ChildType, **a: Any) -> Node: return el("form", *c, **a)
def label(*c: ChildType, **a: Any) -> Node: return el("label", *c, **a)
def input_el(**a: Any) -> Node: return el("input", **a)
def select(*c: ChildType, **a: Any) -> Node: return el("select", *c, **a)
def option(*c: ChildType, **a: Any) -> Node: return el("option", *c, **a)
def textarea(*c: ChildType, **a: Any) -> Node: return el("textarea", *c, **a)
def code(*c: ChildType, **a: Any) -> Node: return el("code", *c, **a)
def table(*c: ChildType, **a: Any) -> Node: return el("table", *c, **a)
def thead(*c: ChildType, **a: Any) -> Node: return el("thead", *c, **a)
def tbody(*c: ChildType, **a: Any) -> Node: return el("tbody", *c, **a)
def tr(*c: ChildType, **a: Any) -> Node: return el("tr", *c, **a)
def th(*c: ChildType, **a: Any) -> Node: return el("th", *c, **a)
def td(*c: ChildType, **a: Any) -> Node: return el("td", *c, **a)
def br() -> Node: return el("br")

