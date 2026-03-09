# Agent 开发两天速成计划

基于 Kimi Code CLI 项目的深度学习与简历准备

---

## 🎯 总体目标

在两天内掌握 AI Agent 开发的核心概念，完成代码实践，并准备好简历和面试材料。

---

## 📅 Day 1：核心理解与架构掌握

**目标**: 理解 Agent 架构设计、工具系统、MCP 协议等核心技术

### ⏰ 上午 9:00 - 12:00（3小时）

#### 1. 项目整体了解（30分钟）
- [ ] 阅读 `README.md` - 了解项目定位和功能特性
- [ ] 浏览 `CHANGELOG.md`（最新 5 个版本即可）- 了解技术演进
- [ ] 阅读 `AGENTS.md` - 理解项目开发规范

**产出**: 在 `my_practice.md` 中记录项目的核心特点

#### 2. Agent 核心架构（1.5小时）⭐⭐⭐⭐⭐

**必读源码**:
- [ ] `src/kimi_cli/soul/kimisoul.py`（重点看前 200 行）
  - 关注 `KimiSoul.run()` 方法
  - 理解 `_turn()` → `_step()` 的递归调用
  - 找到循环控制的实现（max_steps）

- [ ] `src/kimi_cli/soul/agent.py`（重点看前 200 行）
  - 关注 `Runtime.create()` 方法
  - 理解 `BuiltinSystemPromptArgs` 的设计
  - 找到 `LaborMarket` 的定义

**学习重点**:
```
Turn (对话轮次)
  ↓
Step (推理步骤)
  ↓
Tool Call (工具调用)
```

**产出**: 画出 Agent 生命周期流程图（可以手绘拍照）

#### 3. 工具系统深入（1小时）⭐⭐⭐⭐⭐

**必读源码**:
- [ ] `src/kimi_cli/soul/toolset.py`（重点看前 150 行）
  - 关注 `KimiToolset.call_tool()` 方法
  - 理解依赖注入机制
  - 找到 MCP 工具的加载逻辑

- [ ] `src/kimi_cli/tools/file/read.py`（完整阅读）
  - 这是标准工具实现的最佳示例
  - 关注参数验证、错误处理、返回值格式

**产出**: 理解工具开发的标准模板，记录在 `my_practice.md`

---

### 🍽️ 午休 12:00 - 13:30

---

### ⏰ 下午 13:30 - 18:00（4.5小时）

#### 4. 运行项目体验功能（30分钟）

```bash
# 环境准备
cd /Users/thosor/Desktop/kimi-cli
make prepare  # 安装依赖

# 运行 Kimi CLI
uv run kimi

# 尝试以下命令
/help          # 查看帮助
/model         # 查看模型信息
/version       # 查看版本
Ctrl-X         # 切换 Shell 模式
```

- [ ] 体验基本交互
- [ ] 观察工具调用的过程
- [ ] 理解 Approval 机制

#### 5. 子 Agent 系统（1小时）⭐⭐⭐⭐

**必读源码**:
- [ ] `src/kimi_cli/tools/multiagent/task.py`（重点看前 150 行）
  - 关注 `_run_subagent()` 方法
  - 理解子 Agent 的上下文隔离
  - 找到 Wire 事件转发的实现

**学习重点**:
- LaborMarket 如何管理子 Agent
- Task 工具如何启动子 Agent
- 子 Agent 事件如何上报到父 Agent

**产出**: 记录子 Agent 的工作流程

#### 6. Wire 协议理解（1小时）⭐⭐⭐

**必读源码**:
- [ ] `src/kimi_cli/wire/types.py`（重点看前 200 行）
  - 浏览所有消息类型（TurnBegin、StepBegin、StatusUpdate 等）
  - 理解 Event 和 Request 的区别
  - 关注 `ApprovalRequest` 和 `ToolCallRequest`

**学习重点**:
- Wire 协议如何实现前后端解耦
- 消息类型的设计原则
- 请求-响应模式的实现

**产出**: 整理 Wire 协议的核心消息类型表格

#### 7. MCP 协议集成（1小时）⭐⭐⭐⭐

**必读源码**:
- [ ] 回到 `src/kimi_cli/soul/toolset.py`（看 MCP 相关部分）
  - 关注 `load_mcp_tools()` 方法
  - 理解异步加载机制
  - 找到超时控制的实现

**学习重点**:
- MCP 协议解决了什么问题
- 如何连接 MCP 服务器（stdio vs HTTP）
- MCP 工具如何转换为 Kosong 工具

**产出**: 记录 MCP 集成的关键技术点

#### 8. Day 1 总结（1小时）

- [ ] 整理今天的学习笔记
- [ ] 在 `my_practice.md` 中写下 5 个核心概念
- [ ] 准备 3 个面试问题的初步答案

**重点整理**:
1. Agent 的三层架构是什么？
2. 工具是如何被调用的？
3. 子 Agent 如何工作？
4. Wire 协议的核心设计是什么？
5. MCP 协议解决了什么问题？

---

## 📅 Day 2：实战开发与简历准备

**目标**: 实现自己的工具，完成简历撰写和面试准备

### ⏰ 上午 9:00 - 13:00（4小时）

#### 1. 工具开发实战（2.5小时）⭐⭐⭐⭐⭐

**任务**: 实现一个代码统计工具

**步骤**:

**Step 1**: 完善 `my_tools.py`（已有模板）
```python
# 检查清单：
# [ ] Pydantic 参数定义完整
# [ ] Runtime 依赖注入正确
# [ ] 路径验证逻辑完善
# [ ] 错误处理覆盖所有场景
# [ ] 返回值格式符合规范
```

**Step 2**: 创建测试文件
```python
# 在 examples/custom-kimi-soul/ 目录创建 test_my_tools.py
import asyncio
from pathlib import Path
from my_tools import CountLinesTool, CountLinesParams
from kimi_cli.soul.agent import Runtime
from kimi_cli.config import get_default_config
from kimi_cli.auth.oauth import OAuthManager
from kimi_cli.session import Session
from kaos.path import KaosPath

async def test_count_lines():
    # 创建测试环境
    config = get_default_config()
    session = await Session.create(KaosPath.cwd())
    runtime = await Runtime.create(
        config=config,
        oauth=OAuthManager(config),
        llm=None,
        session=session,
        yolo=True,
    )

    # 测试工具
    tool = CountLinesTool(runtime)
    params = CountLinesParams(
        directory=".",
        extension=".py"
    )
    result = await tool(params)
    print(result)

if __name__ == "__main__":
    asyncio.run(test_count_lines())
```

**Step 3**: 运行测试
```bash
cd examples/custom-kimi-soul
uv run python test_my_tools.py
```

- [ ] 确保工具能正常运行
- [ ] 测试各种边界情况（不存在的目录、空目录等）
- [ ] 记录遇到的问题和解决方案

#### 2. 集成到自定义 Soul（1小时）

**修改 `main.py`**:
```python
# 在 main() 函数中添加你的工具
from my_tools import CountLinesTool

async def main():
    toolset = SimpleToolset()
    toolset += MyBashTool()
    toolset += CountLinesTool()  # 添加这一行

    # ... 其余代码保持不变
```

**完整测试**:
```bash
uv run python main.py
# 在 Hakimi 中输入：
# "统计当前目录的 Python 代码行数"
```

- [ ] 验证工具能被 Agent 正确调用
- [ ] 观察 Agent 如何使用你的工具
- [ ] 截图保存交互过程（面试可能用到）

#### 3. 代码优化与文档（30分钟）

- [ ] 添加详细的 docstring
- [ ] 优化错误信息的可读性
- [ ] 添加类型标注
- [ ] 写一个简单的 `MY_TOOLS_README.md` 说明你的工具

**产出**: 完整可运行的工具代码 + 测试代码

---

### 🍽️ 午休 13:00 - 14:00

---

### ⏰ 下午 14:00 - 18:00（4小时）

#### 4. 简历撰写（2小时）⭐⭐⭐⭐⭐

**参考**: `RESUME_GUIDE.md` 中的模板

**任务清单**:

- [ ] **项目描述**（30分钟）
  - 项目名称：AI Agent 系统深度研究
  - 时间：2026.03
  - 技术栈：Python 3.12+, asyncio, Pydantic, Typer, MCP
  - 简短描述项目背景（基于 Kimi CLI 开源框架）

- [ ] **核心技术点**（60分钟）
  写 5 条技术亮点，每条包含：
  1. **架构设计**: 事件驱动 Agent 循环（Turn/Step/Tool Call）
  2. **工具开发**: 实现 CallableTool2 协议，掌握依赖注入
  3. **MCP 集成**: 理解异步工具加载、协议转换
  4. **子 Agent**: LaborMarket 管理、Wire 事件转发
  5. **异步编程**: asyncio、ContextVar、tenacity

- [ ] **项目成果**（30分钟）
  - 实现了什么功能（代码统计工具）
  - 解决了什么问题
  - 学到了什么技术

**模板**:
```markdown
### AI Agent 系统深度研究 | 2026.03

**项目背景**:
基于 Kimi Code CLI 开源框架（Python, 9k+ GitHub stars，月之暗面开源）
进行深度学习，掌握生产级 Agent 系统的设计与实现。

**核心技术**:
- 深入研究事件驱动 Agent 架构，理解 Turn → Step → Tool Call 的三层递归设计
- 实现自定义工具（代码统计），掌握 CallableTool2 协议、Pydantic 验证、依赖注入模式
- 学习 MCP 协议集成：异步工具加载、stdio/HTTP 传输、超时控制机制
- 理解子 Agent 系统：LaborMarket 管理、Task 工具调用、Wire 事件转发
- 掌握异步编程实践：asyncio 协程、ContextVar 状态隔离、tenacity 重试

**技术栈**:
Python 3.12+, asyncio, Pydantic, Typer, FastAPI, MCP Protocol,
PyKAOS, Kosong, uv, ruff, pyright

**项目成果**:
- ✅ 实现可运行的代码统计工具，包含完整的错误处理和测试
- ✅ 掌握 Agent 核心概念：循环控制、工具调用、上下文管理
- ✅ 理解跨平台抽象（PyKAOS）和 LLM 抽象层（Kosong）的设计原理
```

#### 5. 面试准备（1.5小时）⭐⭐⭐⭐⭐

**准备 10 个核心问题的答案**:

##### Q1: 介绍一下你研究的 Agent 项目
**答案框架**:
- 项目背景：Kimi CLI 是什么
- 为什么选择它：生产级、架构清晰、技术先进
- 学到了什么：3 个核心技术点

**参考答案**:
```
我研究了 Kimi Code CLI，这是月之暗面开源的 AI Agent 框架，在 GitHub
有 9k+ stars。我选择它是因为它是生产级的系统，有完整的工具系统、
MCP 协议支持、多 UI 集成，代码质量高且架构清晰。

通过两天的深度学习，我掌握了三个核心技术：

1. 事件驱动 Agent 循环：Turn → Step → Tool Call 的递归架构，
   通过 max_steps 控制避免死循环

2. 工具系统设计：使用 CallableTool2 协议，通过 Runtime 依赖注入
   获取上下文，返回类型化的 ToolOk/ToolError

3. MCP 协议集成：让 Agent 能够调用第三方工具，支持 stdio 和 HTTP
   两种传输方式，并发加载提升启动速度

我还实现了一个代码统计工具，验证了对工具开发流程的理解。
```

##### Q2: Agent 如何避免死循环？
**参考答案**:
```
Kimi CLI 有三层循环控制机制：

1. max_steps_per_turn（默认 100）：限制单个 Turn 的最大步数
2. max_retries_per_step（默认 3）：限制单步失败后的重试次数
3. max_ralph_iterations：限制 Ralph 模式下的反思迭代次数

当超过限制时，会抛出 MaxStepsReached 异常，终止循环。这种设计
既保证了 Agent 的自主性，又避免了无限循环消耗资源。

另外，每次工具调用都会记录到 Context 中，如果 Context 使用率
超过 85%，会触发自动压缩，进一步保护系统。
```

##### Q3: 你实现的工具有什么亮点？
**参考答案**:
```
我实现了一个代码统计工具，统计目录下特定扩展名文件的行数。
亮点有三个：

1. 完整的错误处理：
   - 参数验证（Pydantic）
   - 路径检查（不存在、非目录）
   - 文件读取异常处理

2. 良好的用户体验：
   - 返回总行数、文件数、Top 10 文件列表
   - 使用表情符号和格式化输出
   - 大文件列表自动截断

3. 符合 Kimi CLI 规范：
   - 使用 CallableTool2 协议
   - 通过 Runtime 注入依赖
   - 返回类型化的 ToolOk/ToolError
   - 使用 KaosPath 实现跨平台兼容

这个工具展示了我对 Agent 工具开发流程的完整理解。
```

##### Q4: MCP 协议解决了什么问题？
**参考答案**:
```
MCP（Model Context Protocol）解决了 Agent 工具扩展性的问题。

传统方式下，如果要给 Agent 添加新能力（比如数据库查询、API 调用），
需要在 Agent 代码中实现新工具。这导致：
- 工具耦合在 Agent 代码中
- 无法复用第三方工具
- 每次添加新工具都要改代码

MCP 提供了标准化的工具协议，让 Agent 可以：
- 动态加载外部工具（stdio 或 HTTP）
- 使用第三方 MCP 服务（如 Context7、Linear）
- 工具独立开发和部署

Kimi CLI 的实现很优雅：通过 fastmcp 库连接 MCP 服务器，将 MCP
工具转换为 Kosong 工具，对 Agent 来说是透明的。还支持并发加载
多个 MCP 服务器，提升启动速度。
```

##### Q5: Wire 协议的核心设计是什么？
**参考答案**:
```
Wire 协议是 Kimi CLI 的事件流通信层，核心设计有三点：

1. 消息类型分层：
   - Event（单向）：TurnBegin、StepBegin、StatusUpdate 等
   - Request（双向）：ApprovalRequest、ToolCallRequest 需要等待响应

2. 前后端解耦：
   - Soul（后端）专注 Agent 逻辑
   - UI（前端）可以是 Shell、Web、ACP
   - 通过 Wire 异步通信，互不依赖

3. 子 Agent 事件转发：
   - 子 Agent 的所有事件包装在 SubagentEvent 中
   - 通过 task_tool_call_id 关联父子关系
   - UI 可以展示完整的 Agent 执行树

这种设计让 Kimi CLI 能同时支持多种 UI，并且扩展新 UI 非常容易，
只需要实现 Wire 消息的处理逻辑即可。
```

##### Q6-Q10: 准备以下问题的简短答案
- Q6: 如何处理工具调用失败？
- Q7: Runtime 依赖注入的好处是什么？
- Q8: Context 如何管理和压缩？
- Q9: 子 Agent 和主 Agent 如何通信？
- Q10: 你觉得这个项目最值得学习的是什么？

**每个问题准备 1-2 分钟的答案**

#### 6. 整理学习成果（30分钟）

**创建一个展示文档**:
- [ ] 截图你的工具运行结果
- [ ] 整理核心代码片段
- [ ] 绘制架构图（可以用 draw.io 或手绘）
- [ ] 准备一个 5 分钟的 Demo 演示

**产出**: `MY_LEARNING_SUMMARY.md`（包含截图、代码、图表）

---

## ✅ 两天总检查清单

### 学习成果
- [ ] 理解 Agent 三层架构（Soul/Runtime/Toolset）
- [ ] 阅读完成 5 个核心源码文件
- [ ] 实现并测试自己的工具
- [ ] 理解 Wire 协议和 MCP 协议

### 简历材料
- [ ] 完成项目描述撰写
- [ ] 整理 5 个核心技术点
- [ ] 准备 10 个面试问题答案
- [ ] 截图和 Demo 准备完毕

### 代码产出
- [ ] `my_tools.py` - 你的工具实现
- [ ] `test_my_tools.py` - 测试代码
- [ ] 修改后的 `main.py` - 集成你的工具
- [ ] `my_practice.md` - 学习笔记
- [ ] `MY_LEARNING_SUMMARY.md` - 成果展示

---

## 📚 额外加分项（如果时间充裕）

### Day 1 晚上（可选）
- [ ] 看一下 Web UI 的实现（`src/kimi_cli/web/`）
- [ ] 了解 Agent Spec 的 YAML 配置（`src/kimi_cli/agentspec.py`）
- [ ] 阅读上下文压缩的实现（`src/kimi_cli/soul/compaction.py`）

### Day 2 晚上（可选）
- [ ] 了解 Approval 机制（`src/kimi_cli/soul/approval.py`）
- [ ] 研究 DMail 时间旅行功能（`src/kimi_cli/tools/dmail/`）
- [ ] 看一下 Kosong 和 PyKAOS 的实现

---

## 🎯 重点提醒

### 必须完成（核心）
1. ✅ 理解 Agent 架构（kimisoul.py, agent.py, toolset.py）
2. ✅ 实现一个可运行的工具
3. ✅ 写好简历的项目描述
4. ✅ 准备好 5 个核心面试问题的答案

### 可以跳过（不影响面试）
- Agent Spec 的高级用法
- Web UI 的前端实现
- 上下文压缩的算法细节
- OAuth 认证的实现

### 时间分配建议
- **代码阅读**: 40%（理解比写代码更重要）
- **动手实践**: 30%（必须有代码产出）
- **简历准备**: 30%（面试是最终目标）

---

## 💡 学习技巧

### 看代码时
1. **先看函数签名和注释**，理解功能
2. **再看核心逻辑**，理解实现
3. **最后看边界处理**，理解细节
4. **不要纠结每一行**，抓住主线即可

### 写简历时
1. **用数字说话**：9k+ stars、20+ 种消息类型、3 层循环控制
2. **突出技术难点**：异步编程、依赖注入、协议转换
3. **强调实践成果**：实现了什么、解决了什么问题

### 准备面试时
1. **STAR 法则**：情境、任务、行动、结果
2. **准备具体例子**：不要只说概念，要说代码
3. **多练几遍**：对着镜子说一遍答案

---

## 🚀 最后的话

**时间紧张，聚焦核心！**

- 两天时间足够掌握 Agent 开发的核心概念
- 不需要理解每一行代码，抓住主要架构即可
- 一定要有代码产出，面试官会问细节
- 简历要突出技术亮点，而不是流水账

**加油！相信你能在两天内成为 Agent 开发的熟手！💪**

---

## 📞 遇到问题怎么办

### 代码运行报错
1. 检查 Python 版本（需要 3.12+）
2. 确保运行了 `make prepare`
3. 查看错误日志：`~/.kimi/logs/kimi.log`

### 概念理解困难
1. 先跳过，看后面的代码可能会豁然开朗
2. 画图帮助理解（流程图、架构图）
3. 运行代码，用 `print` 调试

### 时间不够用
1. 优先完成"必须完成"的任务
2. 简化工具实现，功能单一但正确
3. 简历可以先写简版，后续补充细节

---

**开始你的两天 Agent 开发之旅吧！🎓**

