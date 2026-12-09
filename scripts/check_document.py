#!/usr/bin/env python3
"""Check the display width of the direct body of each Markdown section."""

from __future__ import annotations

import argparse
import sys
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from markdown_it.token import Token


MAX_SECTION_WIDTH = 200


def display_width(text: str) -> int:
    width = 0
    for ch in text:
        if ch.isspace():
            continue
        width += 2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1
    return width


def section_lengths(tokens: list[Token]) -> Iterator[tuple[int, str, int]]:
    heading = None
    width = 0
    in_table = False

    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.level == 0:
            if heading is not None:
                yield (*heading, width)
            heading = (token.map[0] + 1, tokens[index + 1].content)
            width = 0
        elif token.type == "table_open":
            in_table = True
        elif token.type == "table_close":
            in_table = False
        elif token.type == "inline" and heading is not None and not in_table:
            previous = tokens[index - 1]
            if previous.type == "heading_open" and previous.level == 0:
                continue
            for child in token.children or ():
                if child.type in {"text", "code_inline"}:
                    width += display_width(child.content)

    if heading is not None:
        yield (*heading, width)


def main() -> int:
    parser = argparse.ArgumentParser(description="检查每节直属正文的显示宽度。")
    parser.add_argument("document", type=Path, help="要检查的 Markdown 文档")
    document = parser.parse_args().document

    try:
        from markdown_it import MarkdownIt
    except ModuleNotFoundError:
        parser.exit(2, "缺少 Markdown 解析依赖，请运行 python -m pip install markdown-it-py\n")

    try:
        source = document.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        parser.exit(2, f"无法读取 {document}：{error}\n")

    tokens = MarkdownIt("commonmark").enable("table").parse(source)
    checked = 0
    failures = 0
    for line, heading, width in section_lengths(tokens):
        checked += 1
        if width > MAX_SECTION_WIDTH:
            failures += 1
            print(
                f"{document}:{line}: {heading} 宽度为 {width}，"
                f"超出 {width - MAX_SECTION_WIDTH}（上限 {MAX_SECTION_WIDTH}）",
                file=sys.stderr,
            )

    if failures:
        return 1
    print(f"{document}：检查 {checked} 节，均未超过上限 {MAX_SECTION_WIDTH}。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
