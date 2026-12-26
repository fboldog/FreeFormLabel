"""Insert HTML (from the clipboard or Markdown), keeping only the formatting that suits a label.

Kept: font, size, bold, italic, underline, strike-out, super/subscript and
alignment. Dropped: colours, images, table grids, links and spacing. List items
become ordinary lines that start with their bullet or number.
"""

from PySide6.QtGui import (
    QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextListFormat,
)

# HTML relative sizes: x-small … xx-large, <font size>, headings
_RELATIVE = {-2: 0.6, -1: 0.8, 0: 1.0, 1: 1.2, 2: 1.5, 3: 2.0, 4: 2.4}


def _clean_format(source: QTextCharFormat, base: QTextCharFormat, base_pt: float) -> QTextCharFormat:
    fmt = QTextCharFormat()
    families = source.fontFamilies() or base.fontFamilies()
    if families:
        fmt.setFontFamilies(families)

    prop = QTextFormat.Property
    if source.fontPointSize() > 0:
        points = source.fontPointSize()
    elif source.hasProperty(prop.FontPixelSize):
        points = source.intProperty(prop.FontPixelSize) * 0.75  # CSS: 96 px = 72 pt
    else:
        points = base_pt * _RELATIVE.get(source.intProperty(prop.FontSizeAdjustment), 1.0)
    fmt.setFontPointSize(max(1.0, points))

    fmt.setFontWeight(source.fontWeight())
    fmt.setFontItalic(source.fontItalic())
    # Links are underlined by the browser, not by the author.
    fmt.setFontUnderline(source.fontUnderline() and not source.isAnchor())
    fmt.setFontStrikeOut(source.fontStrikeOut())
    fmt.setVerticalAlignment(source.verticalAlignment())
    return fmt


def _list_marker(block) -> str:
    style = QTextListFormat.Style
    items = block.textList()
    if items.format().style() in (style.ListDisc, style.ListCircle, style.ListSquare):
        return "•"  # itemText() gives "." for these
    return items.itemText(block)


def _read_lines(html: str, base: QTextCharFormat, base_pt: float):
    """Return [(alignment or None, [(text, format), …]), …]."""
    source = QTextDocument()
    source.setHtml(html)
    lines, block = [], source.begin()
    while block.isValid():
        runs, it = [], block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            text = fragment.text().replace("\ufffc", "")  # images
            if text:
                runs.append((text, _clean_format(fragment.charFormat(), base, base_pt)))
            it += 1
        # HTML leaves stray spaces at line ends, which would shift centred text.
        while runs and not runs[-1][0].rstrip(" "):
            runs.pop()
        if runs:
            runs[-1] = (runs[-1][0].rstrip(" "), runs[-1][1])
        if runs and block.textList():
            runs.insert(0, (_list_marker(block) + " ", runs[0][1]))
        fmt = block.blockFormat()
        aligned = fmt.hasProperty(QTextFormat.Property.BlockAlignment)
        lines.append((fmt.alignment() if aligned else None, runs))
        block = block.next()

    def blank(line):
        return not "".join(text for text, _ in line[1]).strip()

    while lines and blank(lines[0]):
        lines.pop(0)
    while lines and blank(lines[-1]):
        lines.pop()
    return lines


def insert_html(cursor: QTextCursor, html: str, default_pt: float) -> bool:
    """Insert html at cursor as one undo step. False if it holds no text."""
    base = QTextCharFormat(cursor.charFormat())
    lines = _read_lines(html, base, base.fontPointSize() or default_pt)
    if not lines:
        return False
    cursor.beginEditBlock()
    cursor.removeSelectedText()
    for index, (alignment, runs) in enumerate(lines):
        if index:
            cursor.insertBlock()
        if alignment is not None and cursor.block().length() == 1:
            fmt = QTextBlockFormat()
            fmt.setAlignment(alignment)
            cursor.mergeBlockFormat(fmt)
        for text, fmt in runs:
            cursor.insertText(text, fmt)
    cursor.endEditBlock()
    return True
