#!/usr/bin/env python3
"""
Lightweight repository hygiene checker for agent-personal-rules.

Checks:
1. Required repository files exist.
2. Every README.md section referenced in AGENTS.md ("规则维护" -> "维护流程") exists in README.md.
3. .github/ISSUE_TEMPLATE/rules-feedback.yml has expected required fields.
4. No secret/token patterns or Git merge conflict markers exist in repo files.

Usage:
  python scripts/check_repo.py
  python scripts/check_repo.py --self-test
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

REQUIRED_FILES = (
    "AGENTS.md",
    "README.md",
    ".github/ISSUE_TEMPLATE/rules-feedback.yml",
)

SECRET_PATTERNS = (
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("GitHub classic token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key header", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)

CONFLICT_PATTERN = re.compile(r"(?m)^(<<<<<<< |=======$|>>>>>>> )")


def extract_maintenance_section(agents_text: str) -> tuple[str, str | None]:
    m = re.search(r"(?m)^## [0-9]+ 规则维护\s*$", agents_text)
    if not m:
        return "", "AGENTS.md 缺少「规则维护」章节"
    rest = agents_text[m.start() :]
    next_h2 = re.search(r"(?m)^## [0-9]+ ", rest[len(m.group(0)) :])
    section = rest[: len(m.group(0)) + next_h2.start()] if next_h2 else rest

    sub = re.search(r"(?m)^### [0-9]+\.[0-9]+ 维护流程\s*$", section)
    if not sub:
        return "", "AGENTS.md「规则维护」下缺少「维护流程」子节"
    sub_rest = section[sub.start() :]
    next_h3 = re.search(r"(?m)^### [0-9]+\.[0-9]+ ", sub_rest[len(sub.group(0)) :])
    return (sub_rest[: len(sub.group(0)) + next_h3.start()] if next_h3 else sub_rest), None


def check_repo(repo: Path) -> list[str]:
    issues: list[str] = []

    for rel in REQUIRED_FILES:
        if not (repo / rel).is_file():
            issues.append(f"缺少必需文件: {rel}")
    if issues:
        return issues

    agents_text = (repo / "AGENTS.md").read_text(encoding="utf-8")
    readme_text = (repo / "README.md").read_text(encoding="utf-8")
    form_text = (repo / ".github/ISSUE_TEMPLATE/rules-feedback.yml").read_text(encoding="utf-8")

    # 1. Verify README.md headings referenced in AGENTS.md maintenance workflow exist
    readme_headings = set(
        re.findall(r"(?m)^##\s+(?:[0-9]+(?:\.[0-9]+)*\s+)?(.+?)\s*$", readme_text)
    )
    maint_sec, maint_err = extract_maintenance_section(agents_text)
    if maint_err:
        issues.append(maint_err)
    else:
        bullet_lines = [ln for ln in maint_sec.splitlines() if ln.lstrip().startswith("- ")]
        referenced_sections: list[str] = []
        for ln in bullet_lines:
            # Skip trigger phrase like 用户说“更新规则”
            cleaned = re.sub(r"用户说[“\"][^”\"]+[”\"]", "", ln)
            referenced_sections.extend(re.findall(r"[“\"]([^”\"]+)[”\"]", cleaned))
        if not referenced_sections:
            issues.append("AGENTS.md「规则维护」章节未检测到任何 README 章节引用")
        for ref in referenced_sections:
            if ref not in readme_headings:
                issues.append(
                    f"AGENTS.md 引用了 README.md 章节「{ref}」，但在 README.md 二级标题中未找到"
                )

    # 1b. Verify explicit `README 的“...”` references anywhere in AGENTS.md
    for ref in re.findall(r"README\s*的[“\"]([^”\"]+)[”\"]", agents_text):
        if ref not in readme_headings:
            issues.append(
                f"AGENTS.md 引用了 README.md 章节「{ref}」，但在 README.md 二级标题中未找到"
            )

    # 2. Verify issue template required fields
    for key in (
        "name:",
        "description:",
        "title:",
        "body:",
        "id: situation",
        "id: location",
        "id: suggestion",
    ):
        if key not in form_text:
            issues.append(f"反馈表单缺少必要字段: {key}")

    # 3. Scan repo text files for secrets and merge conflict markers
    self_path = Path(__file__).resolve()
    for path in sorted(repo.rglob("*")):
        if not path.is_file():
            continue
        if ".git" in path.parts:
            continue
        if path.resolve() == self_path:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(repo).as_posix()
        for label, pat in SECRET_PATTERNS:
            if pat.search(content):
                issues.append(f"{rel} 命中疑似敏感信息规则: {label}")
        if CONFLICT_PATTERN.search(content):
            issues.append(f"{rel} 包含未解决的 Git 冲突标记")

    return issues


def run_self_test() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".github/ISSUE_TEMPLATE").mkdir(parents=True)
        good_agents = (
            "# 个人偏好\n\n### 1.3 正式文档\n\n"
            "- **正文长度**：按本规则仓库 README 的“正文长度检查”检查。\n\n"
            "## 5 规则维护\n\n"
            "### 5.1 偏好积累\n\n"
            "- 同意后按 5.2“非README章节名”处理。\n\n"
            "### 5.2 维护流程\n\n"
            "- **修改规则**：按“修改规则”执行。\n"
            "- **同步规则**：用户说“更新规则”时，按“同步已有规则”执行。\n"
        )
        good_readme = "# 说明\n\n## 1 正文长度检查\n\n## 2 修改规则\n\n## 3 同步已有规则\n"
        good_form = (
            "name: 规则反馈\ndescription: x\ntitle: x\nbody:\n"
            "  - id: situation\n  - id: location\n  - id: suggestion\n"
        )
        (root / "AGENTS.md").write_text(good_agents, encoding="utf-8")
        (root / "README.md").write_text(good_readme, encoding="utf-8")
        (root / ".github/ISSUE_TEMPLATE/rules-feedback.yml").write_text(good_form, encoding="utf-8")

        assert check_repo(root) == [], f"Expected pass, got: {check_repo(root)}"

        # Negative test 1: broken README section reference
        (root / "AGENTS.md").write_text(
            "# 个人偏好\n\n## 5 规则维护\n\n### 5.2 维护流程\n\n- **修改规则**：按“不存在章节”执行。\n",
            encoding="utf-8",
        )
        errs = check_repo(root)
        assert any("不存在章节" in e for e in errs), f"Expected missing section error, got: {errs}"

        # Negative test 1b: renamed or missing maintenance workflow subsection
        (root / "AGENTS.md").write_text(
            "# 个人偏好\n\n## 5 规则维护\n\n### 5.1 偏好积累\n\n- 按“修改规则”处理。\n\n"
            "### 5.2 维护操作\n\n- **修改规则**：按“修改规则”执行。\n",
            encoding="utf-8",
        )
        errs = check_repo(root)
        assert any("缺少「维护流程」子节" in e for e in errs), f"Expected missing subsection error, got: {errs}"
        (root / "AGENTS.md").write_text(good_agents, encoding="utf-8")

        # Negative test 1c: broken `README 的“...”` reference outside maintenance section
        (root / "AGENTS.md").write_text(
            good_agents.replace("正文长度检查", "不存在的长度检查"),
            encoding="utf-8",
        )
        errs = check_repo(root)
        assert any("不存在的长度检查" in e for e in errs), f"Expected missing README ref error, got: {errs}"
        (root / "AGENTS.md").write_text(good_agents, encoding="utf-8")

        # Negative test 2: leaked secret
        (root / "README.md").write_text(
            good_readme + "\nkey: ghp_1234567890abcdefghijklmno\n", encoding="utf-8"
        )
        errs = check_repo(root)
        assert any("疑似敏感信息" in e for e in errs), f"Expected secret error, got: {errs}"

        # Negative test 3: merge conflict marker
        (root / "README.md").write_text(good_readme + "\n<<<<<<< HEAD\n", encoding="utf-8")
        errs = check_repo(root)
        assert any("冲突标记" in e for e in errs), f"Expected conflict marker error, got: {errs}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Check agent-personal-rules repository hygiene.")
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Path to repository root (defaults to parent of scripts/).",
    )
    parser.add_argument("--self-test", action="store_true", help="Run built-in positive/negative tests.")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        print("[self-test] PASS")

    issues = check_repo(args.repo)
    if issues:
        print("[check-repo] FAIL")
        for issue in issues:
            print(f"  - {issue}")
        sys.exit(1)
    print("[check-repo] PASS")


if __name__ == "__main__":
    main()
