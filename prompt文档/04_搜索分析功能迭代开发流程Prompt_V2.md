# 搜索分析功能迭代开发流程 Prompt V2

⏺ 请严格按照以下步骤执行，并在每一步输出对应的结果，按照指定格式填写。

▎ ⚠️ 执行原则：
▎ - 所有读取外部文档（KM 文档）和飞天服务解析，全部通过派遣 subagent 完成，主 Agent 只接收摘要结论，保护主上下文不被撑满。
▎ - 读 KM 文档 → 派遣 general-purpose subagent（有 Skill + Bash 全部工具）。
▎ - 读源码 → 派遣 Explore subagent（只读，速度快）。
▎ - 解析飞天服务 → 派遣 general-purpose subagent，在 subagent 内调用 feitian-service-analyzer skill。
▎ - 设计飞天编排变更 → 派遣 general-purpose subagent，在 subagent 内先调用 feitian-service-analyzer 重新读取实时快照，再调用 feitian-arrange-designer skill。
▎ - 飞天平台写入操作由用户手动完成，AI 不执行任何飞天编排写入。
▎ - 每步完成后输出对应格式，**确认后**再进入下一步。

---

## Step 0：前置检查（开始任何操作前必须执行）

在执行任何步骤之前，先完成以下检查，**全部通过才能继续**：

### 0.1 检查依赖 Skill 是否就绪

验证以下 skill 是否在当前可用列表中：

- `feitian-service-analyzer`
- `feitian-arrange-designer`
- `citadel`

**检查方式**：查看系统提示中的可用 skill 列表。

输出格式：

```
[Skill 就绪状态]
feitian-service-analyzer : ✅ 可用 / ❌ 不可用
feitian-arrange-designer : ✅ 可用 / ❌ 不可用
citadel                  : ✅ 可用 / ❌ 不可用
```

**⚠️ 若有任何 skill 不可用，立即暂停并提示用户安装，等待确认全部就绪后再继续。不得跳过此步骤。**

---

## Step 1 阶段一：摸清现状

> 目标：完整还原已上线项目的文档认知、源码结构、飞天服务快照、数据流映射。
> 执行顺序：1.1 完成后，并发派遣 1.2a 和 1.2b；两者都完成后，并发派遣 1.3 的各个 subagent；全部完成后整理 1.4 现状映射，**等待用户逐项确认后**再进入阶段二。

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

> ① 口径 ID 列表：
```
口径ID | 口径描述
```

> ② 口径字段映射表：
```
字段名 | columnId | 类型(指标/维度)
```

> ③ 底层表清单：库名.表名 + 主键字段（即数据粒度）

> 【文档2 - 已上线后端接口方案】提取：

> ① 接口列表，每个接口提取：
- 接口业务名称
- 入参 condition Map 中所有 key 名称
- 返回值 tableHead 每列的 label + index + type

> ② GranularityEnum 枚举值说明

> ③ 通用返回结构说明（tableHead/tableData 的 type 枚举含义）

主 Agent 输出，**完成后并发派遣 1.2a 和 1.2b**：

```
[已上线项目认知]

口径列表：
  口径ID | 描述

口径字段映射：
  字段名 | columnId | 类型

底层表及数据粒度：
  库名.表名 | 主键字段

接口列表：
  接口名 | condition keys | tableHead labels+types

通用结构约定：
  type 枚举含义 + tableData 字段约定
```

---

### 1.2a 阅读源码，理解已上线接口实现

派遣 Explore subagent，prompt 如下：

> 在项目 `{项目根目录}` 中，围绕搜索分析功能完成以下探索，返回摘要不超过 800 字：

1. 四层架构类名：找到 Thrift Service / Business Service / Factory / Config 各层的类名和文件路径
2. 数据流调用链：从 Thrift 入口方法 → Business Service 方法 → DataService 方法 → 飞天调用，精确到方法名
3. 现有 Factory 文件中已有的 propertyName 列表（按文件分组）
4. Req / 请求对象的字段名列表

主 Agent 输出：

```
[源码结构]
四层架构：
  Thrift Service: 类名 | 文件路径
  Business Service: 类名 | 文件路径
  Factory: 类名 | 文件路径（列出所有）
  Config: 类名 | 文件路径

数据流调用链：
  ThriftMethod → BusinessMethod → DataServiceMethod → 飞天调用

现有 propertyName（按 Factory 分组）：
  XxxFactory: [propertyName 列表]

Req 入参字段：
  [字段名列表]
```

---

### 1.2b 提取本次涉及的飞天 service_key

派遣 Explore subagent，prompt 如下：

> 在项目 `{项目根目录}` 中，找到 Lion 配置文件（通常是 `*LionConfig.java` 或 `*Config.java`），提取所有搜索分析相关的飞天服务配置，返回：

1. 所有 `@MdpConfig` 注解中值为 `6_` 开头的字段，格式：

> `配置字段名 → service_key`
1. 找到调用这些配置的 DataService 文件，列出：

> `方法名 → 使用的 service_key`

> 同时，根据方法名和方法内部逻辑，推断每个 service_key 对应的业务功能（例如：查总览指标卡、查热搜词排行等），作为 1.3 解析结果自检的基准。

主 Agent 整理输出：

```
[全量 service_key 清单]
配置字段名 → service_key → 对应方法名 → 推断业务功能

[DataService 文件位置]
文件路径
```

---

### 1.3 解析飞天服务（每个 service_key 一个 subagent，并发派遣）

▎ 对 1.2b 返回的每个 service_key，各派遣一个独立 general-purpose subagent，调用 feitian-service-analyzer skill。
▎ 所有 subagent 在同一条消息中并发派遣。

每个 subagent 的 prompt 模板（替换 `{service_key}` 和 `{预期业务功能}`）：

> 请调用 feitian-service-analyzer skill，对 `service_key="{service_key}"` 执行完整服务解析。

> 解析完成后，**必须执行自检**：

> 该服务的预期业务功能为：**{从 1.2b 推断的业务功能，例如：查看总览指标卡，底层表预期含 brand_region}**

> 自检规则：
1. 服务名称和口径描述是否与预期业务功能吻合？
2. 底层表名是否与预期一致（例如：总览类应含 brand_region，排行类应含 search_term）？
3. 如果此服务的解析结果与其他 service_key 完全相同（相同 DAG、相同口径、相同字段），则标注 ⚠️ 疑似解析错误，并说明疑点。

> 在摘要末尾输出一行自检结论：
> `[自检] ✅ 结果与预期业务功能吻合 / ⚠️ 疑似错误：{说明原因}`

> **摘要总长度严格不超过 300 字**，格式如下：
- 底层表：1行
- 算子DAG：不超过5行
- 全量字段：表格，不超过10行（propertyName | columnId | 业务含义）
- param_logic 入参：不超过8行
- Groovy关键逻辑：不超过5条要点
- 自检结论：1行

主 Agent 汇总输出，**⚠️ 对标注了疑似错误的服务，单独列出并等待用户确认后再继续**：

```
[飞天服务现状快照]
service_key: 6_xxx
  底层表: 库名.表名
  算子 DAG: A → B → ...
  全量字段: propertyName | columnId | 业务含义
  param_logic 入参: 入参名 | 业务含义
  groovy 关键逻辑: （摘要）
  [自检] ✅ / ⚠️

⚠️ 疑似解析错误汇总（需用户逐一确认后才能继续）：
  service_key: 6_xxx | 疑点: ...
  service_key: 6_yyy | 疑点: ...
```

---

### 1.4 整理现状数据流映射

从 1.1、1.2a、1.2b、1.3 的输出结论中直接提取，主 Agent 整理输出：

```
[现状数据流映射]
接口名 → 方法名 → service_key → 口径ID → 底层表

全量字段清单（现状）：
  service_key | 字段名 | columnId | 业务含义
```

**⚠️ 确认检查点（用户必须逐项回复，不得整体跳过）：**

在呈现映射表后，明确列出以下需确认的异常项：

```
[需用户逐项确认的内容]

A. 多对一口径（多个 service_key 指向同一底层表/口径，请确认是正常设计还是解析错误）：
   service_key A、B、C → 同一口径 → 正常/异常？

B. 解析结果与预期业务功能不符的服务（来自 1.3 自检标注）：
   service_key: 6_xxx → 疑点说明 → 请确认实际情况

C. 1.1 KM文档中的口径 ID 与 1.3 飞天解析中的口径 ID 是否对应（生产/测试 ID 映射）：
   KM口径11102 ↔ 飞天口径10733 → 对应关系是否正确？
```

**等待用户对每个确认项明确回复后**，再输出最终锁定的现状映射，进入阶段二。

---

## Step 1 阶段二：理解迭代

> 目标：基于现状快照理解本期迭代的 diff，设计飞天编排变更方案。
> 执行顺序：2.1 完成后，并发派遣 2.2 更新映射和 2.3 设计编排；全部完成后进入 Step 2。

---

### 2.1 阅读本期迭代需求文档

派遣 general-purpose subagent，prompt 如下（**将阶段一的全部输出结论注入到 prompt 开头**）：

> 以下是已上线项目的现状快照，请在阅读本期迭代文档时以此为基准做差异对比：

```
{将阶段一主 Agent 全部输出内容粘贴到此处}
```

---

> 请读取以下学城文档，理解本期迭代需求，返回结构化摘要，总长度不超过 1200 字。

> **读取方式**：
> 优先使用 `oa-skills citadel getDocumentCitadelMd --contentId <id> --mis chenxiaokai04` 读取文字内容。
> 若文档含图片或图片中有关键信息，补充执行截图并用 Read 工具读取：
```Shell
catdesk browser-action '[
  {"action":"navigate","url":"https://km.sankuai.com/collabpage/<contentId>","waitUntil":"networkidle"},
  {"action":"screenshot","fullPage":true}
]'
```

> 文档列表（**以最终方案会议纪要为准，若与 PRD 有出入以会议纪要为准并说明差异**）：
- 需求对齐会议纪要 https://km.sankuai.com/collabpage/2763552693
- 最终方案会议纪要 https://km.sankuai.com/collabpage/2763659535 ← 以此为准
- 需求 PRD https://km.sankuai.com/collabpage/2755903997
- 数仓初步方案设计 https://km.sankuai.com/collabpage/2763223733

---

> 返回以下内容，基于现状快照做差异识别：

> ① P0 需求条目列表（每条：做什么 + 影响哪个接口/模块）

> ② 数仓变更清单（从数仓初步方案设计文档中详细提取，对照现状快照标注差异）：
- 新增的表：库名.表名 + 用途说明
- 废弃的表：库名.表名 + 废弃原因
- 迭代的表：库名.表名 + 新增字段 + 废弃字段
- 新增的口径：口径描述 + 口径ID
- 废弃的口径：口径描述 + 口径ID

> ③ 接口变更清单：新增 | 修改（标注原值→新值）| 废弃

> ④ service_key 级变更清单（对照现状 service_key 列表）：
- 需修改：service_key + 变更原因
- 需新建：service_key
- 可废弃：service_key + 废弃原因

> ⑤ 业务目标（1-2句）

> ⑥ 若会议纪要与 PRD 存在出入，列出差异点

主 Agent 输出：

```
[本期迭代需求]

P0 需求列表：
  1. 做什么 | 影响接口/模块

数仓变更清单：
  新增表：库名.表名 | 用途
  废弃表：库名.表名 | 原因
  迭代表：库名.表名 | 新增字段 | 废弃字段
  新增口径：描述 | 口径ID
  废弃口径：描述 | 口径ID

接口变更清单：
  新增：接口名 | 入参 | 返回字段
  修改：接口名 | 变更内容（原值 → 新值）
  废弃：接口名

service_key 变更清单：
  修改：service_key | 变更原因
  新建：service_key
  废弃：service_key | 原因

业务目标：

会议纪要与 PRD 差异（若有）：
```

---

### 2.2 更新数据流映射（迭代后）

从阶段一的现状映射和 2.1 的迭代需求中合并，主 Agent 整理输出：

```
[迭代后数据流映射]
接口名 → 方法名 → service_key → 口径ID → 底层表
（🆕 新增 / ✏️ 修改 / ~~废弃~~）

新增/修改字段清单：
  service_key | 字段名 | columnId（已知填入，新口径标注"待确认"）| 业务含义
```

---

### 2.3 设计飞天服务编排变更方案

▎ 修改类和新建类各派遣独立 subagent；废弃类跳过。
▎ 所有 subagent 在同一条消息中并发派遣。
▎ **每个 subagent 内部先调用 feitian-service-analyzer 重新读取该 service_key 的实时快照，再调用 feitian-arrange-designer 进行设计**，不依赖阶段一注入的历史快照（历史快照仅作参考对比）。
▎ subagent 只输出设计方案，不执行任何写入。

每个 subagent 的 prompt 模板（替换占位符）：

> 请完成以下飞天服务编排设计，分两步执行：

> **第一步**：调用 feitian-service-analyzer skill，对 `service_key="{service_key}"` 执行完整服务解析，获取当前实时快照（算子 DAG、全量字段、param_logic）。

> **第二步**：调用 feitian-arrange-designer skill，完成编排设计。将第一步的实时快照作为 existing_snapshot，结合以下需求信息作为 requirement：

```
<feitian_design_context>
{
  "mode": "modify 或 create",
  "service_key": "{service_key}",
  "existing_snapshot": "【使用第一步 feitian-service-analyzer 的实时解析结果，不使用外部注入】",
  "requirement": {
    "source": "text",
    "content": "{从 2.1 提取的与本 service_key 相关的需求条目，精确到字段名}"
  },
  "pre_analysis": {
    "target_caliber_ids": [{从 1.3 或 2.1 新增口径中获取的口径 ID}],
    "caliber_columns": {
      "{口径ID}": [{columnId, colName, colChsName, colType}]
    },
    "new_fields": [
      {
        "columnName": "{新增字段名}",
        "columnId": null,
        "confirmed": false,
        "note": "依赖数仓口径变更，columnId 待确认"
      }
    ]
  },
  "output": {
    "save_to_km": false,
    "format": "full"
  }
}
</feitian_design_context>
```

> 请直接输出完整设计方案，无需询问用户，不执行任何写入操作。

每个 subagent 返回：

- Gap 分析表（现有 vs 目标）
- Mermaid DAG 拓扑图
- 变更算子完整 paramsInfo（仅变更算子）
- Groovy 脚本（diff 片段或完整脚本）
- 变更清单（✅ 可实施 / ⚠️ 待确认）

主 Agent 收到全部结果后，**分两批输出**：

**第一批（立即可实施，无阻塞项）**：

```
[飞天服务编排变更方案 - 第一批：可立即实施]
service_key: 6_xxx  (modify)
  变更算子: 算子名 | 变更类型
  Groovy 关键变更: （≤20行）
  变更清单: ✅ 全部可实施
```

**⚠️ 等用户确认第一批后，再输出第二批。**

**第二批（有阻塞项，需确认后方可实施）**：

```
[飞天服务编排变更方案 - 第二批：有待确认项]
service_key: 6_yyy  (modify)
  变更算子: 算子名 | 变更类型
  Groovy 关键变更: （≤20行）
  阻塞项:
    ⚠️ columnId 待数仓确认：{字段名} → {负责方}
    ⚠️ 意图归因表口径ID：{描述} → {负责方}

整体阻塞项汇总（所有 ⚠️ 待确认项）：
  优先级 | 阻塞项 | 影响服务 | 负责方

提示: 以上方案待人工确认后，由用户手动在飞天平台完成写入
```

---

## Step 2：文档编写

基于 Step 1 全部结论，主 Agent 撰写技术文档后写入学城：

```Shell
oa-skills citadel createDocument \
  --parentId {父文档 contentId} \
  --title "{文档标题}" \
  --mis chenxiaokai04 \
  --content "<文档内容>"
```

文档结构：

```
1. 迭代需求概述
2. 技术实现方案
   - 每个新增/修改接口的变更内容
   - 请求字段（condition key 名）
   - 响应字段（propertyName，来自飞天字段解析）
3. 数据流设计
   - 接口名 → service_key → 底层表 → 口径ID
4. 飞天服务编排变更说明（完整版）
   - 每个 service_key 的完整 DAG 拓扑图
   - 每个变更算子的完整 paramsInfo 定义
   - 完整 Groovy param_logic 脚本（含 TODO 占位注释）
   - 变更清单（✅ 可实施 / ⚠️ 待确认）及阻塞项说明
   - 提示：编排写入由开发人员手动在飞天平台完成
5. 口径字段说明
   - 字段名 → columnId → 业务含义（来自 1.1 + 1.3 实时解析）
6. 数据库表字段说明
   - 表名 + 主键 + 字段列表（来自 1.3 DDL 解析）
7. 前后端接口对接说明
   - 新增/变更的请求参数（名称、类型、默认值、行为约定）
   - 新增响应字段（propertyName、valueType、数据路径）
   - Tip 字段变更明细
   - 枚举值变更（如 searchIntent 新增意图类型，需前端同步更新）
   - 联调阻塞项优先级表（P0/P1，按影响范围排序）
```

文档写入后，读取文档验证内容已正确写入：

```Shell
oa-skills citadel getDocumentCitadelMd --contentId {新文档ID} --mis chenxiaokai04
```

确认关键章节标题和内容存在后，输出文档链接。

---

## Step 3：开发阶段

基于 Step 1 全部结论直接编码。KM 文档、飞天服务编排信息无需重新读取，直接复用阶段一的结论。源码可按需读取定位改动点。

编码完成后必须执行：

```Shell
mvn compile -DskipTests
```

BUILD SUCCESS 才算完成，有报错必须修复后重新编译，不允许跳过。不要执行 git commit，等待人工审核。

输出：

```
[开发完成状态]
- 已实现模块：
- 代码路径：（文件路径 + 关键改动行号）
- 新增/修改字段 propertyName：（来自飞天服务实时解析的精确字段名，不允许猜测）
- 编译结果：BUILD SUCCESS
- 未提交原因：等待人工审核
- 飞天编排变更状态：设计已完成（见 2.3 方案），写入操作由用户手动在飞天平台完成
```

---

## 执行注意事项

- **上下文保护**：KM 文档、源码、飞天服务解析全部走 subagent，每个 subagent 返回摘要 ≤1000 字，主 Agent 不直接读取任何原始文件内容。
- **严格顺序**：阶段一（1.1 → 1.2a+1.2b 并发 → 1.3 并发 → 1.4）必须全部完成并经用户确认后，才能进入阶段二（2.1 → 2.2+2.3 并发）。
- **上下文注入**：2.1 的 subagent prompt 中注入阶段一全部输出；2.3 的 subagent prompt 中注入 2.1 的相关需求条目（existing_snapshot 由 subagent 内部实时获取）。
- **图片内容兜底**：KM 文档若含图片，subagent 使用 browser-action 截图 + Read 工具读取，确保不遗漏图片中的关键信息。
- **feitian-service-analyzer / feitian-arrange-designer 均在 general-purpose subagent 中执行**：具备 Skill + Bash 全部工具权限。
- **并发派遣**：1.2a 与 1.2b、1.3 各服务、2.3 各服务均可在同一条消息中同时派遣。
- **字段名不允许猜测**：所有 propertyName 必须来自 feitian-service-analyzer 解析的实际字段名。
- **以最终方案会议纪要为准**：与 PRD 有出入时以会议纪要为准。
- **编译强制验证**：每次代码变更后必须执行 `mvn compile -DskipTests`，BUILD SUCCESS 才算完成。
- **飞天编排不执行写入**：2.3 只输出设计方案，飞天平台的实际写入由用户手动完成。
- **2.3 实时快照优先**：each subagent 在内部实时调用 feitian-service-analyzer 获取最新快照，历史快照（阶段一结论）仅作参考对比，不作为 existing_snapshot 直接使用。
