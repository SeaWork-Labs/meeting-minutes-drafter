#!/usr/bin/env python3
"""
会议纪要标记清除工具（strip_annotations.py）

搜索并批量删除会议纪要中的辅助标记。

用法：
  python strip_annotations.py <文件路径> [-o 输出路径] [--dry-run] [--force] [--mode MODE]

参数：
  -o, --output <路径>   输出到指定路径（默认：原文件名_clean后缀）
  --dry-run             仅预览将被删除的内容，不实际修改
  --force               覆盖原文件（默认不覆盖，输出到 _clean 文件）
  --mode MODE           清除模式（默认 opinion）：
                          opinion — 仅清除【意见来源：XXX】注释
                          pending — 仅清除【待补充：XXX】【待人工复核】【待确认】标记
                          all     — 清除所有标记

支持格式：.md / .txt / .docx（需 python-docx）
"""

import argparse
import re
import sys
from pathlib import Path

__version__ = "1.7.1"

# 各模式对应的输出文案标签
MODE_LABELS = {
    "opinion": "意见来源注释",
    "pending": "待补充/待复核/待确认标记",
    "all": "全部辅助标记",
}

# 匹配【意见来源：XXX】或（意见来源：XXX）
OPINION_PATTERN = re.compile(
    r"[【（(]意见来源[：:][^】）)]*[】）)]"
)

# 匹配【待补充：XXX】或【待补充】或【待人工复核】或【待确认】
PENDING_PATTERN = re.compile(
    r"【待补充[：:]?[^】]*】|【待人工复核】|【待确认】"
)

# 全部标记
ALL_PATTERN = re.compile(
    r"[【（(]意见来源[：:][^】）)]*[】）)]|【待补充[：:]?[^】]*】|【待人工复核】|【待确认】"
)

# 标记删除后可能残留的行尾空格 / 标记紧邻的多余空格
TRAILING_SPACE_RE = re.compile(r"[ \t]+\n")


def _get_pattern(mode: str) -> re.Pattern:
    """根据模式返回对应的正则"""
    if mode == "opinion":
        return OPINION_PATTERN
    elif mode == "pending":
        return PENDING_PATTERN
    elif mode == "all":
        return ALL_PATTERN
    else:
        return OPINION_PATTERN


def strip_text(text: str, dry_run: bool = False, mode: str = "opinion") -> tuple:
    """
    从文本中删除指定类型的标记。
    返回 (处理后文本, 删除数量, 被删除内容列表)
    """
    pattern = _get_pattern(mode)
    matches = pattern.findall(text)
    count = len(matches)

    if dry_run:
        return text, count, matches

    # 删除标记；保留正文原有的多空格（落款/制表对齐等），仅清理行尾残留空格
    cleaned = pattern.sub("", text)
    cleaned = TRAILING_SPACE_RE.sub("\n", cleaned)

    return cleaned, count, matches


def process_text_file(file_path: Path, output_path: Path, dry_run: bool, force: bool, mode: str = "opinion"):
    """处理纯文本/md文件"""
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = file_path.read_text(encoding="gbk", errors="replace")

    cleaned, count, matches = strip_text(text, dry_run, mode)
    label = MODE_LABELS.get(mode, "标记")

    if count == 0:
        print(f"未找到匹配标记（模式：{mode}），无需处理。")
        return

    if dry_run:
        print(f"[预览] 找到 {count} 处{label}：")
        for m in matches:
            print(f"  - {m}")
        print("\n使用不带 --dry-run 参数运行以执行删除。")
        return

    # 确定输出路径
    if output_path:
        target = output_path
    elif force:
        target = file_path
    else:
        target = file_path.with_name(
            file_path.stem + "_clean" + file_path.suffix
        )

    target.write_text(cleaned, encoding="utf-8")
    print(f"已删除 {count} 处{label}。")
    print(f"输出文件：{target}")


def process_docx(file_path: Path, output_path: Path, dry_run: bool, force: bool, mode: str = "opinion"):
    """处理 .docx 文件"""
    try:
        from docx import Document
    except ImportError:
        raise RuntimeError("处理 .docx 需要 python-docx 库（pip install python-docx）")

    pattern = _get_pattern(mode)
    label = MODE_LABELS.get(mode, "标记")
    doc = Document(str(file_path))
    total_count = 0
    all_matches = []

    for para in doc.paragraphs:
        matches = pattern.findall(para.text)
        if matches:
            total_count += len(matches)
            all_matches.extend(matches)
            if not dry_run:
                # 逐 Run 替换以保留段落内格式（加粗/字体等）
                for run in para.runs:
                    if pattern.search(run.text):
                        run.text = pattern.sub("", run.text)
                # 兜底：标记跨多个 Run 时，逐 Run 无法完整匹配，回退到整段替换
                if pattern.search(para.text):
                    para.text = pattern.sub("", para.text).strip()

    if total_count == 0:
        print(f"未找到匹配标记（模式：{mode}），无需处理。")
        return

    if dry_run:
        print(f"[预览] 找到 {total_count} 处{label}：")
        for m in all_matches:
            print(f"  - {m}")
        print("\n使用不带 --dry-run 参数运行以执行删除。")
        return

    if output_path:
        target = output_path
    elif force:
        target = file_path
    else:
        target = file_path.with_name(
            file_path.stem + "_clean" + file_path.suffix
        )

    doc.save(str(target))
    print(f"已删除 {total_count} 处{label}。")
    print(f"输出文件：{target}")


def main():
    parser = argparse.ArgumentParser(
        description="清除会议纪要中的辅助标记（意见来源/待补充/待人工复核/待确认）"
    )
    parser.add_argument("file", help="要处理的文件路径")
    parser.add_argument("-o", "--output", help="输出文件路径", default=None)
    parser.add_argument("--dry-run", action="store_true",
                        help="仅预览，不实际修改")
    parser.add_argument("--force", action="store_true",
                        help="覆盖原文件（默认输出到 _clean 后缀文件）")
    parser.add_argument("--mode", choices=["opinion", "pending", "all"],
                        default="opinion",
                        help="清除模式：opinion=仅意见来源（默认），pending=仅待补充/待复核/待确认，all=全部")
    parser.add_argument("--version", "-V", action="version",
                        version=f"strip_annotations.py {__version__}")
    args = parser.parse_args()

    file_path = Path(args.file)
    if not file_path.exists():
        print(f"错误：文件不存在 - {file_path.name}", file=sys.stderr)
        sys.exit(1)

    if not file_path.is_file():
        print(f"错误：路径不是文件 - {file_path.name}", file=sys.stderr)
        sys.exit(1)

    output_path = Path(args.output) if args.output else None

    if args.force and args.output:
        print("错误：--force 和 --output 不能同时使用", file=sys.stderr)
        sys.exit(1)

    try:
        suffix = file_path.suffix.lower()
        if suffix == ".docx":
            process_docx(file_path, output_path, args.dry_run, args.force, args.mode)
        elif suffix in (".md", ".markdown", ".txt"):
            process_text_file(file_path, output_path, args.dry_run, args.force, args.mode)
        else:
            # 尝试作为纯文本处理
            process_text_file(file_path, output_path, args.dry_run, args.force, args.mode)
    except RuntimeError as e:
        print(f"错误：{e}", file=sys.stderr)
        sys.exit(1)
    except PermissionError:
        print(f"错误：无读取权限 - {file_path.name}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"错误：处理异常 - {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
