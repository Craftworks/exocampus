"""Finds the text that a book strikes out, by a tag or in CSS."""

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from enum import Enum, auto

import cssselect2
import tinycss2
from lxml import etree
from tinycss2 import ast
from tinycss2.color4 import parse_color

from exocampus.source.xhtml import XHTML, resolve_link, wrap_inline_content

# Reading systems draw a line through these, unless CSS removes it.
_STRUCK_TAGS = {f"{XHTML}{name}" for name in ("s", "strike", "del")}

_LINES = {"none", "underline", "overline", "line-through", "blink"}
# What the shorthand `text-decoration` can hold besides lines, colours and lengths.
_STYLES = {"solid", "double", "dotted", "dashed", "wavy", "auto", "from-font"}


class _Line(Enum):
    """What a declaration says about the line through the text of an element."""

    DRAWN = auto()
    ABSENT = auto()
    AS_PARENT = auto()
    AS_TAG = auto()


_KEYWORDS = {
    "inherit": _Line.AS_PARENT,
    "initial": _Line.ABSENT,
    "unset": _Line.ABSENT,
    "revert": _Line.AS_TAG,
    "revert-layer": _Line.AS_TAG,
}


@dataclass(frozen=True)
class _Declaration:
    """A declaration about lines in a stylesheet, with the selectors of its rule."""

    selectors: list[cssselect2.compiler.CompiledSelector]
    is_important: bool
    line: _Line


class StrikethroughReader:
    """Marks struck-out text in the XHTML files of one book.

    `read_file` returns the content of a file by its path in the EPUB, or `None` when
    the EPUB has no such file.
    """

    def __init__(self, read_file: Callable[[str], bytes | None]) -> None:
        self._read_file = read_file
        # The files of a book share their stylesheets.
        self._rules_by_file: dict[str, list[_Declaration]] = {}

    def mark(self, document: etree._Element, name: str) -> None:
        """Put all struck-out text of a file into `<s>` elements.

        `document` is the `<html>` element of the file, and `name` its path in the
        EPUB. An `<s>` never holds a block: a line through a block is a line through
        the text of each block in it. No other element strikes text out afterwards:
        a `<del>`, `<strike>` or `<s>` of the book becomes a `<span>`. Every element
        stays in the tree, so references to elements remain valid.

        Linked stylesheets with their imports, `<style>` elements and `style`
        attributes count, in the order of precedence that CSS defines. Rules for
        another medium than the screen, rules that depend on features of the screen,
        and rules with a selector that cssselect2 does not support do not. Neither do
        `@supports`, `@layer`, `@namespace`, rules inside other style rules and the
        property `all`. Like in a reading system, a stylesheet that the EPUB does not
        hold has no effect.
        """
        matcher = cssselect2.Matcher()
        for rule in self._read_document_rules(document, name):
            for selector in rule.selectors:
                matcher.add_selector(selector, rule)

        # Find all struck elements first: selectors depend on the original tree.
        has_line: dict[etree._Element, bool] = {}
        struck: list[etree._Element] = []
        for wrapper in cssselect2.ElementWrapper.from_xml_root(document).iter_subtree():
            element = wrapper.etree_element
            line = _find_line(element, matcher.match(wrapper))
            parent = element.getparent()
            if line is _Line.AS_PARENT:
                has_line[element] = parent is not None and has_line[parent]
            elif line is _Line.AS_TAG:
                has_line[element] = element.tag in _STRUCK_TAGS
            else:
                has_line[element] = line is _Line.DRAWN
            if has_line[element]:
                struck.append(element)

        for element in list(document.iter(*_STRUCK_TAGS)):
            element.tag = f"{XHTML}span"
        for element in struck:
            # A line through an element also goes through everything inside it.
            if not any(has_line.get(parent) for parent in element.iterancestors()):
                wrap_inline_content(element, f"{XHTML}s")

    def _read_document_rules(
        self, document: etree._Element, name: str
    ) -> Iterator[_Declaration]:
        for element in document.iter(f"{XHTML}link", f"{XHTML}style"):
            if element.get("type", "text/css").strip().lower() != "text/css":
                continue
            if not _is_for_screen(element.get("media", "")):
                continue
            if element.tag == f"{XHTML}style":
                rules = tinycss2.parse_stylesheet("".join(element.itertext()))
                yield from self._read_rules(rules, name, frozenset())
                continue
            kinds = element.get("rel", "").lower().split()
            if "stylesheet" in kinds and "alternate" not in kinds:
                yield from self._read_file_rules(
                    resolve_link(name, element.get("href", ""))[0], frozenset()
                )

    def _read_file_rules(
        self, name: str, importing: frozenset[str]
    ) -> list[_Declaration]:
        """Return the rules of a file, which the files `importing` import."""
        if name in importing:
            return []
        if name in self._rules_by_file:
            return self._rules_by_file[name]
        content, _ = tinycss2.parse_stylesheet_bytes(self._read_file(name) or b"")
        rules = list(self._read_rules(content, name, importing | {name}))
        # Inside an import, rules can be missing because files import each other.
        if not importing:
            self._rules_by_file[name] = rules
        return rules

    def _read_rules(
        self, rules: Iterable[ast.Node], name: str, importing: frozenset[str]
    ) -> Iterator[_Declaration]:
        """Yield what the rules in the file `name` say about lines, in order."""
        for rule in rules:
            if isinstance(rule, ast.QualifiedRule):
                yield from _read_rule(rule)
            elif not isinstance(rule, ast.AtRule):
                continue
            elif rule.lower_at_keyword == "media":
                if rule.content and _is_for_screen(tinycss2.serialize(rule.prelude)):
                    nested = tinycss2.parse_rule_list(rule.content)
                    yield from self._read_rules(nested, name, importing)
            elif rule.lower_at_keyword == "import":
                href, media = _read_import(rule.prelude)
                if href and _is_for_screen(media):
                    file = resolve_link(name, href)[0]
                    yield from self._read_file_rules(file, importing)


def _read_rule(rule: ast.QualifiedRule) -> Iterator[_Declaration]:
    declarations = list(_read_declarations(rule.content))
    if not declarations:
        return
    try:
        selectors = cssselect2.compile_selector_list(rule.prelude)
    except cssselect2.SelectorError:
        return
    # A pseudo-element such as `::before` is not the element itself.
    selectors = [selector for selector in selectors if selector.pseudo_element is None]
    for is_important, line in declarations:
        yield _Declaration(selectors, is_important, line)


def _read_declarations(
    content: str | list[ast.Node],
) -> Iterator[tuple[bool, _Line]]:
    """Yield whether each declaration about lines is important, and what it says."""
    for node in tinycss2.parse_blocks_contents(content):
        if isinstance(node, ast.Declaration) and node.lower_name in (
            "text-decoration",
            "text-decoration-line",
        ):
            line = _read_line(node)
            if line is not None:
                yield node.important, line


def _read_line(declaration: ast.Declaration) -> _Line | None:
    """Return what the declaration says, or `None` when it is not valid."""
    tokens = [
        token
        for token in declaration.value
        if not isinstance(token, (ast.WhitespaceToken, ast.Comment))
    ]
    words = {token.lower_value for token in tokens if isinstance(token, ast.IdentToken)}
    if len(tokens) == 1 and (keywords := words & _KEYWORDS.keys()):
        return _KEYWORDS[keywords.pop()]
    is_shorthand = declaration.lower_name == "text-decoration"
    for token in tokens:
        word = token.lower_value if isinstance(token, ast.IdentToken) else None
        if word in _LINES:
            continue
        if not is_shorthand or not (
            isinstance(token, (ast.DimensionToken, ast.PercentageToken))
            or word in _STYLES
            or parse_color(token) is not None
        ):
            return None
    if not tokens:
        return None
    return _Line.DRAWN if "line-through" in words else _Line.ABSENT


def _find_line(
    element: etree._Element,
    matches: list[tuple[tuple[int, ...], int, None, _Declaration]],
) -> _Line:
    """Return what the declaration with precedence says about the element.

    `matches` holds the rules that match it, from the lowest precedence to the
    highest when none is important.
    """
    declarations = [(rule.is_important, rule.line) for *_, rule in matches]
    declarations += _read_declarations(element.get("style", ""))
    line = _Line.AS_TAG
    is_line_important = False
    for is_important, declared in declarations:
        if is_important or not is_line_important:
            line = declared
            is_line_important = is_important
    return line


def _read_import(prelude: list[ast.Node]) -> tuple[str, str]:
    """Return the address in an `@import` rule and the media that it is for."""
    for index, token in enumerate(prelude):
        media = tinycss2.serialize(prelude[index + 1 :])
        if isinstance(token, (ast.StringToken, ast.URLToken)):
            return token.value, media
        if isinstance(token, ast.FunctionBlock) and token.lower_name == "url":
            for part in token.arguments:
                if isinstance(part, ast.StringToken):
                    return part.value, media
    return "", ""


def _is_for_screen(media: str) -> bool:
    """Tell whether a list of media queries holds one that every screen meets."""
    if not media.strip():
        return True
    for query in media.lower().split(","):
        words = query.split()
        if words[:1] == ["only"]:
            words = words[1:]
        if words in (["all"], ["screen"]):
            return True
        # Not "not (color)", which is about a feature.
        if re.fullmatch(r"not (?!all$|screen$)[\w-]+", " ".join(words)):
            return True
    return False
