"""Convert between a label's text and Markdown.

Qt's own reader takes _italic_ for underline and loses nested styles. Its writer turns underline into italics, breaks bold text that ends in a
space and drops line breaks. Markdown has no fonts, sizes or alignment, so those
are left out; underline and sub/superscript use the usual inline HTML tags.
"""

import re
from itertools import groupby

from markdown_it import MarkdownIt
from PySide6.QtGui import QFont, QTextCharFormat, QTextDocument


def to_html(markdown: str) -> str:
    return MarkdownIt("commonmark").enable(["table", "strikethrough"]).render(markdown)


def _tags(fmt: QTextCharFormat) -> tuple[tuple[str, str], ...]:
    align = QTextCharFormat.VerticalAlignment
    tags = []
    if fmt.fontUnderline():
        tags.append(("<u>", "</u>"))
    if fmt.verticalAlignment() == align.AlignSubScript:
        tags.append(("<sub>", "</sub>"))
    if fmt.verticalAlignment() == align.AlignSuperScript:
        tags.append(("<sup>", "</sup>"))
    if fmt.fontStrikeOut():
        tags.append(("~~", "~~"))
    if fmt.fontWeight() >= QFont.Weight.Bold:
        tags.append(("**", "**"))
    if fmt.fontItalic():
        tags.append(("*", "*"))
    return tuple(tags)


def _styled(text: str, tags) -> str:
    # Markers must touch the words, so spaces stay outside them.
    core = text.strip()
    if not core:
        return text
    start = text.index(core)
    before, after = text[:start], text[start + len(core):]
    core = re.sub(r"([\\`*_\[\]<>~&|])", r"\\\1", core)
    opening = "".join(tag[0] for tag in tags)
    closing = "".join(tag[1] for tag in reversed(tags))
    return before + opening + core + closing + after


def to_markdown(doc: QTextDocument) -> str:
    """Each line of the label becomes a paragraph; Shift+Enter a line break."""
    paragraphs, block = [], doc.begin()
    while block.isValid():
        pieces, it = [], block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            tags = _tags(fragment.charFormat())
            for part in re.split("(\u2028)", fragment.text()):
                if part:
                    pieces.append((None if part == "\u2028" else tags, part))
            it += 1
        line = ""
        # Runs that differ only in font or size are one run in Markdown.
        for tags, group in groupby(pieces, key=lambda piece: piece[0]):
            text = "".join(part for _, part in group)
            line += "\\\n" * len(text) if tags is None else _styled(text, tags)
        line = line.strip()
        # Not a heading, list or rule by accident.
        line = re.sub(r"^([#+=-])", r"\\\1", line, flags=re.MULTILINE)
        line = re.sub(r"^(\d+)([.)])(?=\s|$)", r"\1\\\2", line, flags=re.MULTILINE)
        if line:
            paragraphs.append(line)
        block = block.next()
    return "\n\n".join(paragraphs) + "\n" if paragraphs else ""
