# 三个 Skill 的定位与分工：dw-solution-parser / feitian-service-analyzer / feitian-arrange-designer

好，三个 skill 的内容都清楚了。下面系统讲解。

---

## 三个 Skill 的定位与分工

先说清楚各自是干什么的：

**dw-solution-parser** 是「读文档」的。它的输入是学城数仓技术方案文档链接，输出是两份结构化信息：一份给后端开发用（表名、DDL），一份给飞天编排用（口径 ID、字段映射、过滤条件）。它是整个流程的「信息入口」。

**feitian-service-analyzer** 是「读现有服务」的。它的输入是一个 service_key，输出是对这个飞天服务的完整理解：算子结构、口径 SQL、底层表、入参逻辑。它既可以单独使用（你想搞清楚某个服务是干什么的），也可以被 dw-solution-parser 以 subagent 方式调用，此时它会额外输出一个结构化 JSON 块供主流程使用。

**feitian-arrange-designer** 是「出方案」的。它的输入是需求描述 + 现有编排快照（可选）+ 口径字段数据（可选），输出是完整的编排设计方案：Mermaid DAG 图、每个变更算子的参数 JSON、Groovy 脚本。

---

## 四种典型开发场景

### 场景一：全新需求，从零建服务

这是最简单的路径，只需要两个 skill。

**输入条件**：学城数仓技术方案文档链接（必须）+ 需求描述（可以是口头说明）。

**流程**：dw-solution-parser 读文档 → 输出 Part 2 飞天编排信息 → 询问是否继续 → 用户选「新建服务」→ dw-solution-parser 自动构造 `feitian_design_context`（mode=create）→ 启动 feitian-arrange-designer → 输出完整编排设计。

feitian-arrange-designer 拿到 `feitian_design_context` 后，因为 `caliber_columns` 已经由 dw-solution-parser 填好，它会跳过 tianyi 口径查询，直接进入编排设计阶段。

**输出**：Mermaid DAG 图 + 每个算子的完整参数 JSON + Groovy 脚本 + 变更清单。

---

### 场景二：迭代需求，修改已有服务，有数仓文档

这是最完整的三 skill 串联路径，也是最常见的迭代场景。

**输入条件**：学城数仓技术方案文档链接（必须）+ 需求描述 + 要修改的 service_key（必须）。

**流程**：

dw-solution-parser 读文档，输出 Part 2 后询问用户。用户选「修改服务 {service_key}」，此时 dw-solution-parser 进入 B-2 路径，以 subagent 方式启动 feitian-service-analyzer，传入 `<analyzer_call_context>`（包含 service_key 和 require_structured_output=true）。

feitian-service-analyzer 完整执行：查编排逻辑 → 处理占位符 → 精确匹配口径 → 查底层表 → 生成自然语言报告，然后在报告末尾额外输出 `<service_analysis_result>` JSON 块。

dw-solution-parser 从这个 JSON 块里提取 existing_snapshot（含原始 UUID）、current_caliber_ids、current_fields，做三层 Gap 预分析（口径层/字段层/维度层），生成 gap_summary，然后把 existing_snapshot + pre_analysis（含 caliber_columns 和 gap_summary）合并成 `feitian_design_context`，启动 feitian-arrange-designer。

feitian-arrange-designer 拿到后，两个跳过叠加：existing_snapshot 已有所以跳过 DB 查询，caliber_columns 已有所以跳过 tianyi 口径查询，直接进入 Gap 分析和方案输出。

**输出**：feitian-service-analyzer 的自然语言服务理解报告 + feitian-arrange-designer 的完整改造方案（含 Mermaid DAG、变更算子参数、Groovy 脚本）。

---

### 场景三：迭代需求，只知道要改哪个服务，没有数仓文档

有时候需求很小，或者数仓文档还没写好，但你已经知道要改哪个服务、改什么。

**输入条件**：service_key（必须）+ 需求描述（口头或文字，必须）。不需要数仓文档链接。

**流程**：直接启动 feitian-service-analyzer，分析现有服务，理解当前编排逻辑。然后直接启动 feitian-arrange-designer，把 feitian-service-analyzer 输出的 `<service_analysis_result>` 中的 existing_snapshot 手动传入，需求描述作为 requirement.content，不传 caliber_columns（feitian-arrange-designer 会自己去 tianyi 查口径）。

**输出**：服务理解报告 + 改造方案。这条路径 feitian-arrange-designer 需要自己查口径，比场景二慢一些，但不需要数仓文档。

---

### 场景四：只想理解某个服务，不做改造

纯粹的「读懂现有服务」场景，只用 feitian-service-analyzer。

**输入条件**：service_key 或服务名称（必须）。

**流程**：feitian-service-analyzer 独立执行完整流程：查编排 → 处理占位符 → 精确匹配口径 → 查底层表 → 生成报告。

**输出**：自然语言功能报告，包含服务概述、数据流程、核心口径 SQL 解析、底层表结构、入参说明、输出字段列表。不输出 `<service_analysis_result>` JSON 块（那个只在被 subagent 调用时才输出）。

---

## 各 Skill 的输入/输出汇总

|  | dw-solution-parser | feitian-service-analyzer | feitian-arrange-designer |
| --- | --- | --- | --- |
| **必须输入** | 学城文档链接 | service_key | 需求描述 |
| **可选输入** | 需求描述（用于 gap_summary） | — | existing_snapshot、caliber_columns、gap_summary |
| **核心输出** | Part 1（后端建表信息）+ Part 2（飞天编排信息）+ Part 3（快速参考卡） | 自然语言服务理解报告 + `<service_analysis_result>` JSON（subagent 模式） | Mermaid DAG + 算子参数 JSON + Groovy 脚本 + 变更清单 |
| **传递给下游** | `feitian_design_context`（含 caliber_columns + existing_snapshot） | `existing_snapshot`、`current_caliber_ids`、`current_fields` | — |

---

## 关键的「跳过」机制

feitian-arrange-designer 有两个耗时步骤可以被跳过，理解这个对效率很重要：

`existing_snapshot` 传入 → 跳过 Phase 1 的 DB 查询（省去查 feitian_platform_service_arrange_info 表和解析 arrange_logic JSON 的时间）。

`caliber_columns` 传入 → 跳过 tianyi 口径查询（省去逐个调用 tianyi 接口拉取字段列表的时间）。

场景一（新建）只能跳过口径查询。场景二（三 skill 串联）两个都能跳过，是最快的路径。场景三（无文档）只能跳过 DB 查询。

---

## 一个容易踩的坑

feitian-service-analyzer 的 Step 1.6（占位符处理）是必做步骤，不能跳过。有些服务的 arrange_logic 里 columnId 写的是 `${xxx}` 这样的占位符，真实值在 test_result 的测试用例里。如果跳过这步，后续口径匹配会全部失败，导致 feitian-arrange-designer 拿到的 existing_snapshot 里字段信息是空的，Gap 分析就会出错。这也是为什么 B-2 路径要调用 feitian-service-analyzer 而不是自己实现解析——自实现的脚本处理不了这个占位符陷阱。
