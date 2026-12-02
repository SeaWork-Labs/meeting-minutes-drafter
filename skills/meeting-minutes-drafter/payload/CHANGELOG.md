# 更新日志（Changelog）

## v1.7.1 — 2026-10-14

### 新增

- **转写稿元信息块剥离规则（P1，Step 1）**：语音转写工具（含"智能总结"类输出）常在正文前后附带录音信息、章节概要、参与人数、AI 总结等元信息块。原版无处理规则，这类内容会被误判为议题内容并污染纪要正文。新增强制剥离小节：给出需剥离的 4 类元信息（录音信息/基础信息/章节概要/转写声明）、4 条判定规则（结构优先→标记次之→终止条件→不确定不剥离）与剥离后动作（仅移除、记录数量、Step 7 披露）。
- **非会议内容识别与剔除规则（P2，Step 3）**：明确闲聊寒暄、离题讨论、重复发言、纯背景铺陈四类噪声的剔除/合并判据，判据为"是否服务于程序→观点→决策→行动链条"。
- **处理过程摘要披露（P2，Step 7）**：非会议内容剔除 > 3 段时输出"已过滤 N 段非会议内容"；元信息块剔除 ≥ 1 处时输出"已剥离 N 处转写稿元信息"。未达阈值静默处理，不打扰用户。
- **督办表脚注汇总（P3，Step 6）**：督办表末尾强制追加"共 X 项待补充时限，Y 项待补充责任人"统计脚注，X/Y 由表格实际内容统计；均为 0 时省略。

### 变更

- **议题截断阈值放宽（P2，Step 2.5）**：原规则"议题数 > 10 仅展示前 5 项"阈值过低，一次扩大会议常见 8–14 项议题，会误触发截断。调整为 **> 15 时展示前 8 项**，并补充阈值说明。

### 说明

- 版本号同步至 1.7.1（SKILL.md / `_skillhub_meta.json` / README / 3 个脚本 `__version__`）。
- v1.7.0 的端到端测试报告、优化方案文档保留 v1.7.0 标识，属历史交付物，不随版本升级改写。

## v1.7.0 — 2026-10-14

### 修复（端到端测试发现）

- **`validate_minutes_gov.py` 用语校验误报（P0）**：`check_terminology` 用贪心正则截取「会议+最多4字」，导致正常叙述句被判为非规范用语。真实会议纪要实测报出 5 处误报：`会议由集团工`（来自「会议由…主持」）、`会议室召开第`、`会议材料审核`、`会议全部材料`、`会议尚有`。该误报会误导 Agent 对合规纪要作无意义改写。
  - 修复：改为三段式判定——① 先剥离 14 词标准用语（最长优先）；② 白名单过滤 30 个合法词组（会议纪要/会议室/会议材料等）；③ 过滤介词助词量词收尾的叙述碎片与范围修饰语
  - 效果：36 处标准用语全部正确识别，误报归零；新增 2 个回归测试
- **`validate_minutes_gov.py` 函数内 `sys.exit`（P0）**：`read_file()` 内 5 处直接退出进程，导致函数无法单测（进程退出会杀死测试运行器）。改为抛 `FileNotFoundError`/`IsADirectoryError`/`RuntimeError`，由 `main()` 统一捕获
- **`validate_minutes_gov.py` 用语前缀匹配过宽（P1）**：原 `std.startswith(term)` 双向匹配使「会议原」被误判为合规。改为最长标准用语匹配
- **`strip_annotations.py` 空白压缩过度（P2）**：原 `re.sub(r"  +", " ")` 会压缩正文中正常的多空格（如落款行制表对齐）。收窄为仅清理标记删除后的行尾空格

### 新增

- **确认点①置信度分流（P0）**：标题行同时命中「次数/届次」+ 类型关键词（如「第20次总经理办公会」）时判定为高置信，**自动跳过确认点①**，解决批量/自动化场景的交互阻断。支持用户声明「批量处理，无需确认」全程免交互
- **三脚本 `--version` / `-V` 参数**：输出脚本版本号，便于确认运行版本
- **`requirements-dev.txt`**：锁定 python-docx / pdfplumber / pytest 实测通过版本，解决测试环境无法一键复现的问题
- **单元测试 15 → 21**：新增 `TestLongerTermWinsInOrderCheck`、`TestTerminologyPartialPrefixRejected`、`TestReadFileRaisesInsteadOfExit`（2 例）、`TestTerminologyNoFalsePositives`（2 例，E2E 回归防护）

### 变更

- **上游音频联动去硬编码**：`SKILL.md` 中 3 处写死的上游技能名改为通用表述（「使用语音转写工具」），不再依赖未经验证的外部技能名
- **作者署名**：统一为 `豚豚`
- **个人信息脱敏**：清除 `CHANGELOG.md`、`journal/` 中的真实组织名称与内部公文编号（详情见脱敏记录）
- **`AGENTS.md`**：更新脚本表（补 `requirements-dev.txt` 与 `--version`）、刷新已知待办（原两项 P3 已完成，替换为新增 P3）
- **`validate_minutes_gov.py` 顺序检查性能**：`check_order` 从「每段遍历 14 词做 `in` 判断」改为预编译合并正则单次扫描

### 端到端测试

- 数据源：得到大脑（Get笔记）平台近半年单位工会会议记录 2 份（工会委员会第19次/第20次扩大会议）
- 结果：7 项验证标准 × 2 份样本 = **14/14 全部通过**
- 验证结论：置信度免交互生效、抗噪识别达标（成功排除 25% 餐饮闲聊干扰）、校验器误报已修复
- 测试报告：`20261014-【WB】meeting-minutes-drafter v1.7.0 端到端测试报告.md`

---

## v1.6.0 — 2026-07-23

### 重构（纯技术债清理，功能不变）

- **SKILL.md 瘦身**（1442行→1005行，-30%）：
  - 四类会议模板 + 排版规格 + 头尾格式拆至 `references/templates.md`
  - 输入→输出完整示例拆至 `references/examples.md`
  - frontmatter description 从 ~70 行压缩至 5 行
  - 非正式模式触发改为自然语言条件（原 `mode: informal` 不可操作）
  - gov-doc-format 检测增加 QoderWork 环境具体路径
- **新增单元测试**（`tests/`，pytest 风格，15 个 test case）：
  - `test_extract.py`：sdt 提取、md 分段、格式不支持、空文件、BOM
  - `test_strip_annotations.py`：三种 mode、无匹配、周围文本保留
  - `test_validate_minutes_gov.py`：合规通过、非标准用语、顺序违规、禁忌、议题边界重置
- **目录重构**：
  - 新建 `archive/`：历史 zip（v1.0.2~v1.4）+ 3 份对抗性审查报告
  - 新建 `journal/`：开发过程记录（公众号文章、KIMI zip、需求文档），加入 .gitignore
  - 删除 `agents-v1.0.3/`（过期 openai.yaml）
  - 冗余研究文档去重（仅保留 `references/会议纪要用语规范研究-v1.0.3.md`）
- **元数据修复**：
  - `_skillhub_meta.json` 版本同步 + description/tags 更新
  - SKILL.md / README references 文件名引用修正
  - `validate_minutes_gov.py` 禁忌正则从字面量 `XX说` 修正为通用模式
- **新增 AGENTS.md**：项目约定、发布流程、核心规则、目录结构
- **.gitignore 扩充**：`__pycache__/`、`.workbuddy/`、`会议纪要-SKILL训练/`、`journal/`

---

## v1.5.0 — 2026-07-20

### 修复（对抗性审查报告 v1.4.0 全部 4 项问题）

- **extract_docx 支持 `<w:sdt>` 内容控件（N-01，中）**：体制内公文模板广泛使用 Word 内容控件（Structured Document Tag），v1.4 的 body 遍历仅处理 `<w:p>` 和 `<w:tbl>`，导致模板内文本丢失。现新增 `<w:sdt>` → `<w:sdtContent>` 递归提取，确保基于模板创建的会议记录内容完整提取
- **strip_annotations 逐 Run 替换保留格式（N-02，低）**：`para.text` setter 会销毁段落内所有 Run 格式。改为逐 Run 正则替换，保留加粗/字体等混合格式；标记跨 Run 时自动回退到整段替换
- **README 增加解压兼容性说明（N-03，低）**：Git Bash 等老旧 unzip 工具不支持 UTF-8 文件名标志位，README 中增加 Python zipfile 解压命令指引
- **CHANGELOG 补充私有函数移除说明（N-04，低）**：v1.4 将 `_extract_docx_tables()` 内联重构为 `_extract_element()` 嵌套函数，此处明确记录

### 变更
- `extract.py`：提取逻辑重构为 `_extract_element()` 嵌套函数，支持 `<w:p>`/`<w:tbl>`/`<w:sdt>` 三种元素类型
- `strip_annotations.py`：docx 标记清除改为逐 Run 操作 + 跨 Run 兜底

---

## v1.4.0 — 2026-07-20

### 修复（对抗性审查报告 v1.3.0 全部 16 项问题）

**高严重度（2项）：**
- **zip 包中文文件名乱码（L-01/C-01）**：改用 Python zipfile 模块打包，设置 UTF-8 文件名标志位（flag_bits |= 0x800），解决 macOS/Linux 解压后 references/ 目录文件名乱码问题
- **strip_annotations.py 输出文案硬编码（E-01）**：`--mode pending/all` 时输出信息不再固定显示"意见来源注释"，改为根据实际模式显示对应标签（意见来源注释/待补充标记/全部辅助标记）

**中严重度（9项）：**
- **extract.py 表格顺序错位（L-02）**：重写 `extract_docx()`，改为遍历 `doc.element.body` 子元素按 `<w:p>` 和 `<w:tbl>` 原序交错提取，表格不再被追加到文末
- **议题边界检测不完整（L-03）**：`_is_topic_boundary()` 新增"议题X：""第X项"两种体制内常见格式
- **"关于XX"边界匹配过窄（L-04）**：放宽尾部关键词限制，任意"关于XX"标题行（不含逗号句号）均视为议题边界
- **extract_pdf 不可达死代码（L-05）**：重构 fallback 逻辑，末尾兜底 return 现为有效代码路径（两库均导入但未提取到文本时触发）
- **输入文件无大小限制（S-01）**：extract.py 新增 50MB 文件大小上限检查
- **PENDING_PATTERN 遗漏【待确认】（C-03）**：`--mode pending` 和 `--mode all` 现在可清除【待确认】标记
- **strip process_docx 中 sys.exit(1)（E-02）**：改为 raise RuntimeError，由 main() 统一捕获处理
- **extract.py main() 无外层异常捕获（E-03）**：新增 PermissionError 和通用 Exception 捕获，输出结构化 JSON 错误
- **read_file 无 PermissionError 处理（E-04）**：validate_minutes_gov.py 的 read_file() 新增权限错误友好提示

**低严重度（5项）：**
- **空检测增强（L-06）**：除 raw_text 长度外，同时检查有效内容段落数（过滤表格标记行），双条件判定
- **read_file 错误类型区分（S-02）**：新增 is_file() 检查，区分文件不存在/路径为目录/无权限三种情况
- **研究文档版本说明（C-02）**：README.md 加注研究文档内容自 v1.2 后无变更，文件名保持不变
- **UTF-8 BOM 支持（C-04）**：所有脚本的文本读取改用 `utf-8-sig` 编码，自动去除 BOM（兼容体制内老旧系统导出文件）
- **extract_pdf except 注释（E-05）**：为 `except Exception: pass` 添加说明注释，明确 fallback 意图

---

## v1.3.0 — 2026-07-20

### 修复（对抗性审查报告 P0/P1/P2 全部修复）
- **validate_minutes_gov.py 跨议题顺序检查 bug（P0）**：`check_order()` 新增议题边界检测（中文编号/阿拉伯编号/"关于……事项"），每个议题独立检查顺序，不再跨议题误报
- **extract.py docx 表格丢失（P0）**：新增 `_extract_docx_tables()` 函数，遍历 `<w:tbl>` 元素，表格以 `[TABLE_START]...[TABLE_END]` 标记输出
- **会议类型关键词冲突（P0）**：从决策性会议关键词中删除"办公会决定"（避免"总经理办公会"被误判），办公例会增加"办公会"正向关键词
- **时间表达正则覆盖不足（P1）**：`DEADLINE_PATTERN` 扩展覆盖"X月X日前"（无"于"）、"X季度末前"、"下周X前"、"国庆节前"、"年底前"等体制内常见时限表述
- **空输入检测缺失（P1）**：extract.py 新增 raw_text < 50 字符时返回 `success: false`，防止生成空纪要

### 新增
- **粘贴文本推断策略（P1）**：Step 2 新增"粘贴文本的特殊处理"章节，明确无结构文本的类型推断优先级（首段→标题→全文→默认）
- **专题会议关键词扩充**：新增巡察会、调研会、督办会、现场会、专项整治会等触发词，统一走模板C
- **.doc 格式引导（P2）**：格式检查表新增 .doc 行，附专项提示模板引导用户另存为 .docx
- **确认点降级策略（P2）**：确认点①②均增加"直接回复「继续」即按当前结果进行"的降级提示
- **议题过多截断（P2）**：确认点②当议题数 > 10 时仅展示前 5 项，避免超长消息
- **strip_annotations.py 多模式清除（P2）**：新增 `--mode` 参数（opinion/pending/all），支持选择性清除【待补充】【待人工复核】等 v1.2 新增标记

---

## v1.2.0 — 2026-07-20

### 新增
- **质量自检环节（Step 7）**：输出前执行7项自动核查（用语合规、顺序合规、禁忌合规、完整性、标记完整、首段格式、编号一致），附校验报告
- **validate_minutes_gov.py**：体制内纪要质量校验脚本，支持 md/txt/docx，检查14词规范和顺序规则
- **交互确认点**：
  - 确认点①：会议类型推断后向用户确认类型及用语链
  - 确认点②：议题拆分后向用户展示清单确认
- **议定事项督办表**：正式公文之外额外输出结构化督办表（含责任人、配合部门、完成时限、来源议题）
- **遗留事项处理**：识别"待进一步研究""暂缓""下次再议"等信号，文末统一列出遗留事项清单
- **few-shot 示例**：附录中增加完整的"输入会议记录→输出纪要正文→争议说明→督办表"对照示例
- **输入扩展**：
  - 新增 .txt 文件支持
  - 新增粘贴文本（inline text）支持
  - 音频文件引导至上游转写类技能
- **上游联动说明**：明确与音频转写类技能的上下游配合关系

### 变更
- 工作流从6步扩展为10步（新增确认点、质量自检、督办表输出）
- extract.py 增加 .txt 格式支持
- 非正式模式下确认点和质量自检可简化/跳过
- references/ 研究文档版本号更新为 v1.2

### 设计原则
- 保持体制内（党政机关/事业单位/国企）定位不变
- 14词规范 + 程序→观点→决策→行动 核心规则不变
- 4类会议模板不变
- 分歧标记和意见来源机制不变
- gov-doc-format 集成不变

---

## v1.0.3 — 2026-05-28

### 修复
- extract.py CRLF 换行符 → 统一为 LF（v1.0.1 遗留问题）
- 新增 _skillhub_meta.json（SkillHub 依赖识别）
- references/ 研究文档删除重复的「附：研究正文（纯文本版）」章节（减少 300 行冗余）
- references/ 末尾表格损坏 → 删除重复表头行，修正第一数据行
- SKILL.md 及 CHANGELOG.md 去除 UTF-8 BOM
- triggers 触发关键词从 body 移入 YAML frontmatter
- 移除 frontmatter 中非标准字段 display_name 和 date
- 新增 scripts/__init__.py

## v1.0.2 — 2026-05-26

### 新增
- SKILL.md 新增「正文排版规格」章节，基于真实红头便签模板和一份正式红头文件蒸馏得出：
  - 页面：A4，上边距 3.70cm（红头预留）、下 3.30cm、左右 2.70cm
  - 正文：仿宋_GB2312 16pt（三号），首行缩进 2 字符，行距固定 30pt
  - 一级标题：黑体 16pt（不加粗）
  - 红头纸说明：正式纪要打印在预印红头纸上，docx 已预留上边距
- 一份真实的扩大会议纪要（草案）按新格式重新生成

### 变更
- 正文字号从 14pt（四号）调整为 16pt（三号），与真实公文一致

---

## v1.0.1 — 2026-05-26

### 修复
- references/ 文件名不匹配 → 改为与实际文件名一致
- gov-doc-format 路径硬编码 → 改为「由各 Agent 按自身机制检测」
- strip_annotations.py 不支持 md/txt → 增加纯文本处理分支
- author = Codex → 改为个人署名
- strip_annotations.py 默认覆盖原文件 → 默认输出 _clean 后缀，覆盖需 --force
- extract.py md 结构拆分过粗 → 改为逐行读取，标题/列表行独立成段
- 未区分正式/非正式模式 → 新增「模式选择」章节，formal/informal 对照表

### 未修
- \r\n 换行符未统一（SKILL.md 及部分脚本仍有 \r\n）

---

## v1.0.0 — 2026-05-26

### 初始发布
- 多格式输入：支持 docx / md / pdf
- 格式不兼容处理：明确提示模板
- 会议类型识别：4 类（决策性/办公例会/专题/座谈研讨）
- 规范术语：14 词 + 4 步顺序
- 分歧标记：【待选择】+ 文末选项
- 意见来源保留：【意见来源：XXX】
- 一键清除注释：strip_annotations.py
- 公文排版：gov-doc-format 优先
- 降级方案：无 gov-doc-format 时输出 md
- 基于研究文档：references/ 研究文件
- 来源：https://github.com/85339098-afk/meeting-minutes-drafter
