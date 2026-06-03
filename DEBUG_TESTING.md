# Kimi CLI 工具调用测试指南

本指南说明如何测试和调试 Kimi CLI 中的工具调用功能。

## 快速开始

### 方式 1: 使用简化的调试脚本 (debug_kimi.py)

最简单的方式，直接在 IDE 中运行：

```bash
# PyCharm: 右键 debug_kimi.py → Debug 'debug_kimi'
# VS Code: F5 运行（配置好 launch.json）
```

**修改测试场景：**

编辑 `debug_kimi.py` 的 `TEST_MODE` 变量：

```python
# 选择要测试的模式（修改这里改变测试内容）
TEST_MODE = TestMode.TOOL_CHAIN  # ← 改这里

# 可选值：
# - TestMode.INTRO           # 简单的问候
# - TestMode.READ_FILE       # 文件读取工具
# - TestMode.SHELL_CMD       # Shell 命令工具
# - TestMode.TOOL_CHAIN      # 多步工具调用链
# - TestMode.MULTI_TOOLS     # 并行工具调用
```

---

### 方式 2: 使用高级调试脚本 (debug_tool_call.py)

更灵活的方式，支持多种测试模式：

```bash
# 完整 CLI 模式（默认）
python debug_tool_call.py

# 直接测试工具调用（绕过 CLI 层）
python debug_tool_call.py --mode direct

# 测试 Kosong 框架的单步执行
python debug_tool_call.py --mode step

# 在 IDE 中调试
# PyCharm: 右键 debug_tool_call.py → Debug 'debug_tool_call'
```

---

## 测试场景详解

### 场景 1: 文件读取工具 (READ_FILE)

**测试内容：**
- 使用 `read_file` 工具读取本地文件
- 验证工具调用的参数传递
- 检查返回值的处理

**预期流程：**
```
用户输入 (1 step)
  ↓
LLM 决定调用 read_file 工具
  ↓
执行 read_file 工具
  ↓
LLM 处理返回结果
  ↓
返回最终回复
```

**调试点：**
- 观察 LLM 是否正确识别用户需要读文件
- 检查工具参数是否正确传递
- 验证文件内容是否正确返回

---

### 场景 2: Shell 命令工具 (SHELL_CMD)

**测试内容：**
- 使用 `bash` 工具执行 Shell 命令
- 验证命令执行和结果返回
- 检查错误处理

**预期流程：**
```
用户输入 (1-2 steps)
  ↓
LLM 决定调用 bash 工具
  ↓
执行 bash 命令
  ↓
LLM 分析命令结果
  ↓
返回最终回复
```

**调试点：**
- 监控 bash 工具的执行时间
- 检查命令输出是否完整
- 验证错误信息处理

---

### 场景 3: 多步工具调用链 (TOOL_CHAIN)

**最重要的测试场景！** 这会触发多个 Step 和多个工具调用。

**测试内容：**
- 读取 pyproject.toml 文件
- 写入文件
- 再次读取文件验证

**预期流程：**
```
Step 1: 用户输入
  ↓ LLM 调用 read_file
  ↓

Step 2: 处理 read_file 结果
  ↓ LLM 调用 write_file
  ↓

Step 3: 处理 write_file 结果
  ↓ LLM 调用 read_file 验证
  ↓

Step 4: 处理验证结果
  ↓ LLM 没有工具调用
  ↓ 返回最终回复
```

**关键观察点：**
- 观察 Agent 循环如何处理多个 Step
- 检查上下文是否正确保存工具调用结果
- 验证 Token 使用情况
- 确认上下文压缩（如果触发）

**调试重点：**
```python
# 在 kimisoul.py 中设置断点：

# 1. _agent_loop() 的每次迭代
# 查看 step_no 如何增加，检查循环何时停止
step_no += 1  # ← 断点

# 2. _step() 返回的结果
step_outcome = await self._step()  # ← 断点
# 检查 stop_reason 和 tool_calls

# 3. 工具执行的等待
results = await result.tool_results()  # ← 断点
# 查看每个工具的返回值

# 4. 上下文更新
await asyncio.shield(self._grow_context(result, results))  # ← 断点
# 验证消息被正确添加到历史
```

---

### 场景 4: 并行工具调用 (MULTI_TOOLS)

**测试内容：**
- 执行多个工具调用
- 验证并行执行能力

**预期行为：**
- 如果 LLM 支持并行工具调用，这些工具应该并行执行
- 如果不支持，会逐个执行

---

## 调试技巧

### 1. 设置日志级别

```python
# 在 debug_kimi.py 或 debug_tool_call.py 开始处添加

import logging
logging.basicConfig(level=logging.DEBUG)

# 或针对特定模块
logging.getLogger("kimi_cli.soul.kimisoul").setLevel(logging.DEBUG)
logging.getLogger("kosong").setLevel(logging.DEBUG)
```

### 2. 在关键位置设置断点

**在 IDE 中：**
- PyCharm: 点击代码行号旁的空白处添加断点
- VS Code: F9 或点击行号旁

**重要的断点位置：**

```python
# 1. KimiSoul._agent_loop() - 每个 Step 的开始
# 文件: src/kimi_cli/soul/kimisoul.py 行 395
while True:
    step_no += 1  # ← 断点：观察循环进度

# 2. KimiSoul._step() - 单步执行
# 文件: src/kimi_cli/soul/kimisoul.py 行 490
result = await _kosong_step_with_retry()  # ← 断点：查看 LLM 响应

# 3. 工具执行
# 文件: src/kimi_cli/soul/kimisoul.py 行 503
results = await result.tool_results()  # ← 断点：查看工具结果

# 4. 决定是否继续
# 文件: src/kimi_cli/soul/kimisoul.py 行 540-542
if result.tool_calls:
    return None  # ← 断点：继续循环
return StepOutcome(...)  # ← 断点：停止循环
```

### 3. 检查上下文状态

在调试器中执行这些命令：

```python
# 查看当前消息历史
soul._context.history
# 应该看到用户消息 + 助手消息 + 工具调用 + 工具结果

# 查看 Token 使用
soul._context.token_count

# 查看检查点
soul._context.n_checkpoints

# 查看 Agent 配置
soul._agent.name
soul._agent.system_prompt
len(soul._agent.toolset.tools)
```

### 4. 监控工具调用过程

```python
# 在 toolset.py 或工具实现处添加日志

# 工具被调用时
logger.info(f"Tool {tool_name} called with args: {args}")

# 工具执行完成时
logger.info(f"Tool {tool_name} result: {result}")
```

---

## 常见问题排查

### 问题 1: LLM 不调用工具

**症状：** Agent 直接返回文本，不调用任何工具

**排查步骤：**
1. 检查 LLM 是否支持工具调用
   ```python
   print(soul._runtime.llm.capabilities)
   # 应该包含 ModelCapability.TOOL_USE
   ```

2. 检查工具是否正确加载
   ```python
   print([tool.name for tool in soul._agent.toolset.tools])
   ```

3. 检查系统提示词是否正确
   ```python
   print(soul._agent.system_prompt)
   ```

### 问题 2: 工具调用失败

**症状：** 工具返回错误而不是结果

**排查步骤：**
1. 设置断点在 `_grow_context()` 查看工具结果
2. 检查工具参数是否正确
3. 查看工具的错误日志

### 问题 3: Agent 循环无限运行

**症状：** Step 数一直在增加

**排查步骤：**
1. 检查 `max_steps_per_turn` 配置
2. 在 `_agent_loop()` 中设置断点，查看每个 Step 的 `tool_calls`
3. 检查是否有工具一直返回结果

### 问题 4: Token 溢出导致上下文压缩

**症状：** 看到 "Context too long, compacting..." 日志

**这是正常的！** 上下文压缩是为了处理长对话。

**调试上下文压缩：**
```python
# 查看压缩前后的消息数
before = len(soul._context.history)
await soul.compact_context()
after = len(soul._context.history)
print(f"Compaction: {before} → {after} messages")
```

---

## 性能分析

### 测量 Step 执行时间

```python
import time

async def timed_step():
    start = time.time()
    result = await soul._step()
    elapsed = time.time() - start
    print(f"Step took {elapsed:.2f}s")
    return result
```

### 监控 Token 使用

```python
# 在每个 Step 后
print(f"Context tokens: {soul._context.token_count}")
print(f"Usage: {soul.status.context_usage * 100:.1f}%")
```

---

## 下一步

完成测试后：

1. **修改工具实现** 进行测试
   - 添加日志
   - 修改参数处理
   - 添加新工具

2. **编写单元测试** 进行验证
   - 在 `tests/` 目录添加测试
   - 运行 `make test` 验证

3. **提交变更** 到 Git
   ```bash
   git add debug_kimi.py debug_tool_call.py
   git commit -m "feat: add tool call testing scripts"
   ```

---

## 相关代码位置

- **Agent 循环**：`src/kimi_cli/soul/kimisoul.py`
- **单步执行**：`src/kimi_cli/soul/kimisoul.py` (line 459)
- **工具集**：`src/kimi_cli/soul/toolset.py`
- **工具实现**：`src/kimi_cli/tools/`
- **Kosong 框架**：`packages/kosong/src/kosong/`

---

## 更多信息

查看以下文档了解更多：
- AGENTS.md - Agent 架构文档
- src/kimi_cli/soul/ - Soul 实现
- packages/kosong/ - Kosong LLM 框架

