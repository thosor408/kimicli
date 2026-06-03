# 工具调用测试 - 完整指南总结

## 📋 已为你创建的文件

### 1. **debug_kimi.py** ✨ 推荐新手使用
```bash
# 用法：在 PyCharm 中右键 → Debug
python debug_kimi.py
```

**特点：**
- 🎯 最简单直接的方式
- 📝 可选多种测试场景（修改 `TEST_MODE` 变量）
- 🔄 适合快速原型测试
- 📊 完整的 CLI 流程

**测试场景：**
- `INTRO` - 基础问候测试
- `READ_FILE` - 文件读取工具测试
- `SHELL_CMD` - Shell 命令工具测试
- `TOOL_CHAIN` - ⭐ **多步工具调用链**（最重要）
- `MULTI_TOOLS` - 并行工具调用

---

### 2. **debug_tool_call.py** 🚀 推荐中级用户
```bash
# 模式 1: 直接测试工具调用（推荐）
python debug_tool_call.py --mode direct

# 模式 2: 完整 CLI 测试
python debug_tool_call.py --mode full

# 模式 3: Kosong 框架测试
python debug_tool_call.py --mode step

# 在 IDE 中调试
# PyCharm: 右键 → Debug 'debug_tool_call'
```

**特点：**
- 🎮 灵活的命令行参数
- 🔬 直接跳过 CLI 层，测试 Agent 逻辑
- 📈 三种测试模式可选
- 🐛 更容易设置断点调试

**包含的测试：**
1. 文件读取工具 (read_file)
2. Shell 命令工具 (bash)
3. 多步工具调用链（最复杂的测试）

---

### 3. **test_single_tool.py** 🔧 推荐高级用户
```bash
# 列出所有工具
python test_single_tool.py help

# 测试单个工具
python test_single_tool.py read_file '{"path": "/etc/hostname"}'
python test_single_tool.py bash '{"command": "uname -a"}'
python test_single_tool.py write_file '{"path": "/tmp/test.txt", "contents": "hello world"}'
```

**特点：**
- 🎯 隔离测试单个工具
- 🔍 绕过 LLM，直接调用工具实现
- 📦 适合工具开发和调试
- ⚡ 快速验证工具参数

---

### 4. **DEBUG_TESTING.md** 📚 完整文档
详细的调试指南，包含：
- 测试场景的深度说明
- 断点设置建议
- 常见问题排查
- 性能分析方法

---

### 5. **TOOL_CALL_QUICK_START.md** 🚄 快速参考
快速查询，包含：
- 3 步快速开始
- 常见快速问题
- 一键测试命令
- 关键断点位置

---

## 🎯 使用场景决策树

```
你想要什么？
│
├─ ❓ 第一次尝试工具调用？
│  └─ → 使用 debug_kimi.py，改 TEST_MODE = TOOL_CHAIN
│
├─ ❓ 测试多个工具并观察 Agent 行为？
│  └─ → 使用 debug_tool_call.py --mode direct
│
├─ ❓ 调试某个工具的实现？
│  └─ → 使用 test_single_tool.py
│
├─ ❓ 学习 Agent 的完整工作流程？
│  └─ → 读 DEBUG_TESTING.md 中的"多步工具调用链"章节
│
└─ ❓ 需要快速查找？
   └─ → 查看 TOOL_CALL_QUICK_START.md
```

---

## 🚀 30 秒快速开始

```bash
# 1. 打开项目目录
cd /Users/thosor/Desktop/kimi-cli

# 2. 运行最重要的测试（多步工具调用链）
python debug_tool_call.py --mode direct

# 3. 在 PyCharm 中设置断点观察
# 关键位置: src/kimi_cli/soul/kimisoul.py 行 395 (while True 循环)
```

---

## 📊 测试流程与预期结果

### 场景：多步工具调用链 (TOOL_CHAIN)

**用户输入：**
```
1. 读取 pyproject.toml 文件
2. 写入结果到 /tmp/test_result.txt
3. 读取 /tmp/test_result.txt 验证
```

**预期 Agent 行为：**

```
Step 1: 用户消息
  └─ LLM 决定调用 read_file('pyproject.toml')
  └─ 工具执行并返回内容
  └─ 继续（没有 no_tool_calls）

Step 2: 处理 Step 1 的工具结果
  └─ LLM 分析文件内容并决定调用 write_file()
  └─ 工具执行并返回成功
  └─ 继续（没有 no_tool_calls）

Step 3: 处理 Step 2 的工具结果
  └─ LLM 决定调用 read_file('/tmp/test_result.txt') 验证
  └─ 工具执行并返回内容
  └─ 继续（没有 no_tool_calls）

Step 4: 处理 Step 3 的工具结果
  └─ LLM 没有工具调用，生成最终总结回复
  └─ 停止（返回 stop_reason="no_tool_calls"）
  └─ 返回结果给用户
```

**在调试器中观察：**

| 变量 | Step 1 | Step 2 | Step 3 | Step 4 |
|------|--------|--------|--------|--------|
| `step_no` | 1 | 2 | 3 | 4 |
| `result.tool_calls` | 1 个 | 1 个 | 1 个 | 0 个 ✓ |
| `step_outcome` | None | None | None | StepOutcome |
| 循环继续? | ✓ 是 | ✓ 是 | ✓ 是 | ✗ 否 |

---

## 🐛 调试技巧速查

### 观察点 1: 工具是否被调用？

```python
# 在调试器中执行：
print(f"Tool calls: {result.tool_calls}")

# 预期：
# 文件读取: [ToolCall(function=read_file, ...)]
# 命令执行: [ToolCall(function=bash, ...)]
# 最后一步: [] (空列表，表示没有工具调用)
```

### 观察点 2: Agent 是否会继续循环？

```python
# 关键判断在 kimisoul.py 行 540-542
if result.tool_calls:
    return None  # ← 返回 None = 继续循环
return StepOutcome(...)  # ← 返回 StepOutcome = 停止循环
```

### 观察点 3: 工具的返回值是什么？

```python
# 在 _grow_context() 中查看：
for tool_result in results:
    print(f"Tool: {tool_result.tool_call_id}")
    print(f"Return value: {tool_result.return_value}")
    print(f"Error: {tool_result.error}")
```

### 观察点 4: 上下文有多满？

```python
# 在任何时刻执行：
usage = soul.status.context_usage
print(f"Context usage: {usage * 100:.1f}%")

# 如果 > 70%，可能触发压缩
if usage > 0.7:
    print("⚠️  上下文很满，可能触发自动压缩")
```

---

## 📁 文件对照表

| 文件 | 用途 | 复杂度 | 推荐对象 |
|------|------|--------|---------|
| `debug_kimi.py` | 完整 CLI 测试 | ⭐ 简单 | 新手 |
| `debug_tool_call.py` | 直接 Agent 测试 | ⭐⭐ 中等 | 中级 |
| `test_single_tool.py` | 单工具隔离测试 | ⭐⭐⭐ 高级 | 工具开发者 |
| `DEBUG_TESTING.md` | 完整文档 | - | 所有人 |
| `TOOL_CALL_QUICK_START.md` | 快速参考 | - | 所有人 |

---

## 💡 常见调试场景

### 场景 A: "工具没被调用"

**症状：** LLM 没有调用任何工具，直接返回文本

**检查步骤：**
```python
1. 检查 result.tool_calls 是否为空
2. 检查 LLM 的 capabilities
3. 检查系统提示词是否包含工具信息
4. 检查用户输入是否明确需要工具
```

**快速修复：** 用 `test_single_tool.py` 验证工具是否正常工作

---

### 场景 B: "工具调用失败"

**症状：** 工具返回错误而不是预期结果

**检查步骤：**
```python
1. 设置断点在 _grow_context() 查看 results
2. 检查 result.error 字段
3. 检查工具参数是否正确
4. 直接用 test_single_tool.py 测试该工具
```

---

### 场景 C: "Agent 无限循环"

**症状：** step_no 一直增加，不停止

**检查步骤：**
```python
1. 检查 result.tool_calls 是否一直非空
2. 检查 stop_reason 是否永远不是 "no_tool_calls"
3. 检查是否设置了 max_steps_per_turn
4. 查看 LLM 的回复是否有问题
```

**快速修复：** 设置 `max_steps_per_turn` 防止无限循环

---

## 🎓 学习路径

**初级 (30 分钟):**
1. 运行 `debug_kimi.py`，尝试各种 TEST_MODE
2. 观察 Agent 的输出和行为
3. 阅读 `TOOL_CALL_QUICK_START.md`

**中级 (1-2 小时):**
1. 运行 `debug_tool_call.py --mode direct`
2. 在关键位置设置断点
3. 在调试器中观察变量值
4. 阅读 `DEBUG_TESTING.md` 中的"多步工具调用链"

**高级 (2+ 小时):**
1. 修改工具实现进行测试
2. 使用 `test_single_tool.py` 隔离测试
3. 添加自己的工具实现
4. 编写单元测试验证

---

## ✅ 检查清单

在测试工具调用时，确保检查了：

- [ ] LLM 已配置（API KEY 有效）
- [ ] 工具列表正确加载
- [ ] 用户输入要求使用工具
- [ ] 工具参数正确传递
- [ ] 工具返回值正确处理
- [ ] Agent 循环正确停止
- [ ] 上下文没有溢出
- [ ] 没有无限循环

---

## 📞 需要帮助？

1. **快速问题？** → 查看 `TOOL_CALL_QUICK_START.md`
2. **详细文档？** → 读 `DEBUG_TESTING.md`
3. **代码有误？** → 查看 `常见快速问题` 章节
4. **需要调整？** → 修改相应的 `debug_*.py` 文件

---

## 🎉 总结

你现在有三个强大的工具来测试 Kimi CLI 中的工具调用：

1. **debug_kimi.py** - 最简单的方式
2. **debug_tool_call.py** - 最灵活的方式
3. **test_single_tool.py** - 最精确的方式

选择适合你的方式，开始测试吧！🚀

