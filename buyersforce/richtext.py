"""Formatted message text: bold, italic, underline, bullets and a few fonts.

clean() is the only way formatted text gets in or out. It never passes markup
through: it rebuilds it from a short list of tags with no attributes apart
from our own font classes, and escapes all text.
"""

from html import escape
from html.parser import HTMLParser

MAX_LENGTH = 100000

_INLINE = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u"}
_BLOCK = {"div": "div", "p": "div", "ul": "ul", "ol": "ul", "li": "li"}
_DROP = {"script", "style", "template", "iframe", "object"}
FONTS = ("default", "serif", "mono", "casual")


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.text = ""
        self.stack = []  # (source tag, emitted tag or None)
        self.dropping = 0
        self.formatted = False

    def _newline(self):
        if self.text and not self.text.endswith("\n"):
            self.text += "\n"

    def handle_starttag(self, tag, attrs):
        if tag in _DROP:
            self.dropping += 1
            return
        if tag == "br":
            self.out.append("<br>")
            self.text += "\n"
            return
        emitted = None
        if tag in _INLINE:
            emitted = _INLINE[tag]
            self.out.append(f"<{emitted}>")
            self.formatted = True
        elif tag in _BLOCK:
            emitted = _BLOCK[tag]
            self.out.append(f"<{emitted}>")
            self._newline()
            if emitted == "li":
                self.text += "\u2022 "
            if emitted != "div":
                self.formatted = True
        elif tag in ("font", "span"):
            attrs = dict(attrs)
            font = (attrs.get("face") or "").lower()
            if not font:
                font = (attrs.get("class") or "").replace("ff-", "")
            if font in FONTS:
                emitted = "span"
                self.out.append(f'<span class="ff-{font}">')
                self.formatted = True
        self.stack.append((tag, emitted))

    def handle_endtag(self, tag):
        if tag in _DROP:
            self.dropping = max(0, self.dropping - 1)
            return
        if not any(source == tag for source, _ in self.stack):
            return
        while self.stack:
            source, emitted = self.stack.pop()
            self._close(emitted)
            if source == tag:
                break

    def _close(self, emitted):
        if emitted:
            self.out.append(f"</{emitted}>")
            if emitted in ("div", "ul", "li"):
                self._newline()

    def handle_data(self, data):
        if self.dropping:
            return
        self.out.append(escape(data, quote=False))
        self.text += data.replace("\xa0", " ")


def clean(source):
    """(safe_html, plain_text). safe_html is None when nothing is formatted."""
    source = source or ""
    if not source or len(source) > MAX_LENGTH:
        return None, ""
    parser = _Cleaner()
    parser.feed(source)
    parser.close()
    while parser.stack:
        parser._close(parser.stack.pop()[1])
    plain = parser.text.strip()
    if not plain or not parser.formatted:
        return None, plain
    return "".join(parser.out), plain
