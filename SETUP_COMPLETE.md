# 🎉 动态 Agent 调试环境设置完毕

## 概览

你已经有了一套完整的调试工具来理解和调试 `load_agent()` 中恢复动态 Agent 的代码部分。

---

## 📦 已创建的工具

### 1. **debug_create_dynamic_agent.py** ✅
   - **目的**：在指定的 session 中创建一个测试动态 Agent
   - **作用**：生成 `state.json` 文件，包含一个 `DynamicSubagentSpec`
   - **用法**：
     ```bash
     uv run debug_create_dynamic_agent.py --session-id 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e
     ```
   - **输出**：验证并显示 state.json 内容

### 2. **debug_restore_dynamic_agent.py** ✅
   - **目的**：模拟 `load_agent()` 中恢复动态 Agent 的流程
   - **作用**：显示关键代码位置和调试断点设置方法
   - **用法**：
     ```bash
     uv run debug_restore_dynamic_agent.py
     ```
   - **输出**：打印调试信息和代码位置

### 3. **show_debug_info.sh** ✅
   - **目的**：显示所有调试相关的信息
   - **作用**：一键查看 state.json、脚本列表、文件位置
   - **用法**：
     ```bash
     ./show_debug_info.sh
     ```
   - **输出**：格式化的调试信息

### 4. **DEBUG_DYNAMIC_AGENT.md** ✅
   - **目的**：完整的调试指南文档
   - **内容**：概念解释、流程图、设置方法、常见问题
   - **用法**：
     ```bash
     cat DEBUG_DYNAMIC_AGENT.md
     # 或在编辑器中打开
     code DEBUG_DYNAMIC_AGENT.md
     ```

### 5. **QUICK_START_DEBUG.txt** ✅
   - **目的**：快速参考卡
   - **内容**：关键步骤、文件位置、调试技巧、检查清单
   - **用法**：
     ```bash
     cat QUICK_START_DEBUG.txt
     ```

---

## ⚡ 快速开始（5 步）

### Step 1️⃣：创建测试 Agent
```bash
uv run debug_create_dynamic_agent.py --session-id 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e
```
输出：`state.json` 已创建，包含 `test_debugger` Agent

### Step 2️⃣：查看调试信息
```bash
./show_debug_info.sh
```
输出：显示所有相关文件和内容

### Step 3️⃣：运行调试脚本
```bash
uv run debug_restore_dynamic_agent.py
```
输出：显示恢复流程的细节

### Step 4️⃣：设置断点
打开 IDE，在 `src/kimi_cli/soul/agent.py` 第 324 行设置断点：
```python
for subagent_spec in runtime.session.state.dynamic_subagents:  # ← 断点
```

### Step 5️⃣：启动调试
使用 IDE 的调试器或命令行 pdb：
```bash
python -m pdb debug_restore_dynamic_agent.py
```

---

## 🗂️ 文件位置总览

```
kimi-cli/
├── 调试脚本（新增）
│   ├── debug_create_dynamic_agent.py      ← 创建测试 Agent
│   ├── debug_restore_dynamic_agent.py     ← 调试恢复流程
│   ├── show_debug_info.sh                 ← 显示调试信息
│   ├── DEBUG_DYNAMIC_AGENT.md             ← 完整文档
│   ├── QUICK_START_DEBUG.txt              ← 快速参考
│   └── SETUP_COMPLETE.md                  ← 本文件
│
├── 源代码
│   └── src/kimi_cli/soul/
│       └── agent.py (第 324-332 行)       ← 恢复动态 Agent 的代码
│
└── 生成文件（自动创建）
    └── ~/.kimi/sessions/add8f6150a9b63ea920f743a069bce36/
        └── 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e/
            └── state.json                 ← 动态 Agent 配置
```

---

## 🔑 关键概念

### DynamicSubagentSpec
```python
class DynamicSubagentSpec(BaseModel):
    name: str              # 例如："test_debugger"
    system_prompt: str     # Agent 的系统提示词
```

### 数据流程
```
Session 启动
    ↓
load_agent()
    ↓
load_session_state(session_dir)  # 读取 state.json
    ↓
runtime.session.state.dynamic_subagents  # 获得 DynamicSubagentSpec 列表
    ↓
第 324 行：for subagent_spec in runtime.session.state.dynamic_subagents:
    ↓
为每个 spec 创建 Agent 对象
    ↓
添加到 runtime.labor_market.dynamic_subagents
    ↓
Agent 可用于 Task 工具调用
```

### 固定 Agent vs 动态 Agent

| 特性 | 固定子 Agent | 动态子 Agent |
|------|-----------|----------|
| 定义位置 | YAML 文件 | state.json |
| 加载时机 | 启动时 (line 276) | 启动时恢复 (line 324) |
| 创建方式 | 编辑代码 | 运行时创建 |
| 创建者 | 开发者 | LLM Agent |

---

## 🎯 调试目标

通过这套工具，你可以：

✅ **理解数据结构**
   - `DynamicSubagentSpec` 的内容
   - `state.json` 的结构
   - `runtime.session.state` 的内容

✅ **跟踪代码流程**
   - 从 state.json 读取数据
   - 遍历 dynamic_subagents 列表
   - 创建 Agent 对象
   - 注册到 labor_market

✅ **调试变量值**
   - 观察 `subagent_spec` 的值
   - 观察 `Agent` 对象的创建
   - 观察 `labor_market` 的更新

✅ **测试边界情况**
   - 空的 dynamic_subagents
   - 多个 dynamic_subagents
   - 名称冲突的情况

---

## 📚 文档导航

| 文件 | 用途 | 命令 |
|------|------|------|
| QUICK_START_DEBUG.txt | 快速参考 | `cat QUICK_START_DEBUG.txt` |
| DEBUG_DYNAMIC_AGENT.md | 完整指南 | `code DEBUG_DYNAMIC_AGENT.md` |
| SETUP_COMPLETE.md | 本文件 | `cat SETUP_COMPLETE.md` |

---

## 🚀 下一步行动

1. **立即尝试**
   ```bash
   ./show_debug_info.sh
   ```

2. **在 IDE 中打开源代码**
   ```bash
   code src/kimi_cli/soul/agent.py
   ```
   跳转到第 324 行

3. **设置断点**
   - PyCharm：点击行号左侧
   - VSCode：点击行号左侧空白处

4. **启动调试会话**
   ```bash
   python -m pdb debug_restore_dynamic_agent.py
   ```

5. **逐步执行代码**
   在调试器中单步执行，观察变量值

---

## 💡 常见问题

**Q: 为什么 dynamic_subagents 为空？**
A: 这是正常的！只有通过 CreateSubagent 工具或 debug 脚本创建 Agent 后才会有值。

**Q: 如何清除测试数据？**
A: 删除 `~/.kimi/sessions/add8f6150a9b63ea920f743a069bce36/{session_id}/state.json`

**Q: 可以创建多个动态 Agent 吗？**
A: 可以！`state.json` 中的 `dynamic_subagents` 是一个列表，可以包含多个 Agent。

**Q: 如何在真实的 kimi 运行中调试？**
A: 在 IDE 中配置 Python 环境，运行：
   ```bash
   kimi --session-id 5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e
   ```
   IDE 会在设置的断点处暂停。

---

## ✨ 特色功能

- 📊 **自动验证**：脚本会自动验证 state.json 的内容
- 🔍 **详细输出**：所有脚本都提供清晰的输出和进度指示
- 📝 **完整文档**：包含概念解释、流程图、代码示例
- 🛠️ **多种调试方式**：支持 IDE 调试和命令行 pdb
- 📚 **快速参考**：QUICK_START_DEBUG.txt 提供所有关键信息

---

## 📞 需要帮助？

查看对应的文档：
- 快速问题 → `QUICK_START_DEBUG.txt`
- 详细信息 → `DEBUG_DYNAMIC_AGENT.md`
- 概览信息 → 本文件 (`SETUP_COMPLETE.md`)

---

## ✅ 验收标准

当你能做到以下所有事项时，说明调试环境已完全设置好：

- [ ] 运行 `debug_create_dynamic_agent.py` 成功
- [ ] 查看 state.json 中的 `test_debugger` Agent
- [ ] 运行 `./show_debug_info.sh` 显示所有信息
- [ ] 运行 `debug_restore_dynamic_agent.py` 查看调试细节
- [ ] 在 IDE 中打开 `src/kimi_cli/soul/agent.py`
- [ ] 在第 324 行成功设置断点
- [ ] 能够通过 IDE 调试器或 pdb 进行调试

---

**祝你调试愉快！** 🚀

```
╔══════════════════════════════════════════════════════════════╗
║  一切准备就绪。现在打开 IDE，设置断点，开始调试吧！        ║
╚══════════════════════════════════════════════════════════════╝

