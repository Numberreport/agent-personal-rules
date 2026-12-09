#!/usr/bin/env python3
"""Check the length of the direct body of each Markdown section."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from markdown_it.token import Token


MAX_SECTION_LENGTH = 150
WORD_PATTERN = re.compile(r"[A-Za-z0-9]+(?:[-_./][A-Za-z0-9]+)*|[^\W\d_]")
HTML_LINE_BREAK = re.compile(r"<br(?=[\s/>])", re.IGNORECASE)


def count_words(text: str) -> int:
    return len(WORD_PATTERN.findall(text))


def section_lengths(tokens: list[Token]) -> Iterator[tuple[int, str, int]]:
    heading = None
    length = 0
    in_table = False

    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.level == 0:
            if heading is not None:
                yield (*heading, length)
            heading = (token.map[0] + 1, tokens[index + 1].content)
            length = 0
        elif token.type == "table_open":
            in_table = True
        elif token.type == "table_close":
            in_table = False
        elif token.type == "inline" and heading is not None and not in_table:
            previous = tokens[index - 1]
            if previous.type == "heading_open" and previous.level == 0:
                continue
            parts: list[str] = []
            for child in token.children or ():
                if child.type in {"text", "code_inline"}:
                    parts.append(child.content)
                elif child.type in {"softbreak", "hardbreak", "image"} or (
                    child.type == "html_inline" and HTML_LINE_BREAK.match(child.content)
                ):
                    parts.append(" ")
            length += count_words("".join(parts))

    if heading is not None:
        yield (*heading, length)


def main() -> int:
    parser = argparse.ArgumentParser(description="检查每节直属正文的字数。")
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
    for line, heading, length in section_lengths(tokens):
        checked += 1
        if length > MAX_SECTION_LENGTH:
            failures += 1
            print(
                f"{document}:{line}: {heading} 有 {length} 字，"
                f"超出 {length - MAX_SECTION_LENGTH} 字（上限 {MAX_SECTION_LENGTH}）",
                file=sys.stderr,
            )

    if failures:
        return 1
    print(f"{document}：检查 {checked} 节，均未超过 {MAX_SECTION_LENGTH} 字。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
