#!/usr/bin/env python3
"""
多格式文本提取工具（extract.py）

从 docx / md / pdf / txt 文件中提取文本，输出 JSON 到 stdout。

用法：
  python extract.py <文件路径>

输出 JSON 结构：
{
  "file_type": "docx|md|pdf|txt",
  "raw_text": "纯文本全文",
  "paragraphs": ["段落1", ...],
  "success": true,
  "error": null
}

依赖：
  - docx 提取：python-docx
  - pdf 提取：pdfplumber（优先）或 PyMuPDF（fitz）
"""

import json
import sys
from pathlib import Path

__version__ = "1.7.1"

# 文件大小上限（50MB），防止超大文件导致内存溢出
MAX_FILE_SIZE = 50 * 1024 * 1024

# ---------------------------------------------------------------------------
# 转写稿元信息块检测（v1.7.1）
# ---------------------------------------------------------------------------
# 语音转写工具（含"智能总结"类输出）产出的文字稿，正文前后常附带元信息块。
# 这些内容不是会议记录本体，需在起草前剥离。
# 本模块只做"检测并定位"，不擅自删除——由 Agent 依据 SKILL.md Step 1 规则处置。

META_LABEL_KEYWORDS = (
    # 录音信息
    "录音信息", "录音时长", "录音时间", "录音总结", "文件大小",
    # 基础信息
    "会议时长", "时长", "参与人数", "参会人数", "发言人", "说话人", "内容类型",
    # 章节概要
    "章节概要", "内容摘要", "AI总结", "AI 总结", "智能总结", "要点提炼", "录音概要",
)

# 转写声明类：出现在句中即可命中（如「本内容由 XX 转写」），做包含匹配
META_DECLARATION_KEYWORDS = (
    "转写", "由AI生成", "由 AI 生成", "仅供参考",
)

# 会议叙述动词：出现即说明已进入会议记录正文
MEETING_VERBS = (
    "听取", "审议", "研究", "传达", "通报", "认为", "指出",
    "强调", "同意", "决定", "明确", "要求", "号召", "主持",
)

# 元信息行判定：键值对短行
_META_LINE_RE = None
# Markdown 标题行：# / ## / ### / #### ...，标题文字为元信息标签
_MD_HEADING_RE = None
# Markdown 列表项：- **键**：值 / * 键：值 / - 键：值
_MD_BULLET_RE = None


def _get_meta_line_re():
    global _META_LINE_RE
    if _META_LINE_RE is None:
        import re
        # 允许中英文冒号，键 1-8 字，值不超过 40 字
        _META_LINE_RE = re.compile(r"^[\u4e00-\u9fffA-Za-z ]{1,8}[：:]\s*\S.{0,40}$")
    return _META_LINE_RE


def _get_md_heading_re():
    global _MD_HEADING_RE
    if _MD_HEADING_RE is None:
        import re
        _MD_HEADING_RE = re.compile(r"^#{1,6}\s*(.+?)\s*$")
    return _MD_HEADING_RE


def _get_md_bullet_re():
    global _MD_BULLET_RE
    if _MD_BULLET_RE is None:
        import re
        # - **键**：值  或  - 键：值  或  * 键: 值（值长度不限，只要求是单行）
        _MD_BULLET_RE = re.compile(
            r"^[-*+]\s*(?:\*\*)?([\u4e00-\u9fffA-Za-z ]{1,10})(?:\*\*)?\s*[：:]\s*\S.*$"
        )
    return _MD_BULLET_RE


def _strip_md_decoration(s: str) -> str:
    """剥离 Markdown 标题标记、emoji 与装饰符号，返回纯标签文字。"""
    import re
    # 去 # 标题标记
    s = re.sub(r"^#{1,6}\s*", "", s)
    # 去 ** 加粗
    s = s.replace("**", "")
    # 去前导 emoji / 符号 / 空白
    s = re.sub(r"^[\s\W_]+", "", s, flags=re.UNICODE)
    return s.strip()


def _meta_label_hit(s: str) -> bool:
    """判断字符串是否为元信息标签（含 Markdown 装饰容忍）。"""
    candidates = [s, _strip_md_decoration(s)]
    for cand in candidates:
        bare = cand.rstrip("：: ").strip()
        if not bare:
            continue
        for k in META_LABEL_KEYWORDS:
            if cand.startswith(k) or bare == k or bare.startswith(k):
                return True
    return False


def _is_meta_line(line: str) -> bool:
    """单行是否为元信息行（支持纯文本与 Markdown 两种形态）。"""
    s = line.strip()
    if not s:
        return False
    # 含会议叙述动词 → 已进入正文，不是元信息
    if any(v in s for v in MEETING_VERBS):
        return False

    is_md = s.startswith(("#", "-", "*", "+")) or s.startswith("![")

    # 转写声明类：句中包含即可（如「本内容由 XX 转写」）
    if not is_md and any(k in s for k in META_DECLARATION_KEYWORDS):
        return True

    # Markdown 标题行：#### 录音信息 / ### 📑 智能总结
    m = _get_md_heading_re().match(s)
    if m:
        return _meta_label_hit(m.group(1))
    # Markdown 列表项：- **录音时间**：2026-09-04 14:54:58
    m = _get_md_bullet_re().match(s)
    if m:
        return _meta_label_hit(m.group(1))

    # 以下为纯文本判定：长句（> 40 字）不是元信息行
    if len(s) > 40:
        return False
    # 纯文本标签行（标签本身即算，不要求带值，如「章节概要」「要点提炼：」）
    if _meta_label_hit(s):
        return True
    # 纯文本键值对短行
    return bool(_get_meta_line_re().match(s))


def detect_meta_blocks(text: str, min_run: int = 3):
    """检测文字稿中的元信息块。

    Args:
        text: 待检测的纯文本
        min_run: 连续多少行短键值对才算一个块（默认 3）

    Returns:
        dict:
          - blocks: [{"start": int, "end": int, "lines": [...]}, ...] 行号闭区间
          - count: 块数量
          - stripped_line_count: 涉及的总行数
    """
    lines = text.split("\n")

    blocks = []
    i = 0
    n = len(lines)
    while i < n:
        if _is_meta_line(lines[i]):
            j = i
            while j + 1 < n and (_is_meta_line(lines[j + 1]) or not lines[j + 1].strip()):
                j += 1
            # 回收尾部空行
            while j > i and not lines[j].strip():
                j -= 1
            if (j - i + 1) >= min_run:
                blocks.append({
                    "start": i,
                    "end": j,
                    "lines": [ln.strip() for ln in lines[i:j + 1] if ln.strip()],
                })
                i = j + 1
                continue
        i += 1

    return {
        "blocks": blocks,
        "count": len(blocks),
        "stripped_line_count": sum(len(b["lines"]) for b in blocks),
    }


def strip_meta_blocks(text: str, min_run: int = 3):
    """剥离元信息块，返回 (clean_text, meta_info)。

    clean_text 保留未命中区块的全部原文，仅在命中区块处删除对应行。
    """
    info = detect_meta_blocks(text, min_run=min_run)
    if not info["blocks"]:
        return text, info

    lines = text.split("\n")
    drop = set()
    for b in info["blocks"]:
        for k in range(b["start"], b["end"] + 1):
            drop.add(k)
    kept = [ln for idx, ln in enumerate(lines) if idx not in drop]
    clean = "\n".join(kept)
    return clean, info


def extract_docx(file_path: Path) -> dict:
    """从 .docx 文件提取文本（按文档原序交错提取段落和表格）"""
    try:
        from docx import Document
        from docx.oxml.ns import qn
    except ImportError:
        return {
            "file_type": "docx",
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": "需要 python-docx 库（pip install python-docx）",
        }

    try:
        doc = Document(str(file_path))
        paragraphs = []

        def _extract_element(elem):
            """从单个 XML 元素提取文本（段落或表格）"""
            if elem.tag == qn('w:p'):
                # 提取段落文本（合并所有 run 中的 w:t）
                text = ''.join(
                    t.text for t in elem.findall('.//' + qn('w:t'))
                    if t.text
                )
                if text.strip():
                    paragraphs.append(text.strip())
            elif elem.tag == qn('w:tbl'):
                # 提取表格，保持其在文档中的原始位置
                table_lines = ["[TABLE_START]"]
                for row in elem.findall('.//' + qn('w:tr')):
                    cells = []
                    for cell in row.findall('.//' + qn('w:tc')):
                        cell_text = ''.join(
                            t.text for t in cell.findall('.//' + qn('w:t'))
                            if t.text
                        )
                        cells.append(cell_text.strip().replace("\n", " "))
                    table_lines.append("| " + " | ".join(cells) + " |")
                table_lines.append("[TABLE_END]")
                paragraphs.extend(table_lines)

        # 按文档 body 子元素原序遍历，交错提取段落/表格/内容控件
        for child in doc.element.body:
            if child.tag == qn('w:sdt'):
                # <w:sdt> 内容控件：体制内公文模板广泛使用，需递归提取内部元素
                sdt_content = child.find(qn('w:sdtContent'))
                if sdt_content is not None:
                    for inner in sdt_content:
                        _extract_element(inner)
            else:
                _extract_element(child)

        raw_text = "\n".join(paragraphs)
        return {
            "file_type": "docx",
            "raw_text": raw_text,
            "paragraphs": paragraphs,
            "success": True,
            "error": None,
        }
    except Exception as e:
        return {
            "file_type": "docx",
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": f"docx 提取失败：{e}",
        }


def extract_markdown(file_path: Path) -> dict:
    """从 .md / .markdown 文件提取文本"""
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = file_path.read_text(encoding="gbk", errors="replace")

    # 按空行分段，标题/列表行独立成段
    paragraphs = []
    current_block = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            if current_block:
                paragraphs.append("\n".join(current_block))
                current_block = []
        elif stripped.startswith("#") or stripped.startswith(("-", "*", "•")):
            if current_block:
                paragraphs.append("\n".join(current_block))
                current_block = []
            paragraphs.append(stripped)
        else:
            current_block.append(stripped)
    if current_block:
        paragraphs.append("\n".join(current_block))

    return {
        "file_type": "md",
        "raw_text": text,
        "paragraphs": paragraphs,
        "success": True,
        "error": None,
    }


def extract_txt(file_path: Path) -> dict:
    """从 .txt 文件提取文本"""
    try:
        text = file_path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        text = file_path.read_text(encoding="gbk", errors="replace")

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [line.strip() for line in text.split("\n") if line.strip()]

    return {
        "file_type": "txt",
        "raw_text": text,
        "paragraphs": paragraphs,
        "success": True,
        "error": None,
    }


def extract_pdf(file_path: Path) -> dict:
    """从 .pdf 文件提取文本，优先 pdfplumber，fallback PyMuPDF"""
    # 尝试 pdfplumber
    try:
        import pdfplumber

        text_parts = []
        with pdfplumber.open(str(file_path)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text_parts.append(page_text)

        if text_parts:
            raw_text = "\n".join(text_parts)
            paragraphs = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
            return {
                "file_type": "pdf",
                "raw_text": raw_text,
                "paragraphs": paragraphs,
                "success": True,
                "error": None,
            }
    except ImportError:
        pass  # pdfplumber 未安装，尝试 PyMuPDF fallback
    except Exception:
        pass  # pdfplumber 解析失败，尝试 PyMuPDF fallback

    # fallback: PyMuPDF (fitz)
    try:
        import fitz

        text_parts = []
        doc = fitz.open(str(file_path))
        for page in doc:
            text_parts.append(page.get_text())
        doc.close()

        if text_parts:
            raw_text = "\n".join(text_parts)
            paragraphs = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
            return {
                "file_type": "pdf",
                "raw_text": raw_text,
                "paragraphs": paragraphs,
                "success": True,
                "error": None,
            }
    except ImportError:
        return {
            "file_type": "pdf",
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": "需要 pdfplumber 或 PyMuPDF 库（pip install pdfplumber 或 pip install PyMuPDF）",
        }
    except Exception as e:
        return {
            "file_type": "pdf",
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": f"pdf 提取失败：{e}",
        }

    # 兜底：两个库都成功导入但未提取到文本（可能是扫描件）
    return {
        "file_type": "pdf",
        "raw_text": "",
        "paragraphs": [],
        "success": False,
        "error": "pdf 提取失败：未能从文件中提取到文本（可能是扫描件，需先OCR）",
    }


def main():
    if len(sys.argv) >= 2 and sys.argv[1] in ("--version", "-V"):
        print(f"extract.py {__version__}")
        sys.exit(0)

    if len(sys.argv) < 2:
        print("用法：python extract.py <文件路径>", file=sys.stderr)
        print("支持格式：.docx / .md / .markdown / .pdf / .txt", file=sys.stderr)
        sys.exit(1)

    file_path = Path(sys.argv[1])
    if not file_path.exists():
        result = {
            "file_type": file_path.suffix.lstrip("."),
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": f"文件不存在：{file_path.name}",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(1)

    if not file_path.is_file():
        result = {
            "file_type": "",
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": f"路径不是文件：{file_path.name}",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(1)

    # 文件大小检查（防止超大文件导致内存溢出）
    try:
        file_size = file_path.stat().st_size
        if file_size > MAX_FILE_SIZE:
            result = {
                "file_type": file_path.suffix.lstrip("."),
                "raw_text": "",
                "paragraphs": [],
                "success": False,
                "error": f"文件过大（{file_size // 1024 // 1024}MB，上限50MB），请拆分后重试",
            }
            print(json.dumps(result, ensure_ascii=False, indent=2))
            sys.exit(1)
    except OSError as e:
        result = {
            "file_type": file_path.suffix.lstrip("."),
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": f"无法访问文件：{e}",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(1)

    try:
        suffix = file_path.suffix.lower()
        if suffix == ".docx":
            result = extract_docx(file_path)
        elif suffix in (".md", ".markdown"):
            result = extract_markdown(file_path)
        elif suffix == ".txt":
            result = extract_txt(file_path)
        elif suffix == ".pdf":
            result = extract_pdf(file_path)
        else:
            result = {
                "file_type": suffix.lstrip("."),
                "raw_text": "",
                "paragraphs": [],
                "success": False,
                "error": f"不支持的文件格式：{suffix}（支持 .docx / .md / .pdf / .txt）",
            }
    except PermissionError:
        result = {
            "file_type": file_path.suffix.lstrip("."),
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": f"无读取权限：{file_path.name}",
        }
    except Exception as e:
        result = {
            "file_type": file_path.suffix.lstrip("."),
            "raw_text": "",
            "paragraphs": [],
            "success": False,
            "error": f"处理异常：{e}",
        }

    # 空内容检测：raw_text 过短且有效段落过少时视为提取失败
    if result["success"]:
        # 过滤掉表格标记行，仅统计实际内容段落
        content_paras = [
            p for p in result.get("paragraphs", [])
            if p not in ("[TABLE_START]", "[TABLE_END]") and not p.startswith("| ")
        ]
        raw_len = len(result["raw_text"].strip())
        if raw_len < 50 and len(content_paras) < 3:
            result["success"] = False
            result["error"] = (
                f"提取内容过少（{raw_len}字符/{len(content_paras)}段），"
                "可能为空文件或格式异常，请检查原始文件"
            )

    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
