"""The result editor is a small 'Word-like' box (bold, italic, bullets, numbers, alignment). This turns its HTML into
plain blocks the PDF writer can lay out:   {'kind': 'p'|'li'|'h', 'runs': [(text, bold, italic)], 'align', 'num'}"""
import re
from html.parser import HTMLParser


class _P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.runs = [], []
        self.bold = self.ital = 0
        self.align, self.kind, self.num, self.lists = "left", "p", None, []
        self.pending_style = []
        self.in_cell, self.row = False, None

    def _flush(self, force=False):
        txt = "".join(t for t, _, _ in self.runs).strip()
        if txt or force:
            runs = self.runs
            while runs and not runs[0][0].strip():
                runs = runs[1:]
            self.blocks.append({"kind": self.kind, "runs": runs, "align": self.align, "num": self.num})
        self.runs = []

    @staticmethod
    def _style(attrs):
        st = dict(attrs).get("style", "") or ""
        al = re.search(r"text-align:\s*(left|center|right|justify)", st)
        return al.group(1) if al else None, bool(re.search(r"font-weight:\s*(bold|[6-9]00)", st)), bool(re.search(r"font-style:\s*italic", st))

    def handle_starttag(self, tag, attrs):
        al, b, i = self._style(attrs)
        self.pending_style.append((tag, b, i))
        self.bold += b
        self.ital += i
        if tag == "table":
            self._flush()
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.in_cell = True
            self.runs = []
            if tag == "th":
                self.bold += 1
        elif self.in_cell and tag in ("p", "div", "br", "li"):
            if self.runs and self.runs[-1][0] != " ":
                self.runs.append((" ", False, False))
        elif tag in ("b", "strong"):
            self.bold += 1
        elif tag in ("i", "em"):
            self.ital += 1
        elif tag in ("p", "div", "h1", "h2", "h3", "h4"):
            self._flush()
            self.align = al or "left"
            self.kind = "h" if tag.startswith("h") else "p"
            if self.kind == "h":
                self.bold += 1
        elif tag in ("ul", "ol"):
            self._flush()
            self.lists.append([tag, 0])
        elif tag == "li":
            self._flush()
            self.kind = "li"
            self.align = al or "left"
            if self.lists:
                self.lists[-1][1] += 1
                self.num = self.lists[-1][1] if self.lists[-1][0] == "ol" else None
        elif tag == "br":
            self._flush(force=True)

    def handle_endtag(self, tag):
        while self.pending_style and self.pending_style[-1][0] != tag:
            self.pending_style.pop()
        if self.pending_style:
            _, b, i = self.pending_style.pop()
            self.bold -= b
            self.ital -= i
        if tag in ("td", "th"):
            if tag == "th":
                self.bold -= 1
            if self.row is not None:
                self.row.append(self.runs)
            self.runs, self.in_cell = [], False
            return
        if tag == "tr":
            row, self.row = self.row or [], None
            if any("".join(t for t, _, _ in c).strip() for c in row):
                flat = []
                for c in row:
                    flat += c + [("   ", False, False)]
                self.blocks.append({"kind": "row", "cells": row, "runs": flat, "align": "left", "num": None})
            return
        if self.in_cell and tag in ("p", "div", "li"):
            return
        if tag in ("b", "strong"):
            self.bold -= 1
        elif tag in ("i", "em"):
            self.ital -= 1
        elif tag in ("p", "div", "h1", "h2", "h3", "h4", "li"):
            if tag.startswith("h"):
                self.bold -= 1
            self._flush()
            self.kind, self.num, self.align = "p", None, "left"
        elif tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()

    def handle_data(self, data):
        data = re.sub(r"\s+", " ", data.replace("\xa0", " "))
        if data:
            self.runs.append((data, self.bold > 0, self.ital > 0))


def html_to_blocks(html):
    if not html or not html.strip():
        return []
    if "<" not in html:
        return [{"kind": "p", "runs": [(ln, False, False)], "align": "left", "num": None} for ln in html.split("\n")]
    p = _P()
    p.feed(html)
    p._flush()
    return p.blocks


def blocks_to_text(blocks):
    return "\n".join("".join(t for t, _, _ in b["runs"]) for b in blocks)
