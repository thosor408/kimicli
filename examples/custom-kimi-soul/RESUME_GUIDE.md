# Agent 开发简历撰写指南

基于 Kimi Code CLI 项目的深度学习成果

---

## 📝 简历项目描述模板

### 项目标题
**Kimi Code CLI - AI Agent 架构深度研究与实践**

### 项目描述
深入研究开源 AI Agent 框架 Kimi Code CLI（Python，9k+ stars），掌握生产级 Agent 系统的设计与实现。通过阅读核心源码和实践开发，理解 Agent 生命周期管理、工具系统、MCP 协议集成等关键技术。

---

## 🎯 核心技术亮点（按重要性排序）

### 1. Agent 架构设计 ⭐⭐⭐⭐⭐

**简历写法**：
- 理解 **事件驱动 Agent 循环**（Turn → Step → Tool Call）的三层递归架构
- 掌握 **Runtime 依赖注入模式**：通过 Runtime 统一管理会话、配置、OAuth、工具集等核心组件
- 学习 **上下文管理**：基于 JSONL 的消息持久化、增量式上下文恢复、自动压缩机制

**代码证明**：
```python
# src/kimi_cli/soul/kimisoul.py
async def _turn() -> TurnOutcome:
    for step in range(max_steps):
        outcome = await _step()  # 递归调用
        if outcome.stop_reason == "no_tool_calls":
            break
    return TurnOutcome(...)
```

**面试话术**：
> "我研究了 Kimi CLI 的 KimiSoul 实现，它采用事件驱动的循环架构。每个 Turn 包含多个 Step，每个 Step 包含 LLM 推理和工具调用。这种设计让 Agent 能够自主规划多步任务，同时通过 max_steps 控制防止死循环。"

---

### 2. 工具系统开发 ⭐⭐⭐⭐⭐

**简历写法**：
- 实现符合 **CallableTool2 协议**的自定义工具，支持 Pydantic 参数验证
- 掌握 **依赖注入机制**：工具通过 `__init__(runtime: Runtime)` 获取上下文
- 学习 **错误处理模式**：统一的 ToolOk/ToolError 返回类型

**代码证明**：
```python
# 你的实现 (my_tools.py)
class CountLinesTool(CallableTool2[CountLinesParams]):
    def __init__(self, runtime: Runtime):
        self._work_dir = runtime.builtin_args.KIMI_WORK_DIR

    async def __call__(self, params: CountLinesParams) -> ToolReturnValue:
        # 1. 参数验证
        # 2. 业务逻辑
        # 3. 返回 ToolOk/ToolError
```

**面试话术**：
> "我实现了一个代码统计工具，关键是理解 Kimi CLI 的工具协议。工具通过 Runtime 注入获取工作目录等上下文，使用 Pydantic 做参数校验，返回类型化的 ToolOk/ToolError 保证错误处理的一致性。"

---

### 3. MCP 协议集成 ⭐⭐⭐⭐

**简历写法**：
- 理解 **MCP (Model Context Protocol)** 的客户端实现
- 掌握 **异步工具加载**：MCP 服务器的并行连接、超时控制
- 学习 **协议转换**：MCP 工具到 Kosong 工具的适配层

**代码证明**：
```python
# src/kimi_cli/soul/toolset.py
async def load_mcp_tools(configs: list[MCPConfig]):
    tasks = [_connect_mcp_server(cfg) for cfg in configs]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    # 工具注册和错误处理
```

**面试话术**：
> "Kimi CLI 通过 fastmcp 库集成 MCP 协议。我学习了它的异步加载机制：多个 MCP 服务器并行连接，每个工具调用有 60 秒超时。这种设计让 Agent 能够扩展第三方能力，比如文件搜索、API 调用等。"

---

### 4. 子 Agent 系统 ⭐⭐⭐⭐

**简历写法**：
- 理解 **LaborMarket 模式**：固定子 Agent 和动态子 Agent 的管理
- 掌握 **Task 工具**：通过工具调用启动子 Agent，实现任务分发
- 学习 **Wire 协议转发**：子 Agent 事件通过 SubagentEvent 包装后上报

**代码证明**：
```python
# src/kimi_cli/tools/multiagent/task.py
async def _run_subagent(agent: Agent, prompt: str):
    # 创建独立上下文
    sub_context = Context(sub_context_file)
    sub_soul = KimiSoul(agent, context=sub_context)

    # 转发事件到父 Agent
    async for msg in run_soul(sub_soul, prompt):
        super_wire.send(SubagentEvent(...))
```

**面试话术**：
> "Kimi CLI 支持子 Agent 系统。主 Agent 通过 Task 工具调用子 Agent，每个子 Agent 有独立的上下文文件。子 Agent 的所有事件（思考、工具调用）通过 Wire 协议包装后上报，实现了透明的任务分发。"

---

### 5. Wire 协议设计 ⭐⭐⭐

**简历写法**：
- 理解 **事件流协议**：TurnBegin、StepBegin、StatusUpdate、ApprovalRequest 等消息类型
- 掌握 **前后端解耦**：Soul 和 UI 通过 Wire 异步通信
- 学习 **协议版本管理**：capability negotiation 机制

**代码证明**：
```python
# src/kimi_cli/wire/types.py
class TurnBegin(BaseModel):
    user_input: str | list[ContentPart]

class ApprovalRequest(BaseModel):
    action: str
    display_blocks: list[DisplayBlock]
```

**面试话术**：
> "Wire 协议是 Kimi CLI 的核心通信层。它定义了 20+ 种消息类型，支持 Shell、Web、ACP 等多种 UI。我特别注意到它的设计：事件是单向流动的，请求（如 ApprovalRequest）需要等待响应，这避免了死锁。"

---

### 6. 异步编程实践 ⭐⭐⭐

**简历写法**：
- 掌握 **asyncio 模式**：协程、任务、队列的使用
- 理解 **上下文变量**：ContextVar 实现请求级状态隔离
- 学习 **异常重试**：使用 tenacity 库处理 LLM API 的网络错误

**代码证明**：
```python
# src/kimi_cli/soul/kimisoul.py
@retry(
    retry=retry_if_exception(is_retryable_error),
    stop=stop_after_attempt(3),
    wait=wait_exponential_jitter(max=60),
)
async def _llm_call(...):
    return await llm.chat(...)
```

---

### 7. 额外加分项

**简历写法**：
- **Monorepo 管理**：理解 uv workspace、多包依赖关系
- **跨平台抽象**：PyKAOS 库的 SSH/Local 透明切换
- **LLM 抽象层**：Kosong 库统一 OpenAI/Anthropic/Kimi 接口
- **测试策略**：pytest + pytest-asyncio + AI 测试（tests_ai）

---

## 📊 简历技术栈总结

### 编程语言与框架
- Python 3.12+（异步编程、类型标注）
- Typer（CLI 框架）
- Pydantic（数据验证）
- FastAPI + WebSocket（Web UI 后端）

### AI Agent 核心技术
- LLM 集成：Kosong 抽象层、多模型支持
- 工具系统：CallableTool2 协议、依赖注入
- MCP 协议：fastmcp 客户端、stdio/HTTP 传输
- 上下文管理：JSONL 持久化、增量恢复、自动压缩

### 架构设计
- 事件驱动架构（Wire 协议）
- 依赖注入模式（Runtime）
- 子 Agent 系统（LaborMarket）
- 跨平台抽象（PyKAOS）

### 开发工具
- uv（包管理）
- ruff（linter + formatter）
- pyright（类型检查）
- PyInstaller（二进制打包）

---

## 💬 面试问答准备

### Q1: 你为什么选择研究 Kimi CLI？
**A**: "我想深入理解生产级 Agent 系统的设计。Kimi CLI 是月之暗面开源的项目，有完整的工具系统、MCP 协议支持、多 UI 集成，代码质量高且架构清晰。通过学习它，我掌握了 Agent 的核心概念：循环控制、工具调用、上下文管理等。"

### Q2: 你实现了什么功能？
**A**: "我实现了一个代码统计工具，统计目录下文件的行数。这个过程让我理解了 Kimi CLI 的工具开发范式：Pydantic 参数验证、Runtime 依赖注入、KaosPath 文件抽象、ToolOk/ToolError 返回模式。我还写了完整的单元测试。"

### Q3: Agent 如何避免死循环？
**A**: "Kimi CLI 有三层控制：
1. max_steps_per_turn：单轮最多 N 步
2. max_retries_per_step：单步失败最多重试 M 次
3. Ralph 模式：额外的反思迭代限制

超过限制会抛出 MaxStepsReached 异常，终止循环。"

### Q4: 如何处理工具调用失败？
**A**: "Kimi CLI 采用类型化的错误处理：
- ToolError：业务逻辑错误（如文件不存在）
- ToolRejectedError：用户拒绝操作
- 异常捕获：代码错误转为 ToolError

失败信息会返回给 LLM，让它重新规划。这比直接抛异常更优雅。"

### Q5: MCP 协议解决了什么问题？
**A**: "MCP 让 Agent 能够调用第三方工具，而不需要重新实现。比如数据库查询、API 调用、文件搜索等。Kimi CLI 支持 stdio 和 HTTP 两种传输方式，可以连接本地和远程 MCP 服务器。"

---

## 🎯 两天学习检查清单

### Day 1
- [x] 理解 Agent 三层架构（Soul/Runtime/Toolset）
- [x] 阅读核心源码（kimisoul.py、agent.py、toolset.py）
- [x] 看完一个工具实现（ReadFile）
- [x] 理解 Wire 协议基本概念
- [x] 看完 Task 工具（子 Agent）

### Day 2
- [x] 实现自己的工具（CountLinesTool）
- [ ] 测试工具能否正常运行
- [x] 整理简历技术点
- [ ] 准备面试话术
- [ ] （可选）看一下 Web UI 的实现

---

## 📚 深入学习资源

### 如果还有时间：
1. **上下文压缩**：`src/kimi_cli/soul/compaction.py`
2. **Approval 机制**：`src/kimi_cli/soul/approval.py`
3. **Agent Spec**：`src/kimi_cli/agentspec.py`（YAML 配置）
4. **DMail 时间旅行**：`src/kimi_cli/tools/dmail/`

### 推荐阅读顺序：
1. README.md → AGENTS.md → CHANGELOG.md
2. examples/custom-kimi-soul/main.py（最佳入门示例）
3. 核心源码（本指南推荐的文件）
4. 实际运行：`uv run kimi` 体验功能

---

## ✅ 最终简历示例

### 项目经历
**AI Agent 系统深度研究 - 基于 Kimi Code CLI**
*2026.03 - 2026.03*

- 深入研究生产级 AI Agent 框架（9k+ stars），掌握事件驱动 Agent 循环、工具系统、MCP 协议集成等核心技术
- 实现自定义工具（代码统计），理解 CallableTool2 协议、Pydantic 参数验证、依赖注入模式
- 学习 Wire 协议设计：20+ 种消息类型、前后端解耦、capability negotiation
- 掌握异步编程最佳实践：asyncio 协程、ContextVar 状态隔离、tenacity 重试机制
- 理解 Monorepo 架构：uv workspace、跨平台抽象（PyKAOS）、LLM 抽象层（Kosong）

**技术栈**: Python 3.12+, asyncio, Pydantic, Typer, FastAPI, MCP Protocol, PyKAOS, Kosong

---

**祝你面试顺利！🚀**

