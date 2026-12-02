#!/usr/bin/env python3
"""
体制内会议纪要质量校验工具（validate_minutes_gov.py）

针对党政机关/国企会议纪要草案进行结构化质量校验：
- 用语合规：正文中"会议XX"表述是否在14词范围内
- 顺序合规：同一议题内是否违反"程序→观点→决策→行动"顺序
- 禁忌合规：是否存在口语化、第一人称、讨论细节
- 完整性：决策议题是否有责任人和时限
- 标记完整：【待选择】【待补充】是否在文末列出
- 首段格式：首段是否为段落形式（非列表）
- 编号一致：编号方式是否与会议类型匹配

用法：
  python validate_minutes_gov.py <文件路径>

支持格式：.md / .txt / .docx（需 python-docx）
"""

import re
import sys
from pathlib import Path

__version__ = "1.7.1"


# === 14词规范用语 ===
STANDARD_TERMS = [
    "会议传达", "会议通报", "会议听取", "会议审议", "会议研究",
    "会议认为", "会议指出", "会议强调",
    "会议原则同意", "会议同意", "会议决定", "会议明确",
    "会议要求", "会议号召",
]

# 用语分类及顺序权重
TERM_ORDER = {
    "会议传达": (1, 1), "会议通报": (1, 2), "会议听取": (1, 3),
    "会议审议": (1, 4), "会议研究": (1, 5),
    "会议认为": (2, 1), "会议指出": (2, 2), "会议强调": (2, 3),
    "会议原则同意": (3, 1), "会议同意": (3, 2),
    "会议决定": (3, 3), "会议明确": (3, 4),
    "会议要求": (4, 1), "会议号召": (4, 2),
}

# 预编译顺序用语匹配（长词优先，保证"会议原则同意"不被"会议同意"抢先）
TERM_ORDER_RE = re.compile(
    "|".join(sorted(TERM_ORDER.keys(), key=len, reverse=True))
)

# 禁忌模式
FORBIDDEN_PATTERNS = [
    (r"领导要求|领导强调|领导指出|领导同意", "口语化：应使用'会议要求/强调/指出/同意'"),
    (r"我们讨论|大家同意|大家认为|我们决定", "口语化/第一人称：应使用'会议'作主语"),
    (r"我认为|我觉得|我建议|我同意", "第一人称：纪要应使用第三人称'会议'视角"),
    (r"发生争执|激烈争论|吵了起来|意见不合", "讨论细节：不得记录讨论过程"),
    (r"[\u4e00-\u9fff]{1,4}(?:说|表示|提到)(?=[：:，。、\s])", "个人化表述：应转化为'会议指出/认为/明确'"),
]

# 责任人/时限信号
RESPONSIBILITY_PATTERN = re.compile(
    r"由.{1,10}(牵头|负责|主办)|.{1,6}(配合|协助|协办)"
)
DEADLINE_PATTERN = re.compile(
    r"于?\d{1,2}月\d{1,2}日前"          # (于)X月X日前
    r"|于?\d{1,2}月底前"                 # (于)X月底前
    r"|\d{1,2}个工作日内"                # X个工作日内
    r"|于.{2,8}前完成"                   # 于XX前完成
    r"|第[一二三四]季度[末底]前"          # 第X季度末/底前
    r"|下[周月][一二三四五六日天]?前"      # 下周X前 / 下月前
    r"|[\u4e00-\u9fff]{2,4}节前"         # 国庆节前 / 元旦前 / 春节前
    r"|年[底末]前"                       # 年底前 / 年末前
    r"|本周[一二三四五六日天]?前"          # 本周X前
)


class ValidationResult:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.info = []

    def error(self, msg: str):
        self.errors.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)

    def add_info(self, msg: str):
        self.info.append(msg)

    @property
    def passed(self) -> bool:
        return len(self.errors) == 0

    def report(self) -> str:
        lines = []
        lines.append("=" * 56)
        lines.append("  体制内会议纪要质量校验报告")
        lines.append("  （14词规范 + 程序→观点→决策→行动）")
        lines.append("=" * 56)
        lines.append("")

        if self.info:
            for item in self.info:
                lines.append(f"  [i] {item}")
            lines.append("")

        if self.errors:
            lines.append(f"  [X] 错误 ({len(self.errors)}):")
            for item in self.errors:
                lines.append(f"      - {item}")
            lines.append("")

        if self.warnings:
            lines.append(f"  [!] 警告 ({len(self.warnings)}):")
            for item in self.warnings:
                lines.append(f"      - {item}")
            lines.append("")

        if self.passed:
            lines.append("  [OK] 校验通过！纪要用语规范、结构合规。")
        else:
            lines.append(f"  [X] 校验未通过，共 {len(self.errors)} 个错误需修复。")

        lines.append("")
        return "\n".join(lines)


def read_file(path: str) -> str:
    """读取文件内容，支持 md/txt/docx

    异常而非 exit：保持函数可测（进程退出会杀死测试运行器），
    由 main() 统一捕获并转为退出码。
    """
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"文件不存在 - {file_path.name}")
    if not file_path.is_file():
        raise IsADirectoryError(f"路径不是文件 - {file_path.name}")

    suffix = file_path.suffix.lower()
    if suffix in (".md", ".markdown", ".txt"):
        # utf-8-sig 自动去除 BOM（兼容体制内老旧系统导出文件）
        return file_path.read_text(encoding="utf-8-sig")
    elif suffix == ".docx":
        try:
            from docx import Document
            doc = Document(str(file_path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except ImportError:
            raise RuntimeError(
                "读取 .docx 需要 python-docx 库（pip install python-docx）"
            )
    else:
        # 尝试作为纯文本读取
        try:
            return file_path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return file_path.read_text(encoding="gbk", errors="replace")


def check_terminology(content: str, result: ValidationResult):
    """检查1：用语合规 - 所有'会议XX'表述是否在14词范围内

    判定策略（三段式，逐层收窄误报）：
    1. 先把 14 词标准用语按最长优先"吃掉"，剩余片段才参与判定；
    2. 对剩余片段取"会议 + 2~4 汉字"，先用白名单滤掉合法词组
       （会议纪要/会议室/会议材料…）；
    3. 再滤掉"会议由/会议的/会议在"这类叙述句碎片——它们后面跟的是
       介词或助词，说明是普通句子而非引导词误用。
    只有通过全部三层的片段才判为非规范用语。
    """
    # 1. 剥离标准用语
    residual = content
    hit_count = 0
    for std in sorted(STANDARD_TERMS, key=len, reverse=True):
        n = residual.count(std)
        if n:
            hit_count += n
            residual = residual.replace(std, "\x00" * len(std))

    # 2. 白名单：本身是合法词组的"会议X"用法
    ALLOWED_NON_TERMS = (
        "会议时间", "会议地点", "会议名称", "会议记录", "会议纪要",
        "会议通知", "会议室", "会议结束", "会议主持", "会议议题",
        "会议材料", "会议召开", "会议出席", "会议列席", "会议筹备",
        "会议现场", "会议内容", "会议程序", "会议纪律", "会议安排",
        "会议期间", "会议决定事项", "会议文件", "会议简报", "会议服务",
        "会议保障", "会议议程", "会议日程", "会议须知", "会议用品",
    )

    # 3. 叙述句碎片：介词/助词/量词收尾，说明是普通句子的一部分
    FRAGMENT_TAILS = ("由", "的", "在", "于", "中", "上", "后", "前", "时",
                      "对", "将", "把", "是", "有", "尚", "也", "均", "共")

    candidates = re.findall(r"会议([\u4e00-\u9fff]{1,4})", residual)
    non_standard = []
    for tail in candidates:
        cand = "会议" + tail
        if any(cand.startswith(allowed) for allowed in ALLOWED_NON_TERMS):
            continue
        # 叙述句碎片（会议+介词/助词/量词/范围词）→ 普通句子的一部分
        if any(cand.startswith("会议" + t) for t in FRAGMENT_TAILS):
            continue
        # 数词/量词开头（如"全部材料""3项议题""全体材料"）→ 修饰语，非引导词
        if re.match(r"会议(全部|全体|所有|各项|有关|相关|本次|上述|该)", cand):
            continue
        if re.match(r"会议\d", cand):
            continue
        non_standard.append(cand)

    if non_standard:
        unique = list(set(non_standard))
        result.error(
            f"用语合规：发现非标准表述 {unique}，"
            f"应替换为14词规范用语"
        )
    else:
        result.add_info(f"用语合规：所有'会议XX'表述均在14词范围内（共{hit_count}处）")


def _is_topic_boundary(para: str) -> bool:
    """检测段落是否为议题切换信号"""
    # 中文编号：一、二、三、……
    if re.match(r"^[一二三四五六七八九十]+、", para):
        return True
    # 阿拉伯数字编号：1. 2. 3. 或 1．2．3．
    if re.match(r"^\d+[.．、]", para):
        return True
    # "议题X：…" 格式（如"议题一：关于XX""议题1：关于XX"）
    if re.match(r"^议题[一二三四五六七八九十\d]+[：:]", para):
        return True
    # "第X项 …" / "第X项议题 …" 格式
    if re.match(r"^第[一二三四五六七八九十\d]+项", para):
        return True
    # "关于……" 引出新议题（标题行，不含逗号句号）
    if re.match(r"^关于.{2,30}", para):
        # 排除非标题用法（如"关于此事，会议认为…"含逗号/句号的是正文句子）
        if not re.search(r"[，。]", para):
            return True
    return False


def check_order(content: str, result: ValidationResult):
    """检查2：顺序合规 - 程序→观点→决策→行动（按议题独立检查）"""
    # 按段落分析
    paragraphs = [p.strip() for p in content.split("\n") if p.strip()]
    last_category = 0  # 0=未开始, 1=程序, 2=观点, 3=决策, 4=行动
    order_violations = []

    for i, para in enumerate(paragraphs):
        # 检测议题切换信号，重置顺序状态
        if _is_topic_boundary(para):
            last_category = 0

        # 预编译正则单次扫描；长词优先，故每段取首个命中即最长匹配
        m = TERM_ORDER_RE.search(para)
        if m:
            term = m.group(0)
            category, _ = TERM_ORDER[term]
            if category < last_category:
                cat_names = {1: "程序", 2: "观点", 3: "决策", 4: "行动"}
                order_violations.append(
                    f"第{i+1}段：'{term}'({cat_names[category]}类)"
                    f"出现在{cat_names[last_category]}类用语之后"
                )
            else:
                last_category = category

    if order_violations:
        for v in order_violations[:3]:  # 最多报3个
            result.error(f"顺序合规：{v}")
    else:
        result.add_info("顺序合规：程序→观点→决策→行动顺序正确")


def check_forbidden(content: str, result: ValidationResult):
    """检查3：禁忌合规 - 口语化/第一人称/讨论细节"""
    violations = []
    for pattern, desc in FORBIDDEN_PATTERNS:
        matches = re.findall(pattern, content)
        if matches:
            violations.append(f"{desc}（发现：{'、'.join(matches[:3])}）")

    if violations:
        for v in violations:
            result.error(f"禁忌合规：{v}")
    else:
        result.add_info("禁忌合规：未发现口语化/第一人称/讨论细节")


def check_completeness(content: str, result: ValidationResult):
    """检查4：完整性 - 决策议题是否有责任人和时限"""
    # 找到所有决策类段落
    decision_terms = ["会议决定", "会议明确", "会议要求"]
    decision_paras = []
    paragraphs = [p.strip() for p in content.split("\n") if p.strip()]

    for i, para in enumerate(paragraphs):
        for term in decision_terms:
            if term in para:
                decision_paras.append((i + 1, para, term))
                break

    missing_resp = []
    missing_deadline = []
    for line_no, para, term in decision_paras:
        if not RESPONSIBILITY_PATTERN.search(para):
            missing_resp.append(f"第{line_no}段（{term}）缺少责任人")
        if not DEADLINE_PATTERN.search(para):
            missing_deadline.append(f"第{line_no}段（{term}）缺少完成时限")

    if missing_resp:
        for m in missing_resp:
            result.warn(f"完整性：{m}")
    if missing_deadline:
        for m in missing_deadline:
            result.warn(f"完整性：{m}")
    if not missing_resp and not missing_deadline:
        result.add_info(f"完整性：{len(decision_paras)}个决策段落均有责任人和时限")


def check_markers(content: str, result: ValidationResult):
    """检查5：标记完整 - 【待选择】【待补充】是否在文末列出"""
    pending_select = content.count("【待选择】")
    pending_fill = content.count("【待补充")

    has_dispute_section = "【争议条款说明】" in content
    has_pending_note = "【待补充" in content

    if pending_select > 0 and not has_dispute_section:
        result.error(
            f"标记完整：正文有{pending_select}处【待选择】，"
            f"但文末缺少【争议条款说明】"
        )
    elif pending_select > 0:
        result.add_info(f"标记完整：{pending_select}处【待选择】已有对应争议说明")

    if pending_fill > 0:
        result.warn(f"标记完整：正文有{pending_fill}处【待补充】，请确认是否已处理")


def check_first_paragraph(content: str, result: ValidationResult):
    """检查6：首段格式 - 是否为段落形式（非列表）"""
    lines = [l for l in content.split("\n") if l.strip()]
    if not lines:
        result.error("首段格式：文件为空")
        return

    # 跳过标题行（以#开头或全大写等）
    body_start = 0
    for i, line in enumerate(lines):
        if line.startswith("#") or line.startswith("×") or "纪要" in line:
            body_start = i + 1
            continue
        break

    if body_start >= len(lines):
        result.warn("首段格式：未找到正文首段")
        return

    first_para = lines[body_start]
    # 检查是否为列表形式（时间：/地点：/出席：）
    list_markers = ["时间：", "地点：", "出席：", "主持人：", "记录人："]
    is_list_form = any(marker in first_para for marker in list_markers)

    if is_list_form:
        result.error(
            "首段格式：首段使用了列表形式（时间：/地点：/出席：），"
            "应改为段落形式融入首句"
        )
    else:
        result.add_info("首段格式：首段为段落形式，符合要求")


def check_numbering(content: str, result: ValidationResult):
    """检查7：编号一致 - 检测编号方式"""
    has_chinese_num = bool(re.search(r"^[一二三四五六七八九十]+、", content, re.MULTILINE))
    has_arabic_num = bool(re.search(r"^\d+[.．、]", content, re.MULTILINE))
    has_paren_num = bool(re.search(r"^[（(][一二三四五六七八九十\d]+[)）]", content, re.MULTILINE))

    if has_paren_num:
        result.warn("编号一致：检测到（一）（二）式多级子标题，纪要一般不使用")

    if has_chinese_num and has_arabic_num:
        result.warn("编号一致：同时存在'一、'和'1.'两种编号方式，请统一")
    elif has_chinese_num:
        result.add_info("编号一致：使用'一、二、三、'中文编号")
    elif has_arabic_num:
        result.add_info("编号一致：使用'1. 2. 3.'阿拉伯数字编号")
    else:
        result.add_info("编号一致：未使用编号（连续段落形式）")


def validate(content: str) -> ValidationResult:
    result = ValidationResult()
    check_terminology(content, result)
    check_order(content, result)
    check_forbidden(content, result)
    check_completeness(content, result)
    check_markers(content, result)
    check_first_paragraph(content, result)
    check_numbering(content, result)
    return result


def main():
    if len(sys.argv) >= 2 and sys.argv[1] in ("--version", "-V"):
        print(f"validate_minutes_gov.py {__version__}")
        sys.exit(0)

    if len(sys.argv) < 2:
        print("用法：python validate_minutes_gov.py <会议纪要文件>", file=sys.stderr)
        print("", file=sys.stderr)
        print("对体制内会议纪要草案进行质量校验，检查：", file=sys.stderr)
        print("  1. 用语合规（14词规范）", file=sys.stderr)
        print("  2. 顺序合规（程序→观点→决策→行动）", file=sys.stderr)
        print("  3. 禁忌合规（口语化/第一人称/讨论细节）", file=sys.stderr)
        print("  4. 完整性（责任人+时限）", file=sys.stderr)
        print("  5. 标记完整（【待选择】【待补充】）", file=sys.stderr)
        print("  6. 首段格式（段落形式，非列表）", file=sys.stderr)
        print("  7. 编号一致（编号方式统一）", file=sys.stderr)
        print("", file=sys.stderr)
        print("支持格式：.md / .txt / .docx", file=sys.stderr)
        sys.exit(1)

    file_path = sys.argv[1]
    try:
        content = read_file(file_path)
    except (FileNotFoundError, IsADirectoryError, PermissionError) as e:
        print(f"错误：{e}", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"错误：{e}", file=sys.stderr)
        sys.exit(1)

    result = validate(content)
    print(result.report())
    sys.exit(0 if result.passed else 1)


if __name__ == "__main__":
    main()
