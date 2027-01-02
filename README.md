# 专利说明书撰写技能 · dsh-skill-spec-writing

把「审交底、验三维、写专利、出附图、保真定稿」从一次性对话劳动，变成**可复用的技能 + 五个专业文档工具 + 可选案件台账 + 自动化回归**。任何智能体、任何会话、任何预设都能加载。

技能名：`spec-writing` ｜ **v2.0.0-rc.1（架构基础预览）**

- 对多段权利要求合并审读，逐条检查独立权利要求的必要结构和从属引用路径。
- R6 提示多项从属嵌套、带标号的首次指代风险和不同分支重复引入同一标号的情况。无标号术语、必要特征与零件身份仍需人工核对。
- 在模板副本上填写，保护固定文字。按部件位置、配合对象和功能同步更新正文及附图。
- 默认使用真实 JPG 和无圆点引线。按 Word 排版尺寸检查附图缩至三分之二及摘要图缩入 4 cm × 6 cm 后的清晰度。

运行 `npm run verify:all` 执行插件、frontmatter、既有权项回归、V2 台账测试及 Python 编译检查。

## 它提供什么

- **触发**：撰写说明书、写具体实施方式/实施例、补充发明内容、写有益效果、写技术领域背景技术、从交底起草或精简权利要求、专利初稿审核、形式错误检查、附图标记核对、由三维模型做专利线图、装配干涉后复核设计意图、把实施例补进 docx、公式重做/编辑、符号规范化、数学公式、WPS 原生公式。
- **方法**：唯一融合实施例的六层组织法（总体方案 → 核心件 → 间接配合 → 控制流 → 工作过程 → 从权融入与效果），不按权利要求编号逐条复述。
- **硬规则**：三区段标号——权利要求用「双锥罐（1）」，实施例用「双锥罐1」不带括号，发明内容/有益效果用纯名词不带数字。
- **公式硬规则（2026-12-24）**：凡设计、修改或校对公式与数学符号，一律做成 WPS「插入→公式」可逐项编辑的原生对象（OMML `m:oMath`）。变量/函数/单位/说明性下标的斜正体、分式根式上下标规范、语义冻结、原位重建与 WPS 真复核均写入正文第五节；禁止用纯文本上下标、LaTeX 源码或图片替代。
- **部件写法**：非标部件写清组成清单、装配关系与结构因果；可按型号采购的标准件（弹簧伸缩杆、直线轴承、螺栓等）只写安装位置、与相邻件的连接关系、动作与作用，不展开内部构造。
- **从交底起草权项（2026-12-25）**：先分「最终模型已实施结构 / 交底可选构造 / 仅设计目标 / 旧版已删特征」，独权只保留必要结构链，从权一项一个改进点并逐字查引用基础，可选层不冒充必要特征。
- **权项精简概括（2026-12-25 V4 反馈）**：权利要求定义保护范围，详写留给说明书；独权去优选层级，从权一项一个改进点，尺寸/材料/数量/装配过程/作用机理解释降层。上位词回查支持，不得为求短丢必要特征或造成不清楚；精简后同步全文。
- **十项封顶与写完即查（2026-12-25 用户硬要求）**：独立项和从属项合计不得超过10项；能拆则拆，超限则合并同一改进链或删非必要从权。写完立刻查独权必要特征闭环，以及每条从权与全部祖先累加后是否仍是完整可实施的技术方案；机器项数通过不等于实质完整。
- **背景自认缺陷回灌（v1.2.3）**：逐句读背景技术点名的缺陷，检查独权有没有重新引入它声称避免的风险。例：背景承认盒底直排会倒灌，独权只写出口管穿出底盒就缺止回结构；应补入独权或限缩目标，并同步发明内容、摘要与必要特征表。
- **交付前形式与术语总检**：`spec_audit.py` 的 R5 查权项编号连续、总数≤10、所引项存在且为在前项。案件自备「名词对照表.json」后做全文异称扫描；机器报错逐条判真错/误报，不能盲改，也不能用机器通过替代实质复核。
- **独立复核与背景回灌**：起草者自查有盲区。定稿前另用只读最终文本、不给撰写意图的审查角色，分别按公开充分和权利要求完整/支持两类质疑；本案由此发现背景已承认盒底直排易倒灌、独权却漏写实施例已有的止回结构。采纳后须同步发明内容、摘要、从权引用、术语与渲染。
- **三维验收先于出图**：几何以最终模型/BOM 和冻结的设计意图为准；逐件核必须有/禁止有的结构、尺寸配合、孔口与密封闭合，精确 BRep 干涉通过不等于方案成立。不得切邻件、挖必要特征、隐藏件或爆炸态来凑“零干涉”；越界加特征、改结构或改权项须先得到授权并重跑下游。
- **线图、真剖切与真实 JPG**：最终模型出纯黑白线图；按剖切面真裁切实体并按件区分剖面线，不用隐藏前件的假剖。轮廓边含零件 ID 边界、真尖棱、相切过渡边、外剪影四类；仅靠邻面法向差会漏圆角侧壁的切向轮廓线。每条引线用 ID/深度或矢量交点验可见命中，导出 `.jpg` 后用 Pillow 回读真实 `JPEG` 并目检压缩。本技能只给经验，不在通用脚本硬编码某案零件 ID、坐标或阈值。
- **五分节原位填入**：保留模板节、页眉、图片和既有对象，只调对应节版式；附件标题可能在页眉，不能只搜正文。WPS 真渲染后读 PDF 核页数、乱码，文本后端缺一个就回退另一个，都没有须明确失败。
- **红线**：不编造参数（用 `【待补充：……】`）、不擅自改权利要求实体内容、没跑脚本不许说「已核验」。

## V2.0 架构基础（RC）

本版本采用模块化单体，不引入微服务。六个逻辑子系统、案件事实/决策/证据台账、披露支持追踪契约和显式工具边界见 [`docs/v2/ARCHITECTURE.md`](docs/v2/ARCHITECTURE.md)。数据结构见 [`schemas/`](schemas/)，迁移说明见 [`docs/v2/MIGRATION.md`](docs/v2/MIGRATION.md)，实现与未实现边界见 [`docs/v2/IMPLEMENTATION_STATUS.md`](docs/v2/IMPLEMENTATION_STATUS.md)。

新增可选案件台账工具 `tools/case_manager.py`：创建案件工作区、登记未确认事实、标记事实冲突、记录人工决策、登记案件内证据 SHA-256、生成完整性快照清单。它**不编辑 DOCX、不判断法律/技术实质、不证明来源内容真实，也不是备份或多用户数据库**。写入操作按单用户串行使用。

```bash
python tools/case_manager.py init ./CASE-001 --case-id CASE-001 --application-type utility_model --technical-domain mechanical
python tools/case_manager.py validate ./CASE-001
python tools/case_manager.py fact-add ./CASE-001 --fact-id F-001 --statement "外壳材料为不锈钢" --source-ref "00_input/disclosure.docx#p3"
python tools/case_manager.py fact-confirm ./CASE-001 --fact-id F-001 --confirmed-by inventor
python tools/case_manager.py trace-add ./CASE-001 --trace-id T-001 --feature-id FTR-001 --feature-text check-valve --source-ref 00_input/disclosure.docx#p4 --target-ref claims:1 --support-assessment direct
python tools/case_manager.py trace-review ./CASE-001 --trace-id T-001 --review-status accepted --reviewer patent-auditor
python tools/case_manager.py evidence-add ./CASE-001 --evidence-id EV-001 --evidence-type source --source-file ./CASE-001/00_input/disclosure.docx --producer user
python tools/case_manager.py snapshot ./CASE-001
```

事实默认 `unverified`；存在冲突时不得直接确认。证据哈希只证明字节一致，不证明内容真实。原始资料放入 `00_input/`，不在原件上修改。当前 RC 仍需真实案件端到端、WPS/CAD 真机和备份恢复验收，不代表生产环境已全面验证。

## 工具与回归脚本

路径：`tools/`（随包分发）

| 脚本 | 作用 | 用法 |
|---|---|---|
| `spec_insert.py` | docx 原位插入/替换，deepcopy 段落元素，保住内嵌图与分节 | `python spec_insert.py dump <源.docx>` / `run <源.docx> <指令.json> -o <目标.docx>` |
| `spec_audit.py` | 标号与形式一致性审计：R1 三区段标号、R2 同号异名与孤立号码、R3 形近字与绝对化、R4 名词统一、R5 权利要求总数≤10/编号连续/引用在前项、摘要 300 字上限 | `python spec_audit.py <文件.docx\|md> [--terms 名词对照表.json]`，退出码 1＝硬错误 |
| `spec_render.py` | 调 WPS 导出 PDF 并查乱码方框 | `python spec_render.py <文件.docx> [--keep]` |
| `spec_formula.py` | 公式标注检查、正文段落 dump、原位重建 WPS 原生 OMML；保留目标段 `pPr` 和其他包部件 | `python spec_formula.py inspect <文件.docx>` / `dump <文件.docx> -o <段落.json>` / `build <源.docx> <标注.json> -o <新.docx> --strict` |
| `spec_figure_audit.py` | 附图引用链、末节正式图顺序、图名/说明/正文引用、黑白像素与有效分辨率审计；不替代识图 | `python spec_figure_audit.py <文件.docx> [--json] [--quiet]` |
| `case_manager.py`（V2 可选） | 案件元数据、事实状态、披露追踪、人工决策、证据哈希及快照清单；不编辑原件、不替代实质审查 | `python tools/case_manager.py --help` |
| `scripts/regression.py` | 随包回归：用标准库验证 R5 十项合规、超十、断号、自引/在后引用及 CLI JSON | `python scripts/regression.py` |

R4 依据 `tools/terms.json`（或 `--terms 文件`、docx 同目录「名词对照表.json」）：`aliases` 里的异称报错误，`canonical_terms` 的短称报待核。新案件把构件对照表放进 docx 同目录即可，不改脚本。

## 安装

```powershell
git clone https://github.com/hutiy001/dsh-skill-spec-writing.git
plugin_manager install_bundle <克隆目录>
```

脚本依赖 Python 3；`spec_insert.py` 需 python-docx，`spec_formula.py` 需 lxml，`spec_figure_audit.py` 的像素检查可选 Pillow。`spec_render.py` 与 `spec_formula.py inspect` 的 WPS 读数需本机安装 WPS（ProgID `KWPS.Application`）；PDF 文本复核优先 pymupdf，缺失时自动回退 pypdf，两个后端都无则退出码 2（明确未完成，不冒充通过）。

## 用法

1. 把权利要求书、背景技术、交底书发过来，或放进案件目录。
2. 说「按这个权利要求书写具体实施方式」或「把实施例补进这份 docx」。
3. 智能体加载 `spec-writing` 后按正文第七节标准作业流程执行脚本。想强制加载：输入 `/spec-writing`。

技能里的 `<工作区>` 是占位符，指本机专利工作区根目录；`<桌面>` 指当前用户桌面，`<技能目录>` 指本包安装目录。随包不写死用户目录，案件绝对路径只留在本地执行记录。

## 为什么要单独做成技能

做 ZL2610834（活性炭催化剂载体真空均匀分散设备）时暴露了四个可复用的痛点；2026-12-25 又从 ZL2610861 补入模型出图与 PDF 复核教训。v1.3.0 的完整复盘见 [`references/zl2610861-lessons.md`](assets/spec-writing/references/zl2610861-lessons.md)。

- **标号规则会串**：三处规则不同，改一处常忘另两处。
- **python-docx 重建会毁文档**：`Document()` 新建再写文字，内嵌图、5 个分节、页眉页码域全丢，必须原位 deepcopy 段落元素。
- **形式错误机器可查**：「第二支架（45）」与「右机架（45）」同号异名、「双锥罐（1）的的左侧」叠字，人工复核容易漏。
- **WPS 打不开 python-docx 能读的文档**：XML 合法不等于排版引擎接受，交付前必须真渲染一遍。
- **公式落成平面文字或图片**：普通文本的上下标不能再公式编辑，也不能保证版式一致。`spec_formula.py` 将 `«LaTeX»` 标注重建为原生 `m:oMath`，并用只读 WPS COM 核对 `OMaths / Fields / InlineShapes / Pages`。
- **模型出图凭手感（2026-12-25）**：标号看似附在零件上，实际端点落到隔壁件；旧版浮球/主动加热已删却照旧文画出。技能新增几何事实冻结、黑白线图、真实剖切、ID 掩膜验落点与图号结构审计流程。
- **几何通过但方案错了**：只按外观猜拓扑、装配穿插错位后切邻件、包围盒宣称零干涉、盖板孔外露却未查密封闭合。规则改为冻结意图→逐件验形→基准定位→精确 BRep→功能闭合→重跑下游。
- **画得出的线不一定完整，后缀不等于格式**：圆角侧壁相切边漏画、假剖、PNG 改名为 JPG 都曾发生。现已分开规定轮廓边分类、真剖切、ID 引线验证和 Pillow 回读。
- **十项整整齐齐仍漏必要特征**：从权精简、十项封顶与机器 R5 通过后，仍可能把背景自认要避免的风险重新带进独权；故必须另做只读独立实质复核并同步全文。
- **PDF 复核悄悄跳过**：旧 `spec_render.py` 在本机 DSH Python 缺 pymupdf 时打印跳过仍退出 0。现已自动用 pypdf 复核文本。

## 已知限制

- `spec_audit.py` 的区段切分依赖小标题，稿件没有小标题时会退化，需人工确认。
- R4 名词统一依赖对照表：异称可直接判错，短称只报待核。
- `spec_figure_audit.py` 只核 OOXML 结构、图号/字面引用、像素格式；不识别图中画的零件、引线落点、剖面真实性和清晰度，这些仍需几何 ID/目视复核。
- `pat_check.py`（工作区工具，不随本包）的 C1/C2 可能把“位于/两个/及”等前件词误报为异名；逐条标真错或误报，不整份忽略、不盲目改稿。
- `spec_render.py` 依赖本机 WPS；PDF 文本后端仅能查乱码字符和页信息，不等同于逐页看版。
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
npm run verify:all
```

## 许可

MIT。
