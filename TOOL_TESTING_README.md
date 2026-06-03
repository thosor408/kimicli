# 工具调用测试完整指南

👋 欢迎！这个目录包含了为测试 Kimi CLI 工具调用而创建的所有文件。

## 🚀 快速入门（选一个开始）

### 方式 1️⃣：最简单（推荐新手）
```bash
# 编辑 TEST_MODE 变量，选择测试场景
nano debug_kimi.py

# 在 PyCharm 中右键 → Debug 'debug_kimi'
# 或运行：
python debug_kimi.py
```
**特点：** 最直观，多个预设场景可选

---

### 方式 2️⃣：最灵活（推荐中级）
```bash
# 直接测试工具调用，推荐这个
python debug_tool_call.py --mode direct

# 或其他模式
python debug_tool_call.py --mode full    # 完整 CLI
python debug_tool_call.py --mode step    # Kosong 框架
```
**特点：** 支持多种模式，更好的调试能力

---

### 方式 3️⃣：最精准（推荐高级）
```bash
# 列出所有可用工具
python test_single_tool.py help

# 测试单个工具（无需 LLM）
python test_single_tool.py read_file '{"path": "/etc/hostname"}'
python test_single_tool.py bash '{"command": "uname -a"}'
```
**特点：** 隔离测试，直接调用工具实现

---

## 📚 文档列表

| 文件 | 说明 | 何时阅读 |
|------|------|---------|
| **TOOL_CALL_QUICK_START.md** | ⭐ 快速参考 | 第一次使用时 |
| **TOOL_CALL_TESTING_SUMMARY.md** | 完整总结 | 需要详细说明时 |
| **DEBUG_TESTING.md** | 深度指南 | 进行高级调试时 |
| **debug_kimi.py** | 简单脚本 | 快速测试 |
| **debug_tool_call.py** | 高级脚本 | 深入调试 |
| **test_single_tool.py** | 单工具测试 | 工具开发 |

---

## 🎯 我该用哪个？

### "我是新手，第一次测试工具"
➡️ 使用 `debug_kimi.py`，改 `TEST_MODE = TestMode.TOOL_CHAIN`

### "我想看 Agent 如何多步推理"
➡️ 使用 `debug_tool_call.py --mode direct`，在 `_agent_loop()` 设置断点

### "我在开发新工具"
➡️ 使用 `test_single_tool.py` 隔离测试该工具

### "我被卡住了"
➡️ 先看 `TOOL_CALL_QUICK_START.md`，再看 `常见快速问题` 章节

### "我想深入学习"
➡️ 按顺序读：
1. `TOOL_CALL_QUICK_START.md` - 快速概览
2. `TOOL_CALL_TESTING_SUMMARY.md` - 完整流程
3. `DEBUG_TESTING.md` - 深度指南

---

## 📊 测试场景对照

| 场景 | 用途 | 工具数 | 步数 | 文件 |
|------|------|--------|------|------|
| **基础** | 测试 LLM 连接 | 0 | 1 | `debug_kimi.py: INTRO` |
| **单工具** | 测试文件读取 | 1 | 2 | `debug_kimi.py: READ_FILE` |
| **命令** | 测试 Shell 命令 | 1 | 2 | `debug_kimi.py: SHELL_CMD` |
| **链式** | ⭐ 多步推理 | 3+ | 3+ | `debug_kimi.py: TOOL_CHAIN` |
| **并行** | 并行工具执行 | 2+ | 2+ | `debug_kimi.py: MULTI_TOOLS` |
| **隔离** | 单工具开发 | 1 | 0 | `test_single_tool.py` |

---

## 🔍 关键调试位置

### 在 PyCharm 中设置断点

**文件：** `src/kimi_cli/soul/kimisoul.py`

关键行数：
- **行 395**: `while True:` - Agent 循环开始，观察每个 Step
- **行 403**: `approval_task = ...` - 批准请求处理
- **行 408-415**: `if should_auto_compact()` - 上下文压缩
- **行 420**: `step_outcome = await self._step()` - Step 结果
- **行 490-542**: `_step()` 方法完整流程
- **行 503**: `results = await result.tool_results()` - 工具执行结果
- **行 540-542**: 决定是否继续循环

### 观察这些变量

```python
# 在调试器的 Variables 面板中查看
result.tool_calls          # 当前工具调用列表
step_outcome.stop_reason   # 停止原因
soul._context.token_count  # 当前 Token 数
soul.status.context_usage  # 上下文使用百分比
```

---

## ⚡ 常用命令速查

```bash
# 列出所有可用工具
python test_single_tool.py help

# 测试读文件工具
python test_single_tool.py read_file '{"path": "debug_kimi.py"}'

# 测试 Shell 工具
python test_single_tool.py bash '{"command": "echo test"}'

# 测试写文件工具
python test_single_tool.py write_file '{"path": "/tmp/test.txt", "contents": "hello"}'

# 运行完整测试链
python debug_tool_call.py --mode direct

# 在项目中运行 Kimi
python -m kimi_cli.cli --print
```

---

## 🐛 常见问题 3 秒答案

| 问题 | 答案 |
|------|------|
| **工具没被调用？** | 检查 `result.tool_calls` 是否为空 |
| **Agent 无限循环？** | 检查 `stop_reason` 是否永远不是 `"no_tool_calls"` |
| **看不到工具输出？** | 启用 DEBUG 日志：`logging.basicConfig(level=logging.DEBUG)` |
| **工具参数错误？** | 用 `test_single_tool.py` 直接测试该工具 |
| **Token 溢出？** | 这是正常的，会自动触发上下文压缩 |

---

## 📈 学习进度

- [ ] **第 1 天**（30 分钟）
  - [ ] 运行 `debug_kimi.py`，尝试各种 TEST_MODE
  - [ ] 观察 LLM 的输出和行为
  - [ ] 读 `TOOL_CALL_QUICK_START.md`

- [ ] **第 2 天**（1-2 小时）
  - [ ] 运行 `debug_tool_call.py --mode direct`
  - [ ] 设置断点在 `_agent_loop()` 和 `_step()`
  - [ ] 观察多步推理的完整过程
  - [ ] 读 `TOOL_CALL_TESTING_SUMMARY.md`

- [ ] **第 3 天**（2+ 小时）
  - [ ] 使用 `test_single_tool.py` 开发新工具
  - [ ] 修改现有工具进行测试
  - [ ] 添加自己的工具实现
  - [ ] 编写单元测试

---

## 🎓 架构理解

### 简化的工作流程

```
用户输入
  ↓
KimiSoul._turn()
  ↓
KimiSoul._agent_loop()  ← ⭐ 核心循环
  │
  └─ while True:
       ├─ Step 1: LLM 推理 + 工具调用
       ├─ Step 2: 工具执行 + 结果处理
       ├─ Step 3: 检查是否继续
       └─ ...直到 no_tool_calls
  ↓
返回最终结果
```

### 关键概念

- **Step**: 一次 LLM 推理 + 工具执行的原子操作
- **Turn**: 一个用户输入从开始到完成的整个过程（包含多个 Steps）
- **Tool Call**: LLM 请求执行一个工具
- **Tool Result**: 工具执行后的返回值

---

## 🔗 相关源文件

- **核心 Agent 循环**: `src/kimi_cli/soul/kimisoul.py`
- **工具集管理**: `src/kimi_cli/soul/toolset.py`
- **工具实现**: `src/kimi_cli/tools/`
- **Kosong 框架**: `packages/kosong/src/kosong/`
- **上下文管理**: `src/kimi_cli/soul/context.py`
- **消息模型**: `packages/kosong/src/kosong/message.py`

---

## 💡 高级技巧

### 技巧 1: 监控 Token 使用

```python
# 在任何时刻执行
print(f"Context: {soul._context.token_count} / {soul._runtime.llm.max_context_size}")
print(f"Usage: {soul.status.context_usage * 100:.1f}%")
```

### 技巧 2: 查看消息历史

```python
# 查看当前对话历史
for i, msg in enumerate(soul._context.history):
    print(f"[{i}] {msg.role}: {msg.extract_text()[:100]}")
```

### 技巧 3: 追踪工具调用

```python
# 在 _step() 后查看
for tc in result.tool_calls or []:
    print(f"Tool: {tc.function.name}")
    print(f"Args: {tc.function.arguments}")
```

---

## ✅ 测试清单

在提交代码之前，确保检查了：

- [ ] LLM 已正确配置
- [ ] 工具列表正确加载
- [ ] 工具调用正确传递参数
- [ ] 工具返回结果正确处理
- [ ] Agent 循环正确停止
- [ ] 没有无限循环
- [ ] 上下文没有溢出
- [ ] 所有工具都有单元测试

---

## 🚢 下一步

1. **现在**: 选择一种方式，运行第一个测试
2. **今天**: 完成基础测试，理解工具调用流程
3. **本周**: 测试多个工具和场景
4. **本月**: 开发新工具或优化现有工具

---

## 📞 需要帮助？

查看对应的文档：

| 问题类型 | 文档 |
|---------|------|
| 快速问题 | `TOOL_CALL_QUICK_START.md` |
| 使用教程 | `TOOL_CALL_TESTING_SUMMARY.md` |
| 深度调试 | `DEBUG_TESTING.md` |
| 代码示例 | `debug_tool_call.py` 中的注释 |

---

**祝你测试愉快！** 🎉

有任何问题都可以参考文档或直接查看源代码。

