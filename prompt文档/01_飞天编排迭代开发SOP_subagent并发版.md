# 飞天编排迭代开发 SOP（subagent 并发版）

⏺ ⏺ 请严格按照以下步骤执行，并在每一步输出对应的结果，按照指定格式填写。

- 所有读取外部文档（KM 文档）和飞天服务解析，全部通过派遣 subagent 完成，主 Agent 只接收摘要结论，保护主上下文不被撑满。
- 读 KM 文档 → 派遣 general-purpose subagent（有 Skill + Bash 全部工具）。
- 读源码 → 派遣 Explore subagent（只读，速度快）。
- 解析飞天服务 → 派遣 general-purpose subagent，在 subagent 内调用 feitian-service-analyzer skill。
- 设计飞天编排变更 → 派遣 general-purpose subagent，在 subagent 内调用 dw-solution-parser skill（它会自动串联 feitian-service-analyzer + feitian-arrange-designer，不得跳过）。
- 飞天平台写入操作由用户手动完成，AI 不执行任何飞天编排写入。
- 每步完成后输出对应格式，**确认后**再进入下一步。

---

## Step 0：前置检查（开始任何操作前必须执行）

### 0.1 检查依赖 Skill 是否就绪

验证以下 skill 是否全部在当前可用列表中：

- `feitian-service-analyzer`
- `feitian-arrange-designer`
- `dw-solution-parser`
- `citadel`

输出格式：

```
[Skill 就绪状态]
feitian-service-analyzer : ✅ 可用 / ❌ 不可用
feitian-arrange-designer : ✅ 可用 / ❌ 不可用
dw-solution-parser       : ✅ 可用 / ❌ 不可用
citadel                  : ✅ 可用 / ❌ 不可用
```

**⚠️ 若有任何 skill 不可用，立即暂停并提示用户安装，等待确认全部就绪后再继续。不得跳过此步骤。**

---

## Step 1 阶段一：摸清现状

> 目标：完整还原已上线项目的文档认知、源码结构、飞天服务快照、数据流映射。
> 执行顺序：1.1 完成后，并发派遣 1.2a / 1.2b / 1.2c；三者都完成后，并发派遣 1.3；全部完成后整理 1.4，**等待用户逐项确认后**再进入阶段二。

---

### 1.1 阅读已上线项目文档（建立项目认知）

派遣 general-purpose subagent，prompt 如下：

> 请读取以下两个学城文档，建立对已上线项目的完整认知。返回结构化摘要，总长度不超过 1000 字。

> **读取方式**：
> 优先使用 `oa-skills citadel getDocumentCitadelMd --contentId <id> --mis chenxiaokai04` 读取文档文字内容。
> 若文档含图片或图片中有关键信息（如接口字段表、数据流图），补充执行截图并用 Read 工具读取截图内容：
```Shell
catdesk browser-action '[
  {"action":"navigate","url":"https://km.sankuai.com/collabpage/<contentId>","waitUntil":"networkidle"},
  {"action":"screenshot","fullPage":true}
]'
```

> 文档列表：
1. 数仓部门方案设计 https://km.sankuai.com/collabpage/2747940605
2. 后端技术方案 https://km.sankuai.com/collabpage/2747283861

> 【文档1 - 已上线数仓方案】提取：
> ① 口径 ID 列表（测试/生产）
> ② 口径字段映射表：字段名 | columnId | 类型
> ③ 底层表清单：库名.表名 + 主键字段

> 【文档2 - 已上线后端接口方案】提取：
> ① 接口列表：接口名 | condition keys | tableHead labels+types
> ② GranularityEnum 枚举值说明
> ③ 通用返回结构（type 枚举含义 + tableData 字段约定）

主 Agent 输出，**完成后并发派遣 1.2a / 1.2b / 1.2c**：

```
[已上线项目认知]
口径列表：口径ID(测试/生产) | 描述
口径字段映射：字段名 | columnId | 类型
底层表及数据粒度：库名.表名 | 主键字段
接口列表：接口名 | condition keys | tableHead labels+types
通用结构约定：type 枚举含义 + tableData 字段约定
```

---

### 1.2a 阅读源码——四层架构和数据流

派遣 Explore subagent：

> 在项目 `{项目根目录}` 中，围绕搜索分析功能完成以下探索，返回摘要不超过 800 字：

1. 四层架构类名：Thrift Service / Business Service / Factory / Config 各层类名和文件路径
2. 数据流调用链：Thrift 入口 → BusinessService → DataService → 飞天调用，精确到方法名
3. 现有 Factory 文件中已有的 propertyName 列表（按文件分组）
4. Req 请求对象的字段名列表

---

### 1.2b 提取全量 service_key

派遣 Explore subagent：

> 在项目 `{项目根目录}` 中，找到 Lion 配置文件，提取所有搜索分析相关的飞天服务配置，返回：

1. 所有 `@MdpConfig` 注解中值为 `6_` 开头的字段：`配置字段名 → service_key`
2. 调用这些配置的 DataService 方法：`方法名 → service_key`
3. **针对每个方法，说明周月数据的查询路径**：
  - 是否通过 granularity 参数直接路由到独立的 _wi/_mi 口径？
  - 还是固定使用 DAY 粒度、由 Java 代码聚合？
  - 标注对应代码行号

主 Agent 整理输出：

```
[全量 service_key 清单]
配置字段名 → service_key → 对应方法名 → 推断业务功能 → 周月查询路径（独立口径/DAY聚合）
```

---

### 1.2c 读源码——确认周月数据聚合路径

派遣 Explore subagent：

> 在项目 `{项目根目录}` 中，读取以下内容，返回不超过 400 字：

1. `buildMyselfQuery`（或类似统一构建查询参数的方法）的实现：granularity 参数如何传递给飞天？
2. 当 granularity=WEEK 或 MONTH 时，Java 代码是否自行聚合日数据，或直接传给飞天走周月口径？
3. 举出 1-2 个具体方法的代码片段（含行号）作为证据

主 Agent 整理输出：

```
[周月数据查询路径确认]
结论：
- granularity=WEEK/MONTH 时走独立口径（10744/10745）/ 固定 DAY 粒度后 Java 聚合
- 证据代码片段（文件路径:行号）
- 对"口径更新范围"的影响：需同时更新日/周/月口径 / 只需更新日口径
```

---

### 1.3 解析飞天服务（每个 service_key 一个 subagent，并发派遣）

对每个 service_key 各派遣一个独立 general-purpose subagent，调用 feitian-service-analyzer skill。所有 subagent 在同一条消息中并发派遣。

每个 subagent 的 prompt 模板（替换 `{service_key}` 和 `{预期业务功能}`）：

> 请调用 feitian-service-analyzer skill，对 `service_key="{service_key}"` 执行完整服务解析。

> 该服务的预期业务功能为：**{从 1.2b 推断的业务功能}**
> 预期底层表特征：**{例如：应含 brand_region，或含 search_term，或含 index}**

> 解析完成后**必须执行自检**：
1. 服务名称和底层表是否与预期业务功能吻合？
2. 如果此服务的解析结果与其他 service_key 完全相同（相同 DAG + 相同口径 + 相同字段），标注 ⚠️ 疑似解析错误
3. 周月口径（_wi/_mi）的字段是否与日口径（_di）一致？若不一致，逐一列出差异

> **摘要严格不超过 300 字**，末尾输出一行自检结论：
> `[自检] ✅ 结果与预期吻合 / ⚠️ 疑似错误：{说明}`

主 Agent 汇总输出，**⚠️ 对标注了 ⚠️ 的服务单独列出，等待用户逐一确认后再继续**：

```
[飞天服务现状快照]
service_key: 6_xxx
  底层表: 库名.表名（日/周/月分别列）
  口径: 日ID / 周ID / 月ID
  算子DAG: A → B → ...
  全量字段: propertyName | columnId | 类型 | 业务含义
  周月字段差异: （如有）
  param_logic searchIntent 处理: 透传/硬编码/不存在
  [自检] ✅ / ⚠️

⚠️ 疑似解析错误汇总（需用户逐一确认）：
  service_key: 6_xxx | 疑点: ...
```

---

### 1.4 整理现状数据流映射

从 1.1 / 1.2a / 1.2b / 1.2c / 1.3 的输出中直接提取，主 Agent 整理输出：

```
[现状数据流映射]
接口名 → 方法名 → service_key → 口径ID(日/周/月) → 底层表

全量字段清单（现状）：
  service_key | 字段名 | columnId | 业务含义
```

**⚠️ 确认检查点（用户必须逐项回复，不得整体跳过）：**

```
[需用户逐项确认的内容]

A. 多对一口径（多个 service_key 指向同一口径/结构）：
   service_key A/B/C → 同一结构 → 正常设计还是解析错误？

B. 1.3 自检标注的疑似错误服务：
   service_key: 6_xxx → 疑点说明 → 请确认实际情况

C. 周月口径更新范围（来自 1.2c 源码确认）：
   结论：只需更新日口径 / 需同时更新日/周/月口径
   依据：{1.2c 的代码证据}

D. KM文档口径 ID 与飞天解析口径 ID 的对应关系：
   KM口径11102 ↔ 飞天口径10733 → 对应是否正确？
```

**等待用户对每个确认项明确回复后**，输出最终锁定的现状映射，进入阶段二。

---

## Step 1 阶段二：理解迭代

> 目标：基于现状快照理解本期迭代的 diff，设计飞天编排变更方案。
> 执行顺序：2.1 完成后，并发执行 2.2 和 2.3；全部完成后进入 Step 2。

---

### 2.1 阅读本期迭代需求文档

派遣 general-purpose subagent（将阶段一的全部输出结论注入到 prompt 开头）：

> 以下是已上线项目的现状快照，请在阅读本期迭代文档时以此为基准做差异对比：
```
{将阶段一主 Agent 全部输出内容粘贴到此处}
```

> 请读取以下学城文档，理解本期迭代需求，返回结构化摘要，总长度不超过 1200 字。

> **读取方式**：优先使用 citadel getDocumentCitadelMd，图片信息补充截图读取。

> 文档列表（**以最终方案会议纪要为准，若与 PRD 有出入以会议纪要为准**）：
- 需求对齐会议纪要 https://km.sankuai.com/collabpage/2763552693
- 最终方案会议纪要 https://km.sankuai.com/collabpage/2763659535 ← 以此为准
- 需求 PRD https://km.sankuai.com/collabpage/2755903997
- 数仓初步方案设计 https://km.sankuai.com/collabpage/2763223733

> 返回：
> ① P0 需求条目列表（做什么 + 影响哪个接口/模块）
> ② 数仓变更清单（新增/废弃/迭代的表和口径）
> ③ 接口变更清单（新增/修改/废弃，标注原值→新值）
> ④ service_key 级变更清单（修改/新建/废弃，标注变更原因）
> ⑤ 业务目标（1-2句）
> ⑥ 若会议纪要与 PRD 存在出入，列出差异点

主 Agent 输出：

```
[本期迭代需求]
P0 需求列表：做什么 | 影响接口/模块
数仓变更清单：新增表 | 废弃表 | 迭代表 | 新增口径 | 废弃口径
接口变更清单：新增 | 修改（原值→新值）| 废弃
service_key 变更清单：修改 | 新建 | 废弃
业务目标：
会议纪要与 PRD 差异（若有）：
```

---

### 2.2 更新数据流映射（迭代后）

从阶段一现状映射和 2.1 迭代需求合并，主 Agent 整理：

```
[迭代后数据流映射]
接口名 → 方法名 → service_key → 口径ID → 底层表
（🆕 新增 / ✏️ 修改 / ~~废弃~~）

新增/修改字段清单：
  service_key | 字段名 | columnId（已知填入，待确认标注）| 业务含义
  周月口径同步更新范围（基于 1.2c 结论）：
    □ 日口径 xxxxx
    □ 周口径 xxxxx（若 1.2c 确认需更新）
    □ 月口径 xxxxx（若 1.2c 确认需更新）
```

---

### 2.3 设计飞天服务编排变更方案

对 2.1「service_key 变更清单」中所有修改/新建类条目，各派遣一个独立 general-purpose subagent。所有 subagent 在同一条消息中并发派遣。废弃类跳过，不需要设计。

每个 subagent 的 prompt 模板（替换占位符）：

> 请调用 dw-solution-parser skill，完成以下飞天服务编排设计。

> **数仓文档**：
- 已上线方案：https://km.sankuai.com/collabpage/{已上线文档ID}
- 本次迭代方案：https://km.sankuai.com/collabpage/{迭代文档ID}

> **需要改造的 service_key**：`{service_key}`（modify / create）

> **需求描述**（来自 2.1，精确到字段名）：
> {从 2.1 提取的与本 service_key 相关的需求条目}

> **背景约束**（来自 1.3 现状解析，仅作参考，不作为 existing_snapshot 传入）：
- 底层表：{1.3 中确认的底层表}
- 当前口径：{1.3 中确认的口径 ID}
- 周月口径更新范围：{来自 1.2c 的结论}
- searchIntent 处理方式：{透传/硬编码/不存在}

> **特别说明**：
- dw-solution-parser 内部必须重新调用 feitian-service-analyzer 获取实时快照，不得使用外部注入的历史快照
- 输出完整方案后不执行任何写入操作
- mis: chenxiaokai04

每个 subagent 返回：Gap 分析表 / Mermaid DAG 图 / 变更算子参数 / Groovy 脚本 / 变更清单（✅ 可实施 / ⚠️ 依赖项）

主 Agent 收到全部结果后，**分两批输出**：

**第一批（无依赖项，可立即实施）**：

```
[飞天编排变更方案 - 第一批：可立即实施]
service_key: 6_xxx (modify)
  变更类型：仅改 Groovy / 修改算子参数 / 两者都改
  Groovy 关键变更：（≤20行 diff）
  变更清单：✅ 全部可实施
```

> **⚠️ 等用户确认第一批后，再输出第二批。**

**第二批（有依赖项）**：

```
[飞天编排变更方案 - 第二批：有依赖项]
service_key: 6_yyy (modify)
  变更类型：...
  Groovy 关键变更：（≤20行 diff）
  依赖项：
    ⏳ 等 X 上线后执行步骤 Y（注意：依赖≠阻塞，是已确认的外部任务）
    ⏳ ...

整体依赖项汇总：
  优先级 | 依赖项描述 | 影响服务 | 负责方 | 状态
```

提示：以上方案待人工确认后，由用户手动在飞天平台完成写入

---

## Step 2：文档编写

基于 Step 1 全部结论，主 Agent 撰写技术文档后写入学城：

```Shell
oa-skills citadel createDocument \
  --parentId {父文档 contentId} \
  --title "{文档标题}" \
  --mis chenxiaokai04 \
  --file /tmp/tech_doc.md
```

文档结构：

1. 迭代需求概述
2. 技术实现方案（每个新增/修改接口的变更内容）
3. 数据流设计（接口名 → service_key → 底层表 → 口径ID）
4. 飞天服务编排变更说明（完整版）
  - 每个 service_key 的完整 DAG 拓扑图
  - 每个变更算子的完整 paramsInfo 定义
  - 完整 Groovy param_logic 脚本（⏳ 依赖项用 TODO 注释占位）
  - 变更清单（✅ 可实施 / ⏳ 依赖项，并说明等待内容）
  - 提示：编排写入由开发人员手动在飞天平台完成
5. 口径字段说明（字段名 → columnId → 业务含义，来自 1.3 + tianyi API）
  - 日/周/月口径字段差异（来自 1.3 逐口径解析）
6. 底层表说明（表名 + 主键 + 字段列表）
7. 前后端接口对接说明
  - 新增/变更请求参数（名称/类型/默认值/行为约定/传参示例）
  - 各接口响应变更详细说明（字段路径/数据路径/前端代码示例）
  - Tip 字段变更明细（新增/修改/删除）
  - 枚举值变更（如 searchIntent 枚举扩展，含前端影响）
  - 联调依赖项优先级表（⏳ 等待中 / ✅ 已就绪）

文档写入后必须验证：

```Shell
oa-skills citadel getDocumentCitadelMd --contentId {新文档ID} --mis chenxiaokai04
```

确认关键章节标题和内容存在后，输出文档链接。

---

## Step 3：开发阶段

基于 Step 1 全部结论直接编码。KM 文档、飞天服务编排信息无需重新读取，直接复用阶段一结论。源码可按需读取定位改动点。

编码完成后执行：

```Shell
mvn compile -DskipTests -q 2>&1; echo "Exit:$?"
```

Exit:0 才算完成，有报错必须修复后重新编译。不要执行 git commit，等待人工审核。

输出：

```
[开发完成状态]
- 已实现模块：
- 代码路径：（文件路径 + 关键改动行号）
- 新增/修改字段 propertyName：（来自飞天服务实时解析的精确字段名，不允许猜测）
- 编译结果：Exit:0
- 未提交原因：等待人工审核
- 飞天编排变更状态：设计已完成（见 2.3 方案），写入操作由用户手动在飞天平台完成
```

---

## 执行注意事项

**前置检查强制**：Step 0 中所有 skill 未就绪时，任何后续步骤均不得执行。

**上下文保护**：KM 文档、源码、飞天服务解析全部走 subagent，每个 subagent 返回摘要严格 ≤300 字，主 Agent 不直接读取任何原始文件内容。

**1.3 自检机制**：每个飞天服务解析 subagent 必须对解析结果执行自检，多个 service_key 返回完全相同结构时必须标注 ⚠️，不得静默通过。

**周月口径更新范围必须读源码确认**：在确认"哪些口径需要更新"之前，必须通过 1.2c 读取 DataService 的周月查询路径。数仓文档描述的是数据生产链路，Java 代码决定的是查询路径，两者不能混淆。若 Java 通过 granularity 参数路由到独立的 _wi/_mi 口径，则三个口径都需要更新；若固定传 DAY 粒度、由 Java 聚合，则只需更新日口径。

**严格顺序**：阶段一（1.1 → 1.2a+b+c 并发 → 1.3 并发 → 1.4 逐项确认）必须全部完成，用户对每个异常项明确回复后，才能进入阶段二（2.1 → 2.2+2.3 并发）。

**2.3 禁止跳过 feitian-service-analyzer**：dw-solution-parser 的 Step B-2-1 必须执行，即使当前会话已有 feitian-service-analyzer 的历史解析结果，也必须重新调用获取实时快照。历史结果可能来自旧版 skill 或编排已被他人修改，不可复用。

**2.3 分批输出**：无依赖项的服务先输出，等用户确认后再输出有依赖项的服务，防止内容截断。

**依赖项不等于阻塞项**：数仓方案文档已确认的开发任务（如新字段口径注册）是已知的外部依赖，应写为"等 X 上线后执行步骤 Y"，不应标注为 ⚠️ 阻塞。阻塞只用于"不确定是否会做/能做"的事项。

**图片内容兜底**：KM 文档若含图片，subagent 使用 browser-action 截图 + Read 工具读取，确保不遗漏图片中的关键信息。

**并发派遣**：1.2a/1.2b/1.2c 并发；1.3 各服务并发；2.3 各服务并发；均在同一条消息中发出。

**字段名不允许猜测**：所有 propertyName 必须来自 feitian-service-analyzer 实时解析的实际字段名。

**以最终方案会议纪要为准**：与 PRD 有出入时以会议纪要为准。

**文档写入必须验证**：Step 2 写入学城文档后，必须读取验证内容已写入，不接受"写入成功"的声明而不验证。
