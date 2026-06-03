# 调试动态 Agent 恢复流程指南

## 概述

这套调试脚本和指南帮助你理解和调试 `load_agent()` 中动态 Agent 恢复的代码部分（第 324-332 行）。

## 快速开始

### 第 1 步：创建测试动态 Agent

运行脚本在指定 session 中创建一个动态 Agent 并保存到 `state.json`：

```bash
uv run debug_create_dynamic_agent.py --session-id 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e
```

**输出示例：**
```
✅ Found session in work_dir: /Users/thosor/Desktop/kimi-cli
✅ Sessions dir: /Users/thosor/.kimi/sessions/add8f6150a9b63ea920f743a069bce36
✅ Session dir: /Users/thosor/.kimi/sessions/add8f6150a9b63ea920f743a069bce36/5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e

📊 当前 session 状态:
   - 已有动态 Agent: 0 个

✨ 新增动态 Agent:
   - name: test_debugger
   - system_prompt: You are a test debugger agent for kimi-cli develop...

✅ 已保存到: /Users/thosor/.kimi/sessions/add8f6150a9b63ea920f743a069bce36/5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e/state.json
```

### 第 2 步：查看生成的 state.json

```bash
cat /Users/thosor/.kimi/sessions/add8f6150a9b63ea920f743a069bce36/5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e/state.json
```

**内容应该包括：**
```json
{
  "version": 1,
  "dynamic_subagents": [
    {
      "name": "test_debugger",
      "system_prompt": "You are a test debugger agent for kimi-cli development..."
    }
  ]
}
```

### 第 3 步：运行调试脚本

```bash
uv run debug_restore_dynamic_agent.py
```

这会输出恢复流程的详细信息。

## 代码流程解析

### 恢复动态 Agent 的关键代码

文件：`src/kimi_cli/soul/agent.py`
行数：324-332

```python
# Restore dynamic subagents from persisted session state
# Skip for fixed subagents — they have their own isolated LaborMarket
if _restore_dynamic_subagents:
    for subagent_spec in runtime.session.state.dynamic_subagents:  # 👈 第 324 行
        if subagent_spec.name not in runtime.labor_market.subagents:
            subagent = Agent(
                name=subagent_spec.name,
                system_prompt=subagent_spec.system_prompt,
                toolset=toolset,
                runtime=runtime.copy_for_dynamic_subagent(),
            )
            runtime.labor_market.add_dynamic_subagent(subagent_spec.name, subagent)
```

### 数据流程

```
session_id: 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e
    ↓
load_session_state(session_dir)
    ↓
SessionState(
    dynamic_subagents=[
        DynamicSubagentSpec(name="test_debugger", system_prompt="...")
    ]
)
    ↓
for subagent_spec in runtime.session.state.dynamic_subagents:  # ← 遍历这里
    ↓
创建 Agent 并添加到 labor_market
    ↓
下次启动 kimi 时自动恢复这个 Agent
```

## 设置断点进行调试

### 在 PyCharm 中

1. 打开 `src/kimi_cli/soul/agent.py`
2. 跳转到第 324 行
3. 点击行号左侧设置红点（断点）
4. 运行：`python -m pdb debug_restore_dynamic_agent.py`
5. 调试器将在第 324 行暂停

### 在 VSCode 中

1. 打开 `src/kimi_cli/soul/agent.py`
2. 点击第 324 行左侧的空白处
3. 出现红点表示断点已设置
4. 按 `F5` 或 `Ctrl+F5` 启动调试
5. 或使用命令行：`kimi --session-id 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e`

### 使用 pdb

```bash
python -m pdb debug_restore_dynamic_agent.py
```

在 pdb 提示符下：
```
(Pdb) b src/kimi_cli/soul/agent.py:324  # 设置断点
(Pdb) c  # 继续执行
```

## 关键概念回顾

### DynamicSubagentSpec

```python
class DynamicSubagentSpec(BaseModel):
    name: str                    # Agent 的唯一名称，e.g. "test_debugger"
    system_prompt: str           # Agent 的系统提示词
```

存储在 `runtime.session.state.dynamic_subagents` 中。

### 持久化流程

```
创建 Agent
    ↓
runtime.session.state.dynamic_subagents.append(spec)
    ↓
runtime.session.save_state()
    ↓
state.json 保存到磁盘
    ↓
下次启动 kimi 时从 state.json 读取
    ↓
load_agent() 第 324-332 行恢复 Agent
```

### 固定 Agent vs 动态 Agent

| 特性 | 固定 Agent | 动态 Agent |
|------|----------|----------|
| 定义 | YAML 配置（`agent.yaml`） | 运行时创建（`CreateSubagent` 工具） |
| 加载时机 | 启动时（第 276-284 行） | 启动时从 state.json 恢复（第 324-332 行） |
| 创建方式 | 编辑文件 | LLM 调用工具 |
| 示例 | `default/agent.yaml` 中的 `coder` | 用户通过 `/task` 动态创建 |

## 文件位置总结

```
脚本文件：
  /Users/thosor/Desktop/kimi-cli/
    ├── debug_create_dynamic_agent.py       # 创建测试动态 Agent
    └── debug_restore_dynamic_agent.py      # 调试恢复流程

State.json 位置：
  /Users/thosor/.kimi/sessions/
    └── add8f6150a9b63ea920f743a069bce36/  # 工作目录 hash
        └── 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e/  # Session ID
            └── state.json                   # ← 在这里

源代码：
  /Users/thosor/Desktop/kimi-cli/
    └── src/kimi_cli/
        ├── soul/agent.py                   # load_agent() 第 324-332 行
        ├── session_state.py                # DynamicSubagentSpec 定义
        └── session.py                      # Session 类
```

## 常见问题

### Q: 为什么我的 dynamic_subagents 为空？

A: 这是正常的！只有在你通过 `CreateSubagent` 工具创建了动态 Agent 后，`dynamic_subagents` 才会有值。
使用 `debug_create_dynamic_agent.py` 脚本可以手动创建一个用于调试。

### Q: state.json 保存在哪里？

A:
```
~/.kimi/sessions/{work_dir_hash}/{session_id}/state.json
```

其中 `work_dir_hash` 是工作目录路径的 MD5 哈希。

### Q: 如何清除测试 Agent？

A: 编辑 state.json 文件，删除 `dynamic_subagents` 数组中的相应条目，或运行脚本再次创建时会覆盖。

## 调试流程图

```
启动 kimi
  ↓
KimiCLI.create(session)
  ↓
load_agent(agent_file, runtime, ...)
  ↓
load_agent_spec()  # 加载 YAML 配置
  ↓
第 276 行: 加载固定子 Agent (sub.yaml)
  ↓
第 324 行: 恢复动态子 Agent (state.json)  ← 断点设置在这里
  ↓
for subagent_spec in runtime.session.state.dynamic_subagents:
  ↓
创建 Agent 对象
  ↓
添加到 labor_market
  ↓
返回主 Agent
```

## 下一步

1. ✅ 运行 `debug_create_dynamic_agent.py` 创建测试 Agent
2. ✅ 验证 state.json 内容
3. ✅ 在 IDE 中设置断点到第 324 行
4. ✅ 运行 `debug_restore_dynamic_agent.py` 或 `kimi --session-id ...`
5. ✅ 在调试器中逐步执行代码
6. ✅ 观察变量值的变化

