#!/usr/bin/env python3
"""Check Markdown section display width and chapter heading numbering."""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from markdown_it.token import Token


MAX_SECTION_WIDTH = 200
NUMBERED_HEADING_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)*)\s+\S")
LEADING_NUMBER_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)*)")
FIRST_CHAPTER_H1_RE = re.compile(r"^1(?:\s+\S|\.(?![0-9]))")
FIRST_CHAPTER_NEXT_RE = re.compile(r"^1(?![0-9]|\.[0-9])")


class SelfTestError(Exception):
    """Raised when a built-in self-test assertion fails."""


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise SelfTestError(message)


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


def _is_document_title(headings: list[tuple[int, int, str]]) -> bool:
    h1_count = sum(1 for _, level, _ in headings if level == 1)
    _, first_level, first_text = headings[0]
    if h1_count != 1 or first_level != 1:
        return False
    if len(headings) == 1:
        return not FIRST_CHAPTER_H1_RE.match(first_text)
    _, next_level, next_text = headings[1]
    if next_level == 2 and FIRST_CHAPTER_NEXT_RE.match(next_text):
        return True
    return not FIRST_CHAPTER_H1_RE.match(first_text)


def check_heading_numbering(tokens: list[Token]) -> list[tuple[int, str]]:
    headings: list[tuple[int, int, str]] = []
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.level == 0:
            level = int(token.tag[1:])
            text = tokens[index + 1].content.strip()
            headings.append((token.map[0] + 1, level, text))

    if not headings:
        return []

    if _is_document_title(headings):
        chapter_headings = headings[1:]
        base_level = 2
    else:
        chapter_headings = headings
        base_level = min(level for _, level, _ in chapter_headings)

    if not chapter_headings:
        return []

    issues: list[tuple[int, str]] = []
    counters: list[int] = []

    for line, level, text in chapter_headings:
        depth = level - base_level + 1
        if depth > len(counters) + 1:
            prev = ".".join(str(n) for n in counters) if counters else "无上级章节"
            issues.append(
                (line, f"{text} 标题层级跳跃（当前 {level} 级，上一章节为 {prev}）")
            )
            while len(counters) < depth - 1:
                counters.append(1)
            counters.append(1)
        elif depth == len(counters) + 1:
            counters.append(1)
        else:
            counters = counters[:depth]
            counters[-1] += 1

        expected = ".".join(str(n) for n in counters)
        match = NUMBERED_HEADING_RE.match(text)
        if match:
            actual = match.group(1)
            if actual != expected:
                issues.append(
                    (line, f"{text} 章节编号为 {actual}，应为 {expected}")
                )
        elif LEADING_NUMBER_RE.match(text):
            issues.append(
                (line, f"{text} 章节编号格式不规范，应以“{expected} ”开头")
            )
        else:
            issues.append(
                (line, f"{text} 缺少章节编号，应以“{expected} ”开头")
            )

    return issues


def check_markdown_text(
    source: str,
    *,
    check_numbering: bool = True,
) -> tuple[int, list[tuple[int, str]]]:
    from markdown_it import MarkdownIt

    tokens = MarkdownIt("commonmark").enable("table").parse(source)
    checked = 0
    issues: list[tuple[int, str]] = []

    for line, heading, width in section_lengths(tokens):
        checked += 1
        if width > MAX_SECTION_WIDTH:
            issues.append(
                (
                    line,
                    f"{heading} 宽度为 {width}，超出 {width - MAX_SECTION_WIDTH}"
                    f"（上限 {MAX_SECTION_WIDTH}）",
                )
            )

    if check_numbering:
        issues.extend(check_heading_numbering(tokens))

    issues.sort(key=lambda item: item[0])
    return checked, issues


def run_self_test() -> None:
    valid_doc = (
        "# 文档标题\n\n"
        "前言不计。\n\n"
        "## 1 第一章\n\n"
        "简短正文。\n\n"
        "### 1.1 第一节\n\n"
        "简短正文。\n\n"
        "#### 1.1.1 子节\n\n"
        "简短正文。\n\n"
        "## 2 第二章\n\n"
        "简短正文。\n"
    )
    checked, issues = check_markdown_text(valid_doc)
    _check(checked == 5 and issues == [], f"标准多级文档应通过，实际：{issues}")

    # 多个一级标题作为第一章、第二章
    h1_chapters = "# 1 第一章\n\n正文。\n\n## 1.1 小节\n\n正文。\n\n# 2 第二章\n\n正文。\n"
    _, issues = check_markdown_text(h1_chapters)
    _check(issues == [], f"多一级标题章节文档应通过，实际：{issues}")

    # 单一级标题以年份、版本号或“1 月”开头，后接二级标题“1 ...”，应视为总标题
    for title in ("# 2026 年度总结", "# 1.0 版本发布说明", "# 1 月工作复盘"):
        doc = f"{title}\n\n## 1 背景\n\n正文。\n\n## 2 结论\n\n正文。\n"
        _, issues = check_markdown_text(doc)
        _check(issues == [], f"总标题「{title}」文档应通过，实际：{issues}")

    # 仅含文档总标题，无下级章节
    _, issues = check_markdown_text("# 仅标题\n\n正文。\n")
    _check(issues == [], f"仅含总标题文档应通过，实际：{issues}")

    # 反例：缺少编号
    _, issues = check_markdown_text("# 标题\n\n## 1 第一章\n\n## 第二章\n")
    _check(len(issues) == 1 and "缺少章节编号" in issues[0][1], f"缺编号未报错：{issues}")

    # 反例：跳号
    _, issues = check_markdown_text("# 标题\n\n## 1 第一章\n\n## 3 第三章\n")
    _check(len(issues) == 1 and "应为 2" in issues[0][1], f"跳号未报错：{issues}")

    # 反例：上级编号不匹配
    _, issues = check_markdown_text("# 标题\n\n## 1 第一章\n\n## 2 第二章\n\n### 1.1 错前缀\n")
    _check(len(issues) == 1 and "应为 2.1" in issues[0][1], f"错前缀未报错：{issues}")

    # 反例：各种不规范编号格式（末尾点、中文顿号/冒号、右括号、缺空格）
    for bad_heading in ("## 1. 第一章", "## 1、第一章", "## 1：第一章", "## 1) 第一章", "## 1第一章"):
        _, issues = check_markdown_text(f"# 标题\n\n{bad_heading}\n")
        _check(
            len(issues) == 1 and "格式不规范" in issues[0][1],
            f"不规范格式「{bad_heading}」未按格式错误报错：{issues}",
        )

    # 反例：跳级标题
    _, issues = check_markdown_text("# 标题\n\n## 1 第一章\n\n#### 1.1.1 跳级\n")
    _check(any("标题层级跳跃" in msg for _, msg in issues), f"跳级标题未报错：{issues}")

    # 跳过章节编号检查
    _, issues = check_markdown_text("# 标题\n\n## 未编号章节\n", check_numbering=False)
    _check(issues == [], f"跳过编号检查时应通过，实际：{issues}")

    # 正文宽度超限仍正常报错
    long_doc = "# 标题\n\n## 1 第一章\n\n" + ("汉" * 101) + "\n"
    _, issues = check_markdown_text(long_doc)
    _check(len(issues) == 1 and "超出 2" in issues[0][1], f"宽度超限未报错：{issues}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="检查 Markdown 每节直属正文的显示宽度与章节编号。"
    )
    parser.add_argument("document", nargs="?", type=Path, help="要检查的 Markdown 文档")
    parser.add_argument(
        "--skip-numbering",
        action="store_true",
        help="跳过章节编号检查，仅检查正文显示宽度",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="运行内置自测用例",
    )
    args = parser.parse_args()

    try:
        import markdown_it  # noqa: F401
    except ModuleNotFoundError:
        parser.exit(2, "缺少 Markdown 解析依赖，请运行 python -m pip install markdown-it-py\n")

    if args.self_test:
        try:
            run_self_test()
        except SelfTestError as error:
            print(f"[self-test] FAIL: {error}", file=sys.stderr)
            return 1
        print("[self-test] PASS")
        if args.document is None:
            return 0

    if args.document is None:
        parser.error("请提供要检查的 Markdown 文档，或使用 --self-test")

    try:
        source = args.document.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        parser.exit(2, f"无法读取 {args.document}：{error}\n")

    check_numbering = not args.skip_numbering
    checked, issues = check_markdown_text(source, check_numbering=check_numbering)
    for line, message in issues:
        print(f"{args.document}:{line}: {message}", file=sys.stderr)

    if issues:
        return 1

    if check_numbering:
        print(
            f"{args.document}：检查 {checked} 节，正文宽度（上限 {MAX_SECTION_WIDTH}）"
            "与章节编号均通过。"
        )
    else:
        print(
            f"{args.document}：检查 {checked} 节，正文宽度均未超过上限 {MAX_SECTION_WIDTH}"
            "（已跳过章节编号检查）。"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
