# 专利说明书撰写技能 · dsh-skill-spec-writing

把「写专利说明书」从一次性对话劳动，变成**可复用的技能 + 四个可执行的脚本**。任何智能体、任何会话、任何预设都能加载。

技能名：`spec-writing`｜技能正文约 18 KB，另带 4 个 Python 脚本与 1 份名词对照表。

## 它提供什么

- **触发**：撰写说明书、写具体实施方式/实施例、补充发明内容、写有益效果、写技术领域背景技术、权利要求得到说明书支持、充分公开、26.3 自检、把实施例补进 docx、专利初稿审核、形式错误检查、附图标记核对、公式重做/编辑、符号规范化、数学公式、WPS 原生公式。
- **方法**：唯一融合实施例的六层组织法（总体方案 → 核心件 → 间接配合 → 控制流 → 工作过程 → 从权融入与效果），不按权利要求编号逐条复述。
- **硬规则**：三区段标号——权利要求用「双锥罐（1）」，实施例用「双锥罐1」不带括号，发明内容/有益效果用纯名词不带数字。
- **公式硬规则（2026-12-24）**：凡设计、修改或校对公式与数学符号，一律做成 WPS「插入→公式」可逐项编辑的原生对象（OMML `m:oMath`）。变量/函数/单位/说明性下标的斜正体、分式根式上下标规范、语义冻结、原位重建与 WPS 真复核均写入正文第五节；禁止用纯文本上下标、LaTeX 源码或图片替代。
- **部件写法**：非标部件写清组成清单、装配关系与结构因果；可按型号采购的标准件（弹簧伸缩杆、直线轴承、螺栓等）只写安装位置、与相邻件的连接关系、动作与作用，不展开内部构造。
- **红线**：不编造参数（用 `【待补充：……】`）、不擅自改权利要求实体内容、没跑脚本不许说「已核验」。

## 四个工具

路径：`tools/`（随包分发）

| 脚本 | 作用 | 用法 |
|---|---|---|
| `spec_insert.py` | docx 原位插入/替换，deepcopy 段落元素，保住内嵌图与分节 | `python spec_insert.py dump <源.docx>` / `run <源.docx> <指令.json> -o <目标.docx>` |
| `spec_audit.py` | 标号与形式一致性审计：R1 三区段标号、R2 同号异名与孤立号码、R3 形近字与绝对化、R4 名词统一、摘要 300 字上限 | `python spec_audit.py <文件.docx\|md>`，退出码 0＝无硬错误 |
| `spec_render.py` | 调 WPS 导出 PDF 并查乱码方框 | `python spec_render.py <文件.docx> [--keep]` |
| `spec_formula.py` | 公式标注检查、正文段落 dump、原位重建 WPS 原生 OMML；保留目标段 `pPr` 和其他包部件 | `python spec_formula.py inspect <文件.docx>` / `dump <文件.docx> -o <段落.json>` / `build <源.docx> <标注.json> -o <新.docx> --strict` |

R4 依据 `tools/terms.json`（或 `--terms 文件`、docx 同目录「名词对照表.json」）：`aliases` 里的异称报错误，`canonical_terms` 的短称报待核。新案件把构件对照表放进 docx 同目录即可，不改脚本。

## 安装

```powershell
git clone https://github.com/hutiy001/dsh-skill-spec-writing.git
plugin_manager install_bundle <克隆目录>
```

脚本依赖 Python 3；`spec_insert.py` 需 python-docx，`spec_formula.py` 需 lxml。`spec_render.py` 与 `spec_formula.py inspect` 的 WPS 读数需本机安装 WPS（ProgID `KWPS.Application`），前者另需 pymupdf。

## 用法

1. 把权利要求书、背景技术、交底书发过来，或放进案件目录。
2. 说「按这个权利要求书写具体实施方式」或「把实施例补进这份 docx」。
3. 智能体加载 `spec-writing` 后按正文第五节执行脚本。想强制加载：输入 `/spec-writing`。

技能里的 `<工作区>` 是占位符，指本机专利工作区根目录（示例 `~/方案设计/`），`<桌面>` 指当前用户桌面，`<技能目录>` 指本包安装目录。

## 为什么要单独做成技能

做 ZL2610834（活性炭催化剂载体真空均匀分散设备）时暴露了四个可复用的痛点：

- **标号规则会串**：三处规则不同，改一处常忘另两处。
- **python-docx 重建会毁文档**：`Document()` 新建再写文字，内嵌图、5 个分节、页眉页码域全丢，必须原位 deepcopy 段落元素。
- **形式错误机器可查**：「第二支架（45）」与「右机架（45）」同号异名、「双锥罐（1）的的左侧」叠字，人工复核容易漏。
- **WPS 打不开 python-docx 能读的文档**：XML 合法不等于排版引擎接受，交付前必须真渲染一遍。
- **公式落成平面文字或图片**：普通文本的上下标不能再公式编辑，也不能保证版式一致。`spec_formula.py` 将 `«LaTeX»` 标注重建为原生 `m:oMath`，并用只读 WPS COM 核对 `OMaths / Fields / InlineShapes / Pages`。

## 已知限制

- `spec_audit.py` 的区段切分依赖小标题，稿件没有小标题时会退化，需人工确认。
- R4 名词统一依赖对照表：异称可直接判错，短称只报待核。
- 附图内容无法自动核对，正文图号是否与图一致仍需人看图。
- `spec_render.py` 依赖本机 WPS。
- `spec_formula.py` 只处理正文直接 `w:p`、仅由文字 run 构成的段落；含图/域/书签/已有公式的段、表格与文本框不自动重建（避免误删）。已有原生公式用 WPS 公式编辑器保留或逐项修改。
- `spec_formula.py` 的 LaTeX→OMML 是有意限定的子集（常用符号、上下标、分式、平方根、伸缩定界、求和/求积/积分与直立文字）；不支持的命令会报错，不会静默降级为普通文字。

## 与另两个技能的分工

| 技能 | 管什么 |
|---|---|
| `spec-writing`（本技能） | 说明书写得好不好、够不够支持权利要求、docx 形式对不对 |
| `oa-response` | 收到审查意见之后怎么答复（含 26.3 争辩） |
| `mech-design-solution` | 方案从哪来、要不要改、怎么写交底书 |

## 自检

```bash
node --check index.js
npm run verify
python -m py_compile tools/spec_formula.py
```

## 许可

MIT。
