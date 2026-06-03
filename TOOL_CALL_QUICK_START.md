# 工具调用快速开始指南

## 最快速的方式（3 步）

### 1️⃣ 打开调试脚本

在 PyCharm 中打开：`debug_tool_call.py`

### 2️⃣ 选择测试模式

编辑文件或直接运行特定模式：

```bash
# 完整流程（推荐首选）
python debug_tool_call.py --mode direct
```

### 3️⃣ 按 F5 或右键 Debug

在 PyCharm 中：
- **Windows/Linux**: F5
- **macOS**: Fn+F5
- 或右键文件 → Debug 'debug_tool_call'

---

## 测试场景快速对照

| 场景 | 文件 | 工具调用数 | 步数 | 用途 |
|------|------|---------|------|------|
| 基础测试 | `debug_kimi.py` | 0 | 1 | LLM 能否工作 |
| 单个工具 | `debug_kimi.py` | 1-2 | 2-3 | 文件读取/Shell 命令 |
| 工具链 | `debug_kimi.py` | 3+ | 3+ | ⭐ 多步推理 |
| 直接调用 | `debug_tool_call.py` | 可控 | 可控 | 绕过 CLI 层 |

---

## 快速调试检查清单

在调试时查看这些值：

```python
# 1. 工具是否被调用？
result.tool_calls  # 非空 = 工具被调用

# 2. 循环是否继续？
step_outcome.stop_reason
# "no_tool_calls" = 完成
# "tool_rejected" = 被拒绝

# 3. 有多少个 Step？
result.step_count

# 4. 上下文有多满？
soul.status.context_usage * 100  # 应该 < 90%

# 5. 工具调用有结果吗？
results  # 应该非空列表
```

---

## 一键测试命令

```bash
# 进入项目目录
cd /Users/thosor/Desktop/kimi-cli

# 测试模式 1: 直接工具调用测试（最常用）
python debug_tool_call.py --mode direct

# 测试模式 2: 完整 CLI 测试
python debug_tool_call.py --mode full

# 测试模式 3: 仅 Kosong 框架测试
python debug_tool_call.py --mode step
```

---

## 在 IDE 中的操作流程

### PyCharm

1. 打开 `debug_tool_call.py`
2. 找到要测试的地方，**点击行号左侧** → 红色圆点出现（断点）
3. **右键**文件 → **Debug 'debug_tool_call'**
4. 程序暂停在断点处
5. 使用调试面板：
   - **继续（F8）**：运行到下一个断点
   - **步进（F10）**：进入函数
   - **步出（F9）**：退出函数

### VS Code

1. 打开 `debug_tool_call.py`
2. **Ctrl/Cmd + Shift + D** 打开调试面板
3. 选择"Python"配置
4. **F5** 开始调试

---

## 关键位置的断点建议

```python
# 文件: debug_tool_call.py

# ⭐ 测试工具调用的开始
async def test_tool_calls_directly():  # ← 断点：看初始化

# 工具调用转向点
result = await kimi.soul._turn(Message(...))  # ← 断点：查看结果

# 文件: src/kimi_cli/soul/kimisoul.py

# ⭐ Agent 循环的关键位置
while True:
    step_no += 1  # ← 断点：每个 Step 的开始

if result.tool_calls:
    return None  # ← 断点：检查是否继续循环
return StepOutcome(...)  # ← 断点：检查是否停止
```

---

## 常见快速问题

❓ **Q: 工具没被调用？**
A: 检查 `result.tool_calls` 是否为空。如果为空，查看 LLM 的回复文本。

❓ **Q: Agent 无限循环？**
A: 检查 `step_outcome.stop_reason` 的值。应该是 `"no_tool_calls"` 才能停止。

❓ **Q: 看不到工具输出？**
A: 启用 DEBUG 日志：`logging.basicConfig(level=logging.DEBUG)`

❓ **Q: 工具调用失败？**
A: 设置断点在 `_grow_context()` 查看 `results` 中的错误信息。

❓ **Q: 怎么修改测试输入？**
A: 编辑 `test_tool_calls_directly()` 中的 `user_input` 变量。

---

## 监控面板查看

在调试器的 **Variables/变量** 面板中查看：

```
kimi
  ├─ soul
  │  ├─ _agent
  │  │  ├─ toolset.tools  # 工具列表
  │  │  └─ system_prompt  # 系统提示词
  │  ├─ _context
  │  │  ├─ history        # 消息历史
  │  │  ├─ token_count    # Token 数
  │  │  └─ n_checkpoints  # 检查点数
  │  └─ _runtime
  │     └─ llm
  │        └─ chat_provider.model_name
  result
  ├─ tool_calls      # ⭐ 这个不为空 = 工具被调用
  ├─ message         # ⭐ LLM 的回复
  └─ usage           # ⭐ Token 统计
```

---

## 下一步

- ✅ **第一次测试**：运行 `python debug_tool_call.py --mode direct`
- 📝 **记录结果**：看到工具是否被正确调用
- 🐛 **发现问题**：在断点处检查变量值
- 💡 **修复问题**：根据发现的问题调整代码
- 🚀 **提交代码**：完成后提交到 Git

---

## 相关文件

- 完整文档：`DEBUG_TESTING.md`
- 简单脚本：`debug_kimi.py`
- 高级脚本：`debug_tool_call.py`
- 代码位置：`src/kimi_cli/soul/kimisoul.py` (Agent 循环)

