# KimiCLI 源码分析（二）：动态子Agent、Shell工具与MCP通信

# 动态子 Agent 恢复详解

## 核心概念

用户之前通过 `/task` 工具创建过动态子 Agent，Kimi 启动时会自动恢复它们。这与固定子 Agent（在 YAML 中定义、每次启动都加载）不同——动态子 Agent 是临时创建的，需要从 session 状态中恢复。

---

## 代码逐行讲解

### 第1步：判断是否需要恢复

```Python
if _restore_dynamic_subagents:

```

`_restore_dynamic_subagents` 参数控制是否恢复动态子 Agent：主 Agent 启动时为 `True`（需要恢复），固定子 Agent 启动时为 `False`（不递归恢复）。

为什么要这样区分？

```
主 Agent 启动（_restore_dynamic_subagents=True）
  ├─ 加载固定子 Agent（coder、reviewer 等）
  │  └─ 每个固定子 Agent 启动时 _restore_dynamic_subagents=False
  │     （避免无限递归）
  └─ 恢复动态子 Agent（用户之前创建的）

固定子 Agent 启动（_restore_dynamic_subagents=False）
  ├─ 不恢复动态子 Agent
  └─ 直接加载自己的工具，结束

```

---

### 第2步：遍历保存的动态子 Agent

```Python
for subagent_spec in runtime.session.state.dynamic_subagents:

```

`runtime.session.state.dynamic_subagents` 是之前保存的动态子 Agent 记录，持久化在 `~/.kimi/sessions/<session_id>/state.json` 中：

```JSON
{
  "dynamic_subagents": [
    {
      "name": "code-analyzer",
      "system_prompt": "You are a code analyzer. ..."
    },
    {
      "name": "bug-finder",
      "system_prompt": "You are a bug finder. ..."
    }
  ]
}

```

每条记录是一个 `DynamicSubagentSpec`，包含 `name`（子 Agent 名字）和 `system_prompt`（系统提示词）。

---

### 第3步：检查是否已存在

```Python
if subagent_spec.name not in runtime.labor_market.subagents:

```

避免重复创建——如果某种原因导致同名子 Agent 已经存在于 labor_market，就直接跳过。

---

### 第4步：创建动态子 Agent

```Python
subagent = Agent(
    name=subagent_spec.name,
    system_prompt=subagent_spec.system_prompt,
    toolset=toolset,
    runtime=runtime.copy_for_dynamic_subagent(),
)

```

四个关键部分：

**name 和 system_prompt**：直接从保存的记录恢复，不重新渲染，保证行为一致。

**toolset**：动态子 Agent 共享主 Agent 的工具集，不需要重新加载工具，所有动态子 Agent 访问同样的 Shell、ReadFile、WriteFile 等工具。对比固定子 Agent——固定子 Agent 有自己独立的 toolset（第303行加载）。

**runtime**：通过 `runtime.copy_for_dynamic_subagent()` 创建 Runtime 副本，有共享部分（config、oauth、llm、session、environment、skills）和独立部分（新的 `DenwaRenji` 对话记录管理）。最关键的差异是 `labor_market` 是共享的：

```Python
def copy_for_dynamic_subagent(self) -> Runtime:
    return Runtime(
        # 共享：
        config=self.config,
        llm=self.llm,
        session=self.session,
        # ...
        # ★ 关键：共享 labor_market
        labor_market=self.labor_market,
        # 独立：
        denwa_renji=DenwaRenji(),
    )

```

为什么动态子 Agent 共享 `labor_market`？因为动态子 Agent 可能还要创建自己的子 Agent，这些孙子 Agent 也需要加入同一个 labor_market，从而对主 Agent 可见。固定子 Agent 则有自己独立的 labor_market（隔离），看不到其他固定子 Agent。

---

### 第5步：注册到 LaborMarket

```Python
runtime.labor_market.add_dynamic_subagent(subagent_spec.name, subagent)

```

把恢复的子 Agent 加入 labor_market，主 Agent 就可以通过名字找到它并分配任务。

---

## 完整流程

### 用户创建动态子 Agent 的过程

```
用户：/task 分析这段代码
  ↓
LLM 使用 Task 工具
  ├─ 创建新的子 Agent："code-analyzer"
  ├─ 给它一个 system_prompt
  ├─ 加入 labor_market
  └─ 保存到 session.state.dynamic_subagents

子 Agent 运行...

用户退出 Kimi → session 保存到 ~/.kimi/sessions/<id>/state.json

```

### Kimi 重新启动的过程

```
Kimi 启动
  ↓
load_agent(..., _restore_dynamic_subagents=True)
  ├─ 加载系统提示词
  ├─ 加载固定子 Agent
  ├─ 加载工具、MCP 工具
  └─ 恢复动态子 Agent（这段代码）
     ├─ 读取 session.state.dynamic_subagents
     ├─ 遍历每个保存的子 Agent
     ├─ 创建 Agent 对象
     │  ├─ name: "code-analyzer"
     │  ├─ system_prompt: (从保存恢复)
     │  ├─ toolset: (共享主 Agent 的工具集)
     │  └─ runtime: (共享 labor_market 的动态副本)
     └─ add_dynamic_subagent("code-analyzer", agent)

启动完成！用户可以继续使用之前创建的子 Agent

```

---

## 固定子 Agent vs 动态子 Agent 对比

| 方面 | 固定子 Agent | 动态子 Agent |
| --- | --- | --- |
| 定义方式 | YAML 中定义 | 用户通过 `/task` 创建 |
| 加载时机 | 启动时（第276-284行） | 恢复时（第321-332行） |
| system_prompt | 从文件读取 | 从 session 状态恢复 |
| toolset | 自己的独立工具集 | 共享主 Agent 的工具集 |
| labor_market | 独立（隔离） | 共享主 Agent 的 |
| 持久化方式 | 固定不变（YAML） | 保存到 session 状态 |
| `_restore_dynamic_subagents` | False（不递归恢复） | True（可以恢复自己的子 Agent） |

---

## 关键设计点

**LaborMarket 的两重设计**：固定子 Agent 之间彼此隔离（各有独立 labor_market），动态子 Agent 之间彼此可见（共享主 Agent 的 labor_market）。这样固定子 Agent 不会互相干扰，而动态子 Agent 可以协作。

**工具共享**：动态创建时不用重新加载工具，所有动态子 Agent 天然共享同一套工具，既省资源又保证一致性。

**系统提示词完整保存**：恢复时直接用保存的 `system_prompt`，不重新渲染，保证子 Agent 重启后行为与创建时完全一致。

---

## 一句总结

**这段代码恢复用户之前创建的动态子 Agent：从 session 状态读取子 Agent 记录，重新创建 Agent 对象，与主 Agent 共享 labor_market 和 toolset，让用户重启 Kimi 后可以无缝继续使用之前创建的子 Agent**。
