# 我的 Agent 开发实践笔记

> 基于 Kimi Code CLI 项目的深度学习（2026.03）

---

## 📋 Day 1 - 第 1 步：项目整体了解 ✅

### 1. 项目核心定位

**Kimi Code CLI** - 由月之暗面（Moonshot AI）开源的生产级 AI Agent 框架

- **GitHub**: 9k+ stars，活跃维护中
- **当前版本**: v1.17.0 (2026-03-03)
- **核心定位**: Python CLI Agent，用于软件工程工作流
- **三大特点**:
  1. 交互式 Shell UI（默认模式）
  2. ACP 服务器模式（IDE 集成）
  3. MCP 工具加载（扩展能力）

### 2. 技术栈总览

```
语言与运行时:
- Python 3.12+ (配置支持 3.14)
- asyncio 异步运行时

核心框架:
- CLI: Typer
- LLM: Kosong (自研抽象层)
- MCP: fastmcp
- OS 抽象: PyKAOS (自研)
- 日志: loguru
- 包管理: uv + uv_build
- 打包: PyInstaller

开发工具:
- 测试: pytest + pytest-asyncio
- Lint/Format: ruff
- 类型检查: pyright + ty
```

### 3. 架构核心要点（必背！）

#### 3.1 入口流程
```
CLI Entry (cli.py)
    ↓
KimiCLI.create() (app.py)
    ↓
Runtime (agent.py) - 依赖注入容器
    ↓
KimiSoul (kimisoul.py) - Agent 主循环
```

#### 3.2 核心模块
- **Runtime**: 管理 config、session、builtin args、LaborMarket、OAuth
- **Agent**: 系统提示 + Toolset
- **KimiSoul**: Agent 主循环（Turn → Step → Tool Call）
- **Context**: 对话历史 + 检查点（JSONL 格式）
- **Toolset**: 工具加载、依赖注入、MCP 桥接
- **Wire**: 事件流协议（Soul ↔ UI 解耦）

#### 3.3 工具系统
```
内置工具 (src/kimi_cli/tools/):
├── file/        # ReadFile, WriteFile, Glob, Grep, StrReplace
├── shell/       # Bash/PowerShell
├── web/         # FetchURL, SearchWeb
├── todo/        # SetTodoList
├── multiagent/  # Task (子 Agent)
├── dmail/       # SendDMail (时间旅行)
└── think/       # Think (推理工具)

MCP 工具:
- 通过 fastmcp 加载外部工具
- 支持 stdio 和 HTTP 两种传输
- 异步并发连接，提升启动速度
```

#### 3.4 子 Agent 系统
- **LaborMarket**: 管理固定和动态子 Agent
- **Task 工具**: 启动子 Agent，隔离上下文
- **Wire 事件转发**: 子 Agent 事件包装为 `SubagentEvent`

### 4. 最新技术演进（近 5 版本）

#### v1.17.0 (2026-03-03) - 最新版
- ✨ `/export` 和 `/import` 命令（会话迁移）
- ✨ Shell 显示 token 使用量（4.2k/10.0k）
- ✨ Web UI Todo 面板
- 🔧 自定义压缩指令：`/compact keep database`
- 🔧 压缩触发比例配置：`compaction_trigger_ratio=0.85`

#### v1.16.0 (2026-02-27)
- ✨ `--add-dir` 扩展工作空间
- ✨ `Ctrl-O` 打开外部编辑器
- ✨ `/new` 创建新会话（无需重启）
- 🔧 Wire 协议 capability negotiation

#### v1.15.0 (2026-02-27)
- ✨ 数字键快捷选择（1-5）
- ✨ 多问题面板 Tab 导航
- 🔧 进程标题设置为 "Kimi Code"

#### v1.14.0 (2026-02-26)
- ✨ `AskUserQuestion` 工具（结构化问答）
- ✨ 会话状态持久化（YOLO、子 Agent）
- ✨ Wire 协议 `steer` 请求
- 🔧 原子化 JSON 写入（防崩溃损坏）

#### v1.13.0 (2026-02-24)
- 🔧 自动连接恢复（网络错误重试）

**技术趋势观察**:
1. **UX 优化**: 持续改进交互体验（快捷键、可视化）
2. **协议增强**: Wire 协议不断扩展（v1.2 → v1.4）
3. **状态管理**: 会话持久化、原子写入
4. **多 UI 支持**: Shell + Web + ACP 齐头并进

### 5. 目录结构速查

```
kimi-cli/
├── src/kimi_cli/
│   ├── soul/              ⭐ Agent 核心引擎
│   │   ├── kimisoul.py    # 主循环
│   │   ├── agent.py       # Runtime/Agent
│   │   ├── toolset.py     # 工具系统
│   │   ├── context.py     # 对话历史
│   │   ├── compaction.py  # 上下文压缩
│   │   └── approval.py    # 用户确认
│   ├── tools/             ⭐ 内置工具
│   │   ├── file/          # 文件操作
│   │   ├── shell/         # Shell 命令
│   │   ├── multiagent/    # 子 Agent
│   │   └── ...
│   ├── wire/              ⭐ 事件流协议
│   │   ├── types.py       # 消息类型
│   │   └── protocol.py    # 协议版本
│   ├── ui/                # 多种 UI
│   │   ├── shell/         # Shell UI
│   │   ├── print/         # Print UI
│   │   └── acp/           # ACP 服务器
│   ├── web/               # Web UI 后端
│   └── acp/               # ACP 实现
├── web/                   # Web UI 前端 (React)
├── packages/
│   ├── kosong/            ⭐ LLM 抽象层
│   └── kaos/              ⭐ OS 抽象层
└── docs/                  # 中英文档
```

### 6. 开发规范速记

#### 代码风格
- Python ≥3.12，行宽 100
- Ruff lint + format
- Pyright + ty 类型检查

#### Git 提交
```
<type>(<scope>): <subject>

类型: feat, fix, test, refactor, chore, style, docs, perf, build, ci, revert
```

#### 版本管理
- **Minor-bump-only**: 0.68.0 → 0.69.0（永远 .0 结尾）
- Patch 永远是 0

#### 常用命令
```bash
make prepare   # 依赖同步 + Git hooks
make format    # 代码格式化
make check     # Lint + 类型检查
make test      # 运行测试
make build     # 构建包
make build-bin # 构建二进制
```

---

## 🎯 核心要点总结（面试必背）

### 架构三层模型
```
KimiSoul (生命周期管理)
    ↓
Runtime (依赖注入容器)
    ↓
Toolset (工具注册表)
```

### 事件驱动循环
```
Turn (一次对话轮次)
  → Step (一次思考+工具调用)
     → Tool Call (具体工具执行)
```

### 技术亮点（简历可写）
1. **事件驱动架构**: Turn/Step/Tool Call 三层递归，max_steps 控制
2. **依赖注入**: Runtime 统一管理所有依赖
3. **工具协议**: CallableTool2 + Pydantic + ToolOk/ToolError
4. **MCP 集成**: 异步加载外部工具，stdio/HTTP 双传输
5. **Wire 协议**: 前后端解耦，支持 Shell/Web/ACP 多 UI
6. **子 Agent**: LaborMarket 管理，Wire 事件转发

---

## 📝 接下来要做的

### Day 1 剩余任务
- [ ] 2. Agent 核心架构（1.5h）- 阅读 kimisoul.py, agent.py
- [ ] 3. 工具系统深入（1h）- 阅读 toolset.py, read.py
- [ ] 4. 运行项目体验（0.5h）
- [ ] 5. 子 Agent 系统（1h）- 阅读 task.py
- [ ] 6. Wire 协议（1h）- 阅读 types.py
- [ ] 7. MCP 协议（1h）
- [ ] 8. Day 1 总结

---

## 🚀 最简单直接的调试方法（推荐！）

### 方法：直接在 CLI 入口加断点

如果你觉得前面的 `debug_with_breakpoints.py` 太麻烦，最直接的方法是：**直接在 `uv run kimi` 的入口代码中添加断点！**

#### 1️⃣ 找到入口文件

**文件位置**: `src/kimi_cli/cli/__init__.py`

**关键入口函数**: `kimi()` (第 54 行)

这是 `uv run kimi` 命令的实际入口！

#### 2️⃣ 在关键位置添加断点

打开 `src/kimi_cli/cli/__init__.py`，在以下位置添加断点：

**位置 1: 创建 KimiCLI 实例后** (第 524-536 行附近)

```python
instance = await KimiCLI.create(
    session,
    config=config,
    model_name=model_name,
    thinking=thinking,
    yolo=yolo or (ui == "print"),
    agent_file=agent_file,
    mcp_configs=mcp_configs,
    skills_dir=skills_dir,
    max_steps_per_turn=max_steps_per_turn,
    max_retries_per_step=max_retries_per_step,
    max_ralph_iterations=max_ralph_iterations,
)

# 🔴 在这里添加断点！
import ipdb; ipdb.set_trace()  # 或者 import pdb; pdb.set_trace()
```

**位置 2: 运行 Shell UI 前** (第 541-543 行附近)

```python
match ui:
    case "shell":
        # 🔴 在这里添加断点！
        import ipdb; ipdb.set_trace()
        succeeded = await instance.run_shell(prompt)
```

**位置 3: 进入 KimiSoul 主循环前**

打开 `src/kimi_cli/app.py`，找到 `run_shell()` 方法 (第 251 行)，在调用 Shell 前添加：

```python
async def run_shell(self, command: str | None = None) -> bool:
    """Run the Kimi Code CLI instance with shell UI."""
    from kimi_cli.ui.shell import Shell, WelcomeInfoItem

    # 🔴 在这里添加断点查看 self.soul 的状态！
    import ipdb; ipdb.set_trace()

    welcome_info = [
        WelcomeInfoItem(
            name="Directory", value=str(shorten_home(self._runtime.session.work_dir))
        ),
        ...
    ]
```

**位置 4: KimiSoul.run() 入口**

打开 `src/kimi_cli/soul/kimisoul.py`，在 `run()` 方法开头 (第 215 行附近) 添加：

```python
async def run(self, message: str, /) -> None:
    """Main entry point for a single turn."""

    # 🔴 在这里添加断点查看用户输入！
    import ipdb; ipdb.set_trace()

    if self._context.is_empty():
        ...
```

#### 3️⃣ 运行调试

```bash
cd /Users/thosor/Desktop/kimi-cli

# 直接运行，会在断点处停下
uv run kimi
```

**调试流程**:

1. 启动后会在第一个断点停下
2. 输入 `c` (continue) 继续到下一个断点
3. 输入 `n` (next) 单步执行
4. 输入 `s` (step) 进入函数内部
5. 输入 `l` (list) 查看当前代码
6. 输入 `p variable_name` 打印变量
7. 输入 `pp variable_name` 美化打印变量

#### 4️⃣ 关键变量检查

**在 `KimiCLI.create()` 后**:
```python
(ipdb) pp instance.soul
<KimiSoul object at 0x...>

(ipdb) pp instance.soul._runtime.config.model
'moonshot-v1-auto'

(ipdb) pp instance.soul._runtime.session.id
'a1b2c3d4-...'

(ipdb) pp instance.soul._toolset.tools.keys()
dict_keys(['ReadFile', 'WriteFile', 'Shell', 'Think', ...])
```

**在 `run_shell()` 中**:
```python
(ipdb) pp self._runtime.session.work_dir
KaosPath('/Users/thosor/Desktop/kimi-cli')

(ipdb) pp self._runtime.builtins.KIMI_AGENTS_MD
'# Skills available to use...'
```

**在 `soul.run()` 中**:
```python
(ipdb) pp message
'请用一句话介绍你自己'

(ipdb) pp self._context.messages
[<Message role='system' ...>, <Message role='user' ...>]

(ipdb) pp self._max_steps_per_turn
10
```

#### 5️⃣ 跟踪完整流程

如果你想跟踪一次完整的对话，按以下顺序在关键位置添加断点：

1. `cli/__init__.py:524` - 查看 `KimiCLI` 实例创建
2. `app.py:251` - 进入 `run_shell()`
3. `kimisoul.py:215` - 进入 `run()` (用户输入)
4. `kimisoul.py:270` - 进入 `_turn()`
5. `kimisoul.py:355` - 进入 `_agent_loop()`
6. `kimisoul.py:498` - 进入 `_step()` (LLM 调用)
7. `toolset.py:150` - 查看工具调用

**快速添加多个断点**:

在 `kimisoul.py` 开头添加：

```python
import sys
if sys.gettrace() is None:  # 只在非调试器运行时导入
    try:
        import ipdb as debugger
    except ImportError:
        import pdb as debugger

    def debug_breakpoint():
        debugger.set_trace()
else:
    def debug_breakpoint():
        pass

# 然后在关键位置调用
debug_breakpoint()  # 替代 ipdb.set_trace()
```

#### 6️⃣ 为什么这个方法更好？

✅ **真实环境**: 在真实的 CLI 环境中调试，完整的依赖和配置
✅ **简单直接**: 不需要额外的脚本，直接修改源码
✅ **灵活控制**: 可以随时添加/移除断点
✅ **上下文完整**: 能看到完整的调用栈和变量状态

#### 7️⃣ 调试完成后清理

调试完成后，记得删除所有添加的 `ipdb.set_trace()` 行！

```bash
# 查找所有断点
grep -rn "ipdb.set_trace\|pdb.set_trace" src/

# 或者用 git 查看修改
git diff
```

---

### Day 2 任务预览
- [ ] 实现代码统计工具
- [ ] 集成到自定义 Soul
- [ ] 简历撰写
- [ ] 面试准备

---

## 💡 我的理解笔记

### 为什么选择这个项目？
1. ✅ 生产级代码质量（9k+ stars）
2. ✅ 架构清晰（模块化设计）
3. ✅ 技术先进（MCP、Wire、Monorepo）
4. ✅ 活跃维护（每周多次提交）
5. ✅ 完整文档（中英双语）

### 最有价值的学习点
1. **Agent 循环控制**: 如何避免死循环
2. **工具系统设计**: 依赖注入 + 协议化
3. **协议设计**: Wire 和 MCP 的解耦思想
4. **异步编程**: asyncio 的实战应用
5. **Monorepo 管理**: workspace 依赖关系

---

**状态**: ✅ Day 1 第 1 步完成（30 分钟）
**下一步**: 阅读 `src/kimi_cli/soul/kimisoul.py` 前 200 行

---

## 📋 Day 1 - 第 2 步：Agent 核心架构深入 ✅

### KimiSoul 核心循环详解

> 文件：`src/kimi_cli/soul/kimisoul.py`（853 行）

---

### 🎯 整体流程图

```
用户输入 "帮我写个 Python 脚本"
         ↓
    run() 方法        ←─── 【入口点】处理每次对话
         ↓
    _turn() 方法      ←─── 【准备阶段】添加消息到上下文
         ↓
    _agent_loop()     ←─── 【核心循环】重复推理直到完成
         ↓
    循环 {
      step_no++
      ↓
      检查 max_steps  ←─── 【循环控制】防止死循环
      ↓
      _step() 方法    ←─── 【单步推理】调用 LLM + 工具
      ↓
      LLM 推理
      ↓
      有工具调用？
        是 → 执行工具 → 继续循环
        否 → 返回结果 → 结束
    }
```

---

### 1️⃣ `run()` 方法 - 对话入口

**代码位置**: 第 237 行

**职责**: 每次用户输入的入口，负责整体流程控制

```python
async def run(self, user_input: str | list[ContentPart]):
    # 1. 刷新 OAuth token（避免过期）
    await self._runtime.oauth.ensure_fresh(self._runtime)

    # 2. 发送 Wire 事件：Turn 开始
    wire_send(TurnBegin(user_input=user_input))

    # 3. 包装用户消息
    user_message = Message(role="user", content=user_input)
    text_input = user_message.extract_text(" ").strip()

    # 4. 判断是否是斜杠命令（如 /help, /clear）
    if command_call := parse_slash_command_call(text_input):
        command = self._find_slash_command(command_call.name)
        if command:
            # 执行命令（同步或异步）
            ret = command.func(self, command_call.args)
            if isinstance(ret, Awaitable):
                await ret
    elif self._loop_control.max_ralph_iterations != 0:
        # Ralph 模式（反思循环）
        runner = FlowRunner.ralph_loop(...)
        await runner.run(self, "")
    else:
        # 5. 正常流程：进入 Turn
        await self._turn(user_message)

    # 6. 发送 Wire 事件：Turn 结束
    wire_send(TurnEnd())
```

**关键点**:
- ✅ `wire_send()`: 发送事件给 UI 层（前后端解耦）
- ✅ 斜杠命令优先处理（不进入 Agent 循环）
- ✅ `TurnBegin` 和 `TurnEnd` 包裹整个对话

---

### 2️⃣ `_turn()` 方法 - 对话轮次准备

**代码位置**: 第 265 行

**职责**: 检查前置条件，添加消息到上下文

```python
async def _turn(self, user_message: Message) -> TurnOutcome:
    # 1. 检查 LLM 是否设置
    if self._runtime.llm is None:
        raise LLMNotSet()

    # 2. 检查 LLM 能力（如是否支持图片、视频）
    if missing_caps := check_message(user_message, self._runtime.llm.capabilities):
        raise LLMNotSupported(self._runtime.llm, list(missing_caps))

    # 3. 创建检查点（用于 DMail 时间旅行）
    await self._checkpoint()

    # 4. 把用户消息添加到上下文
    await self._context.append_message(user_message)
    logger.debug("Appended user message to context")

    # 5. 进入 Agent 主循环
    return await self._agent_loop()
```

**关键点**:
- ✅ 前置检查：LLM 设置、能力匹配
- ✅ 检查点机制：支持回溯到历史状态
- ✅ 上下文管理：JSONL 格式持久化

---

### 3️⃣ `_agent_loop()` 方法 - 核心循环（重点！）

**代码位置**: 第 357 行

**职责**: 重复调用 `_step()` 直到任务完成或达到上限

```python
async def _agent_loop(self) -> TurnOutcome:
    """The main agent loop for one run."""
    assert self._runtime.llm is not None

    # 清空上一轮的 steer 消息
    while not self._steer_queue.empty():
        self._steer_queue.get_nowait()

    # 等待 MCP 工具加载完成
    if isinstance(self._agent.toolset, KimiToolset):
        if self._agent.toolset.has_pending_mcp_tools():
            wire_send(MCPLoadingBegin())
            await self._agent.toolset.wait_for_mcp_tools()
            wire_send(MCPLoadingEnd())

    # 启动 Approval 转发任务（在后台运行）
    async def _pipe_approval_to_wire():
        while True:
            request = await self._approval.fetch_request()
            wire_request = ApprovalRequest(...)
            wire_send(wire_request)
            # ... 等待用户响应 ...

    # 主循环开始
    step_no = 0
    while True:
        step_no += 1

        # ⚠️ 【循环控制 1】检查是否超过最大步数
        if step_no > self._loop_control.max_steps_per_turn:
            raise MaxStepsReached(self._loop_control.max_steps_per_turn)

        # 发送 Wire 事件：Step 开始
        wire_send(StepBegin(n=step_no))

        # 启动后台任务：转发 Approval 请求
        approval_task = asyncio.create_task(_pipe_approval_to_wire())

        try:
            # 🔍 【自动压缩】检查上下文是否太长
            if should_auto_compact(
                self._context.token_count,
                self._runtime.llm.max_context_size,
                trigger_ratio=self._loop_control.compaction_trigger_ratio,
                reserved_context_size=self._loop_control.reserved_context_size,
            ):
                logger.info("Context too long, compacting...")
                await self.compact_context()

            # 📍 【核心】执行一步推理
            logger.debug("Beginning step {step_no}", step_no=step_no)
            await self._checkpoint()
            step_outcome = await self._step()

        except BackToTheFuture as e:
            # DMail 时间旅行：回到过去的检查点
            back_to_the_future = e
        except Exception:
            # 其他异常：中断 Step
            wire_send(StepInterrupted())
            raise
        finally:
            # 停止 Approval 转发任务
            approval_task.cancel()

        # 处理 Step 结果
        if step_outcome is not None:
            # 消费 steer 消息（用户实时插入的指令）
            has_steers = await self._consume_pending_steers()

            # 📌 【停止条件 1】LLM 没有调用工具
            if step_outcome.stop_reason == "no_tool_calls" and has_steers:
                continue  # 有 steer 消息，强制再推理一次

            if step_outcome.stop_reason == "no_tool_calls":
                # 返回 LLM 的文本响应
                return TurnOutcome(
                    stop_reason="no_tool_calls",
                    final_message=step_outcome.assistant_message,
                    step_count=step_no,
                )

            # 📌 【停止条件 2】工具被用户拒绝
            if step_outcome.stop_reason == "tool_rejected":
                return TurnOutcome(
                    stop_reason="tool_rejected",
                    final_message=None,
                    step_count=step_no,
                )

        # 处理 DMail 时间旅行
        if back_to_the_future is not None:
            await self._context.revert_to(back_to_the_future.checkpoint_id)
            await self._checkpoint()
            await self._context.append_message(back_to_the_future.messages)

        # 消费 steer 消息（在 Step 之间）
        await self._consume_pending_steers()

        # 📌 如果没有停止信号，继续下一个 Step
```

**关键点**:
- ✅ **循环控制**: `max_steps_per_turn` 防止无限循环
- ✅ **自动压缩**: 上下文超过 85% 自动压缩
- ✅ **Approval 机制**: 后台任务转发用户确认请求
- ✅ **停止条件**: `no_tool_calls` 或 `tool_rejected`
- ✅ **Steer 机制**: 用户可实时插入新指令

---

### 4️⃣ `_step()` 方法 - 单步推理

**代码位置**: 第 459 行

**职责**: 调用 LLM 一次，执行工具，返回结果

```python
async def _step(self) -> StepOutcome | None:
    """Run a single step and return a stop outcome, or None to continue."""
    assert self._runtime.llm is not None
    chat_provider = self._runtime.llm.chat_provider

    # 定义单次推理函数
    async def _run_step_once() -> StepResult:
        return await kosong.step(
            chat_provider,                  # LLM 提供商（OpenAI/Kimi/...）
            self._agent.system_prompt,      # 系统提示
            self._agent.toolset,            # 工具集
            self._context.history,          # 对话历史
            on_message_part=wire_send,      # 流式输出回调
            on_tool_result=wire_send,       # 工具结果回调
        )

    # ⚡ 【重试机制】自动重试 LLM 调用
    @tenacity.retry(
        retry=retry_if_exception(self._is_retryable_error),
        before_sleep=partial(self._retry_log, "step"),
        wait=wait_exponential_jitter(initial=0.3, max=5, jitter=0.5),
        stop=stop_after_attempt(self._loop_control.max_retries_per_step),
        reraise=True,
    )
    async def _kosong_step_with_retry() -> StepResult:
        return await self._run_with_connection_recovery(
            "step",
            _run_step_once,
            chat_provider=chat_provider,
        )

    # 1. 执行 LLM 推理（带重试）
    result = await _kosong_step_with_retry()
    logger.debug("Got step result: {result}", result=result)

    # 2. 发送状态更新（token 使用量、上下文使用率）
    status_update = StatusUpdate(token_usage=result.usage, message_id=result.id)
    if result.usage is not None:
        await self._context.update_token_count(result.usage.input)
        snap = self.status
        status_update.context_usage = snap.context_usage
        status_update.context_tokens = snap.context_tokens
        status_update.max_context_tokens = snap.max_context_tokens
    wire_send(status_update)

    # 3. 等待所有工具执行完成
    results = await result.tool_results()
    logger.debug("Got tool results: {results}", results=results)

    # 4. 把 LLM 响应和工具结果添加到上下文（不可中断）
    await asyncio.shield(self._grow_context(result, results))

    # 5. 检查是否有工具被用户拒绝
    rejected = any(isinstance(result.return_value, ToolRejectedError) for result in results)
    if rejected:
        _ = self._denwa_renji.fetch_pending_dmail()
        return StepOutcome(stop_reason="tool_rejected", assistant_message=result.message)

    # 6. 处理 DMail（时间旅行）
    if dmail := self._denwa_renji.fetch_pending_dmail():
        raise BackToTheFuture(
            checkpoint_id=dmail.checkpoint_id,
            messages=dmail.messages,
        )

    # 7. 检查 LLM 是否调用了工具
    if len(result.message.tool_calls or []) == 0:
        # 没有工具调用 → 返回停止信号
        return StepOutcome(stop_reason="no_tool_calls", assistant_message=result.message)

    # 8. 有工具调用 → 返回 None，继续循环
    return None
```

**关键点**:
- ✅ **kosong.step()**: 统一的 LLM 调用接口
- ✅ **重试机制**: `max_retries_per_step` 次重试（默认 3 次）
- ✅ **流式输出**: `on_message_part` 实时发送给 UI
- ✅ **工具执行**: 并发执行多个工具调用
- ✅ **上下文更新**: `asyncio.shield` 保护不被中断

---

### 🔄 完整执行流程示例

#### 场景：用户说 "统计当前目录的 Python 文件数量"

```
┌─────────────────────────────────────────────────────────┐
│ run("统计当前目录的 Python 文件数量")                    │
└────────────────────┬────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────┐
│ _turn(Message(role="user", content="..."))              │
│   - 添加用户消息到上下文                                │
└────────────────────┬────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────┐
│ _agent_loop()  开始循环                                  │
└─────────────────────────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────┐
│ Step 1: _step()                                          │
│   LLM 推理:                                              │
│     "我需要用 Glob 工具查找 *.py 文件"                   │
│   工具调用:                                              │
│     Glob(pattern="*.py")                                 │
│   工具结果:                                              │
│     "main.py\ntest.py\nutils.py"                         │
│   返回: None  ← 继续循环                                 │
└────────────────────┬────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────┐
│ Step 2: _step()                                          │
│   LLM 推理（看到了工具结果）:                            │
│     "找到了 3 个 Python 文件：                           │
│      1. main.py                                          │
│      2. test.py                                          │
│      3. utils.py"                                        │
│   工具调用: 无                                           │
│   返回: StepOutcome(stop_reason="no_tool_calls")         │
└────────────────────┬────────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────────┐
│ _agent_loop() 结束                                       │
│   返回: TurnOutcome(stop_reason="no_tool_calls",        │
│                     final_message=...,                   │
│                     step_count=2)                        │
└─────────────────────────────────────────────────────────┘
```

---

### ⚡ 循环控制机制详解

#### 1. `max_steps_per_turn` - 最大步数限制

**代码位置**: 第 400 行

```python
if step_no > self._loop_control.max_steps_per_turn:
    raise MaxStepsReached(self._loop_control.max_steps_per_turn)
```

**默认值**: 100

**作用**: 防止 Agent 陷入死循环

**示例场景**:
```
假设 LLM 出现 bug，每次都调用相同的工具：

Step 1: 调用 ReadFile("config.json")
Step 2: 调用 ReadFile("config.json")  ← 重复了
Step 3: 调用 ReadFile("config.json")  ← 还在重复
...
Step 100: 调用 ReadFile("config.json")
Step 101: ⚠️ 抛出 MaxStepsReached 异常，强制停止
```

#### 2. `max_retries_per_step` - 单步重试次数

**默认值**: 3

**作用**: LLM API 调用失败时自动重试

**可重试的错误**:
- `APIConnectionError`: 网络连接失败
- `APITimeoutError`: 请求超时
- `APIStatusError`: HTTP 5xx 错误

**重试策略**:
```python
wait=wait_exponential_jitter(initial=0.3, max=5, jitter=0.5)

重试 1: 等待 0.3 秒（±0.5 秒抖动）
重试 2: 等待 0.6 秒（±0.5 秒抖动）
重试 3: 等待 1.2 秒（±0.5 秒抖动）
超过 3 次: 抛出异常
```

#### 3. `compaction_trigger_ratio` - 压缩触发比例

**默认值**: 0.85 (85%)

**作用**: 上下文使用率超过阈值时自动压缩

```python
if should_auto_compact(
    token_count,
    max_context_size,
    trigger_ratio=0.85,
    reserved_context_size=50000,
):
    await self.compact_context()
```

**触发条件**（满足任一即可）:
1. 上下文使用率 ≥ 85%
2. 剩余空间 < 50000 tokens

**示例**:
```
假设 max_context_size = 200,000 tokens

情况 1: token_count = 170,000 (85%)
  → 触发压缩 ✅

情况 2: token_count = 160,000 (80%)
  剩余空间 = 40,000 < 50,000
  → 触发压缩 ✅

情况 3: token_count = 100,000 (50%)
  → 不触发压缩 ❌
```

---

### 🎨 其他关键机制

#### 1. Steer 机制 - 实时插入指令

**作用**: 用户可以在 Agent 运行时插入新指令，Agent 会重新考虑

```python
# 用户在 UI 点击 "Steer" 按钮
soul.steer("请使用更简洁的代码")

# Agent 循环中消费 steer
has_steers = await self._consume_pending_steers()
if step_outcome.stop_reason == "no_tool_calls" and has_steers:
    continue  # 强制再推理一次
```

**示例**:
```
Step 1: LLM 生成了冗长的代码
用户插入 steer: "请使用更简洁的代码"
Step 2: LLM 看到 steer 消息，重新生成简洁版本
```

#### 2. DMail 时间旅行 - 回到过去

**作用**: 回溯到历史检查点，重新执行

```python
# SendDMail 工具被调用
await send_dmail(checkpoint_id=2, new_message="...")

# Agent 循环中处理
if dmail := self._denwa_renji.fetch_pending_dmail():
    raise BackToTheFuture(checkpoint_id=dmail.checkpoint_id, ...)

# _agent_loop() 捕获异常
await self._context.revert_to(checkpoint_id)
await self._context.append_message(new_messages)
```

**示例**:
```
Checkpoint 0: 用户输入
Checkpoint 1: LLM 推理 A
Checkpoint 2: LLM 推理 B
Checkpoint 3: LLM 推理 C

用户调用 SendDMail(checkpoint_id=1, "换个思路")
→ 回到 Checkpoint 1，从新路径继续
```

#### 3. Approval 机制 - 用户确认

**作用**: 某些工具需要用户确认后才能执行

```python
# 工具请求确认
approval_request = ApprovalRequest(
    action="WriteFile",
    description="写入 config.json",
    ...
)

# 用户在 UI 选择：
#   1. Approve (仅这次)
#   2. Approve for session (整个会话都允许)
#   3. Decline (拒绝)

# Agent 根据用户选择决定是否执行工具
```

---

### 💡 核心设计模式总结

#### 1. 三层递归架构
```
run()         ← 入口层：处理命令、OAuth
  ↓
_turn()       ← 准备层：检查、添加消息
  ↓
_agent_loop() ← 循环层：重复推理
  ↓
_step()       ← 执行层：调用 LLM + 工具
```

#### 2. 停止条件（三种）
- ✅ `no_tool_calls`: LLM 不调用工具，直接返回文本
- ✅ `tool_rejected`: 用户拒绝工具执行
- ✅ `MaxStepsReached`: 超过最大步数限制

#### 3. 错误恢复（三层）
- ✅ **网络重试**: LLM API 调用失败自动重试
- ✅ **连接恢复**: HTTP 客户端重建后重试
- ✅ **上下文保护**: `asyncio.shield` 防止中断

#### 4. 上下文管理
- ✅ **自动压缩**: 超过阈值自动压缩旧消息
- ✅ **检查点机制**: 支持回溯到历史状态
- ✅ **JSONL 持久化**: 对话历史保存到文件

---

### 📊 性能优化技巧

#### 1. 并发工具执行
```python
# kosong.step() 内部并发执行多个工具
tool_calls = [
    ReadFile("a.py"),
    ReadFile("b.py"),
    ReadFile("c.py"),
]
# 三个工具并发执行，而不是串行
```

#### 2. 流式输出
```python
# LLM 生成的文本实时发送给 UI
on_message_part=wire_send

# 用户可以边看边等，不用等全部生成完
```

#### 3. 后台任务
```python
# Approval 转发在后台运行，不阻塞主循环
approval_task = asyncio.create_task(_pipe_approval_to_wire())
```

---

### 🎓 面试话术（背下来！）

#### Q: 介绍一下 Agent 的执行流程

**A**:
> "Kimi CLI 的 Agent 采用三层递归设计。入口是 `run()` 方法，处理 OAuth 和命令；然后是 `_turn()` 做准备工作，把用户消息加入上下文；核心是 `_agent_loop()`，它是一个 `while True` 循环，每次调用 `_step()` 让 LLM 推理一次。如果 LLM 调用了工具，就继续循环让它看工具结果；如果 LLM 直接返回文本，循环结束。为了防止死循环，有 `max_steps_per_turn` 限制，默认 100 步。另外还有自动重试、上下文压缩、用户确认等机制保证系统稳定性。"

#### Q: 如何避免 Agent 陷入死循环？

**A**:
> "有三层保护机制。第一层是 `max_steps_per_turn`，默认 100 步，超过就抛异常强制停止。第二层是停止条件检测，如果 LLM 不调用工具或用户拒绝工具，循环自动结束。第三层是上下文压缩，当 token 使用率超过 85% 时自动压缩，防止无限增长。这三层机制确保 Agent 既有足够的自主性，又不会失控。"

#### Q: 工具调用失败怎么处理？

**A**:
> "有完善的错误处理机制。LLM API 调用失败会自动重试最多 3 次，采用指数退避策略。工具执行失败返回 `ToolError`，LLM 会看到错误信息重新规划。如果用户拒绝工具执行，返回 `tool_rejected` 停止循环。另外还有连接恢复机制，网络错误时重建 HTTP 客户端再重试。"

---

**状态**: ✅ Day 1 第 2 步完成（1.5 小时）
**关键收获**: 理解了 Agent 的核心循环机制，掌握了三层递归架构和循环控制
**下一步**: 阅读 `src/kimi_cli/soul/toolset.py` 工具系统实现

---

## 📋 Day 1 - 第 2.5 步：`run()` 方法深度剖析 ✅

### `run()` 方法完整解析

> 文件：`src/kimi_cli/soul/kimisoul.py` 第 237-263 行

这是 Agent 的**入口点**，每次用户输入都从这里开始。

---

### 📖 方法签名

```python
async def run(self, user_input: str | list[ContentPart]):
```

**参数类型**：
- `str`：纯文本输入，如 `"帮我写个脚本"`
- `list[ContentPart]`：多模态输入，可包含文本、图片、视频等

**`ContentPart` 的类型**（来自 kosong）：
```python
ContentPart = (
    TextPart |        # 文本
    ImageURLPart |    # 图片
    VideoURLPart |    # 视频
    AudioURLPart |    # 音频
    ThinkPart |       # 思考过程
    ToolCallPart      # 工具调用
)

# 多模态输入示例
user_input = [
    TextPart(text="这是什么图片？"),
    ImageURLPart(url="data:image/png;base64,iVBORw0KG...")
]
```

---

### 🔍 逐行代码解析

#### 1️⃣ **OAuth Token 刷新** ✨

```python
# Refresh OAuth tokens on each turn to avoid idle-time expirations.
await self._runtime.oauth.ensure_fresh(self._runtime)
```

##### 为什么需要？

**问题场景**：
```
10:00  用户登录 Kimi CLI
10:05  问一个问题 ✅ (token 有效)
11:30  再问一个问题 ❌ (token 已过期，1小时有效期)
```

##### `ensure_fresh()` 做了什么？

```python
async def ensure_fresh(self, runtime: Runtime) -> None:
    # 1. 获取 OAuth 配置引用
    ref = self._kimi_code_ref()
    if ref is None:
        return  # 没有配置，跳过

    # 2. 从文件加载 token
    token = load_tokens(ref)
    if token is None:
        return  # 没有 token，跳过

    # 3. 缓存 access_token（避免重复读文件）
    self._cache_access_token(ref, token)

    # 4. 应用 access_token 到 LLM 配置
    self._apply_access_token(runtime, token.access_token)

    # 5. 如果需要，刷新 token（后台异步）
    await self._refresh_tokens(ref, token, runtime)
```

##### Token 刷新的时机

```python
# 在 _refresh_tokens() 方法中
if token.expires_at is None:
    return  # 没有过期时间，不刷新

now = datetime.now(timezone.utc)
if now < token.expires_at - timedelta(minutes=5):
    return  # 还有 5 分钟以上才过期，不刷新

# 使用 refresh_token 换取新的 access_token
new_token = await _refresh_token_via_api(refresh_token)
save_tokens(ref, new_token)
```

**关键点**：
- ✅ **提前刷新**：提前 5 分钟刷新（避免请求时才发现过期）
- ✅ **静默刷新**：用户无感知，后台自动完成
- ✅ **失败兜底**：刷新失败不影响当前请求（只记录警告）

---

#### 2️⃣ **发送 Turn 开始事件**

```python
wire_send(TurnBegin(user_input=user_input))
```

##### `wire_send()` 是什么？

全局函数，用于发送 Wire 事件到 UI 层：

```python
# 定义在 src/kimi_cli/soul/__init__.py
def wire_send(message: WireMessage) -> None:
    wire = get_wire_or_none()
    if wire is not None:
        wire.soul_side.send(message)
```

##### `TurnBegin` 事件

```python
class TurnBegin(BaseModel):
    """
    Indicates the beginning of a new agent turn.
    This event must be sent before any other event in the turn.
    """
    user_input: str | list[ContentPart]
```

**UI 层收到后可以做什么？**
- 📝 显示用户输入内容
- 🔄 显示 "正在思考..." 加载动画
- 🧹 清空上一轮的临时状态
- 🔒 禁用输入框（防止重复提交）

##### Wire 协议的设计思想

```
Soul (后端)          Wire 协议          UI (前端)
    │                                       │
    ├─── TurnBegin ───────────────────────>│ 显示输入
    ├─── StepBegin ───────────────────────>│ 显示步骤
    ├─── TextPart ────────────────────────>│ 流式输出
    ├─── ToolCall ────────────────────────>│ 显示工具
    ├─── ToolResult ──────────────────────>│ 显示结果
    ├─── TurnEnd ─────────────────────────>│ 完成状态
```

**核心优势**：
- 🔗 **前后端解耦**：Soul 和 UI 完全分离
- 🎨 **多 UI 支持**：Shell、Web、ACP 用同一套事件
- 📡 **实时更新**：流式输出，用户实时看到进度

---

#### 3️⃣ **包装用户消息**

```python
user_message = Message(role="user", content=user_input)
text_input = user_message.extract_text(" ").strip()
```

##### `Message` 类

来自 `kosong` 框架，统一的消息格式：

```python
class Message:
    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[ContentPart]
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
```

**消息角色说明**：
- `system`: 系统提示（如 "你是一个编程助手"）
- `user`: 用户输入
- `assistant`: Agent 回复
- `tool`: 工具执行结果

##### `extract_text()` 方法

从多模态内容中提取纯文本：

```python
# 场景 1: 纯文本输入
content = "帮我写脚本"
message.extract_text(" ")  # → "帮我写脚本"

# 场景 2: 多模态输入
content = [
    TextPart(text="这是"),
    ImageURLPart(url="data:image/png;base64,..."),
    TextPart(text="什么图片？"),
]
message.extract_text(" ")  # → "这是 什么图片？"
# 注意：图片被跳过，文本用空格连接
```

**为什么需要 `text_input`？**
- 后续要检查是否是斜杠命令（如 `/help`）
- 斜杠命令只能是纯文本，不能包含图片
- 即使用户发送多模态消息，也能提取出命令部分

---

#### 4️⃣ **斜杠命令处理** 🎯

```python
if command_call := parse_slash_command_call(text_input):
    command = self._find_slash_command(command_call.name)
    if command is None:
        wire_send(TextPart(text=f'Unknown slash command "/{command_call.name}".'))
    else:
        ret = command.func(self, command_call.args)
        if isinstance(ret, Awaitable):
            await ret
```

##### 什么是斜杠命令？

用户输入以 `/` 开头的特殊命令，**直接执行**，不进入 Agent 循环：

```bash
/help              # 显示帮助信息
/clear             # 清空对话上下文
/compact           # 压缩上下文
/compact keep db   # 压缩时保留数据库相关内容
/model             # 切换模型
/export            # 导出会话
/import            # 导入会话
/skill:gen-docs    # 调用生成文档技能
/flow:release      # 执行发布流程
```

##### `parse_slash_command_call()` 解析命令

```python
def parse_slash_command_call(text: str) -> CommandCall | None:
    if not text.startswith("/"):
        return None

    # 分割命令名和参数（最多分割一次）
    parts = text.split(maxsplit=1)
    name = parts[0][1:]  # 去掉开头的 /
    args = parts[1] if len(parts) > 1 else ""

    return CommandCall(name=name, args=args)

# 示例
parse_slash_command_call("/help")
# → CommandCall(name="help", args="")

parse_slash_command_call("/compact keep database discussions")
# → CommandCall(name="compact", args="keep database discussions")

parse_slash_command_call("普通消息")
# → None（不是命令）
```

##### `_find_slash_command()` 查找命令

```python
def _find_slash_command(self, name: str) -> SlashCommand[Any] | None:
    return self._slash_command_map.get(name)

# _slash_command_map 是字典，包含所有注册的命令
{
    "help": SlashCommand(name="help", func=_help_command, ...),
    "clear": SlashCommand(name="clear", func=_clear_command, ...),
    "compact": SlashCommand(name="compact", func=_compact_command, ...),
    "model": SlashCommand(name="model", func=_model_command, ...),
    "export": SlashCommand(name="export", func=_export_command, ...),
    "skill:gen-docs": SlashCommand(...),  # 技能命令
    "flow:release": SlashCommand(...),    # 流程命令
    ...
}
```

##### 执行命令（同步/异步兼容）

```python
ret = command.func(self, command_call.args)
if isinstance(ret, Awaitable):
    await ret
```

**为什么需要检查 `Awaitable`？**

命令可以是同步或异步的：

```python
# 同步命令（直接返回，不需要 await）
def _help_command(soul: KimiSoul, args: str) -> None:
    wire_send(TextPart(text="帮助信息..."))
    # 返回 None

# 异步命令（需要 await）
async def _compact_command(soul: KimiSoul, args: str) -> None:
    await soul.compact_context(instruction=args)
    # 返回 Coroutine
```

**Python 的类型判断**：
```python
import collections.abc

# 同步函数返回值
ret1 = _help_command(...)
isinstance(ret1, Awaitable)  # False

# 异步函数返回值（Coroutine）
ret2 = _compact_command(...)
isinstance(ret2, Awaitable)  # True → 需要 await
```

**设计优势**：
- ✅ 兼容同步和异步命令
- ✅ 开发者不需要手动标记类型
- ✅ 运行时自动判断是否需要 await

---

#### 5️⃣ **Ralph 模式（反思循环）**

```python
elif self._loop_control.max_ralph_iterations != 0:
    runner = FlowRunner.ralph_loop(
        user_message,
        self._loop_control.max_ralph_iterations,
    )
    await runner.run(self, "")
```

##### 什么是 Ralph 模式？

**Ralph** = **R**eflection **A**gent **L**oop with **P**lanning and **H**euristics

一种让 Agent 自我反思和迭代优化的高级模式：

```
Turn 1: 生成初版方案
  ↓ 自动反思
Turn 2: 发现问题 + 改进版本
  ↓ 再次反思
Turn 3: 进一步优化
  ↓ 重复 N 次
Final: 输出最优方案
```

##### 配置方式

```toml
# ~/.kimi/config.toml
[loop_control]
max_ralph_iterations = 3  # 允许 3 次反思迭代

# 或者设置为 0（默认，禁用 Ralph）
max_ralph_iterations = 0
```

##### `FlowRunner.ralph_loop()` 工作原理

```python
# 伪代码
class FlowRunner:
    @staticmethod
    def ralph_loop(message, max_iterations):
        flow = Flow([
            # 初始节点
            Node("initial", prompt=message),

            # 反思节点
            Node("reflect", prompt="""
                分析前一个回答：
                1. 有哪些优点？
                2. 有哪些不足？
                3. 如何改进？
            """),

            # 改进节点
            Node("improve", prompt="""
                基于反思，生成改进版本：
                - 保留优点
                - 修正不足
                - 优化细节
            """),

            # 循环边：improve → reflect
            # 最多重复 max_iterations 次
        ])
        return FlowRunner(flow)
```

##### 实际示例

```
用户: 帮我设计一个用户表的数据库结构

Turn 1 (initial):
  Agent:
    CREATE TABLE users (
      id INT PRIMARY KEY,
      name VARCHAR(100),
      email VARCHAR(100)
    );

Turn 2 (reflect):
  Agent:
    反思：
    - 缺少索引
    - 没有外键约束
    - 缺少时间戳字段

Turn 3 (improve):
  Agent:
    CREATE TABLE users (
      id INT PRIMARY KEY AUTO_INCREMENT,
      name VARCHAR(100) NOT NULL,
      email VARCHAR(100) NOT NULL UNIQUE,
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
      updated_at TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
      INDEX idx_email (email)
    );

Turn 4 (reflect):
  Agent:
    反思：
    - 可以添加软删除
    - 可以优化查询性能

Turn 5 (improve):
  Agent:
    CREATE TABLE users (
      id INT PRIMARY KEY AUTO_INCREMENT,
      name VARCHAR(100) NOT NULL,
      email VARCHAR(100) NOT NULL,
      status ENUM('active', 'inactive', 'deleted') DEFAULT 'active',
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
      updated_at TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
      deleted_at TIMESTAMP NULL,
      INDEX idx_email (email),
      INDEX idx_status (status)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**注意事项**：
- ⚠️ Ralph 模式默认禁用（很少使用）
- ⚠️ 主要用于需要迭代优化的复杂任务
- ⚠️ 会消耗更多 token 和时间
- ⚠️ 需要模型有强大的自我反思能力

---

#### 6️⃣ **正常流程：进入 Turn**

```python
else:
    await self._turn(user_message)
```

这是 **99% 的情况** 走的路径：

- ✅ 输入不是斜杠命令
- ✅ 没有启用 Ralph 模式
- ✅ 正常的 Agent 对话流程

进入 `_turn()` 方法，开始标准的 Agent 循环（详见第 2 步）。

---

#### 7️⃣ **发送 Turn 结束事件**

```python
wire_send(TurnEnd())
```

```python
class TurnEnd(BaseModel):
    """
    Indicates the end of the current agent turn.
    This event must be sent after all other events in the turn.
    If the turn is interrupted, this event may be omitted.
    """
    pass
```

**UI 层收到后可以做什么？**
- ✅ 隐藏 "正在思考..." 加载动画
- ✅ 启用输入框（允许用户输入下一条消息）
- ✅ 显示 "完成" 状态标识
- ✅ 记录对话完成时间

**注意**：
- 如果 Turn 被中断（如用户按 Ctrl-C），可能不会发送 `TurnEnd`
- UI 层需要处理这种情况（如超时自动恢复）

---

### 🎨 完整流程图解

```
┌───────────────────────────────────────────────────────────┐
│ run(user_input)                                            │
└──────────────────────┬────────────────────────────────────┘
                       ↓
┌───────────────────────────────────────────────────────────┐
│ 1. 刷新 OAuth Token                                        │
│    await self._runtime.oauth.ensure_fresh(...)            │
│    - 检查 token 是否即将过期（5 分钟内）                  │
│    - 如果需要，使用 refresh_token 换取新 access_token     │
│    - 静默刷新，用户无感知                                 │
└──────────────────────┬────────────────────────────────────┘
                       ↓
┌───────────────────────────────────────────────────────────┐
│ 2. 发送 TurnBegin 事件                                     │
│    wire_send(TurnBegin(user_input=user_input))            │
│    → UI: 显示用户输入，启动加载动画，禁用输入框          │
└──────────────────────┬────────────────────────────────────┘
                       ↓
┌───────────────────────────────────────────────────────────┐
│ 3. 包装消息，提取文本                                      │
│    user_message = Message(role="user", content=...)       │
│    text_input = user_message.extract_text(" ").strip()    │
│    （用于检测斜杠命令）                                    │
└──────────────────────┬────────────────────────────────────┘
                       ↓
           ┌───────────┴───────────┐
           ↓                       ↓
  ┌─────────────────┐     ┌─────────────────┐
  │ 是斜杠命令？     │     │ 否               │
  │ text.startswith  │     └────────┬────────┘
  │    ("/")         │              ↓
  └────────┬────────┘     ┌─────────────────┐
           ↓              │ 启用 Ralph？     │
  ┌─────────────────┐    │ max_ralph_iter≠0│
  │ 执行命令         │    └────────┬────────┘
  │ - /help         │             ↓
  │ - /clear        │  ┌──────────┴──────────┐
  │ - /compact      │  ↓                     ↓
  │ - /skill:xxx    │ ┌─────────┐   ┌──────────────┐
  └────────┬────────┘ │ 是       │   │ 否            │
           │          │ Ralph    │   │ 正常流程      │
           │          │ 反思循环  │   │ _turn()      │
           │          └────┬─────┘   └──────┬───────┘
           │               ↓                ↓
           └───────────────┴────────────────┘
                           ↓
┌───────────────────────────────────────────────────────────┐
│ 4. 发送 TurnEnd 事件                                       │
│    wire_send(TurnEnd())                                    │
│    → UI: 隐藏加载动画，启用输入框，显示完成状态          │
└───────────────────────────────────────────────────────────┘
```

---

### 💡 核心设计思想

#### 1. **前后端解耦** - Wire 协议

```python
# Soul (后端) 只负责发送事件
wire_send(TurnBegin(...))
wire_send(TextPart(...))
wire_send(TurnEnd())

# UI (前端) 监听事件并更新界面
# Shell UI、Web UI、ACP UI 都用同一套事件协议
```

**优势**：
- 🔗 Soul 和 UI 完全解耦，互不依赖
- 🎨 轻松支持多种 UI（只需实现事件监听）
- 🔄 UI 可以独立升级，不影响 Soul

#### 2. **职责单一原则**

```python
run()           # 只负责：OAuth、命令分发、流程控制
_turn()         # 只负责：前置检查、添加消息
_agent_loop()   # 只负责：循环推理、停止判断
_step()         # 只负责：调用 LLM、执行工具
```

每个方法职责明确，便于理解和维护。

#### 3. **同步异步兼容**

```python
# 命令可以是同步的
def _help(soul, args):
    wire_send(TextPart(text="..."))

# 也可以是异步的
async def _compact(soul, args):
    await soul.compact_context()

# run() 自动处理
ret = command.func(self, args)
if isinstance(ret, Awaitable):
    await ret  # 只有异步函数才 await
```

**优势**：
- ✅ 开发者不需要关心命令是同步还是异步
- ✅ 运行时自动判断，无需手动标记
- ✅ 简化了命令开发流程

#### 4. **预防性设计**

```python
# 每次对话都刷新 token，而不是等到过期才刷新
await self._runtime.oauth.ensure_fresh(self._runtime)

# 提前 5 分钟刷新，避免请求时才发现过期
if now < token.expires_at - timedelta(minutes=5):
    return  # 还有 5 分钟以上，不刷新
```

**优势**：
- ✅ 用户无感知的静默刷新
- ✅ 避免请求时才发现 token 过期
- ✅ 提升用户体验

---

### 🎓 面试话术（必背！）

#### Q1: `run()` 方法的主要职责是什么？

**A**:
> "`run()` 是每次对话的入口点，负责三件事：
>
> 1. **刷新 OAuth token** - 提前 5 分钟静默刷新，避免过期
> 2. **判断输入类型** - 斜杠命令直接执行，Ralph 模式走反思循环，其他进入正常 Agent 循环
> 3. **发送 Wire 事件** - 通过 `TurnBegin` 和 `TurnEnd` 事件通知 UI 层
>
> 整个方法体现了职责单一、前后端解耦、预防性设计等核心思想。"

#### Q2: 为什么每次对话都要刷新 token？

**A**:
> "因为 OAuth access_token 有效期较短（通常 1 小时），用户可能长时间不用导致 token 过期。在每次对话开始时调用 `ensure_fresh()` 可以：
>
> 1. **检查过期时间** - 如果还有 5 分钟以上才过期，不刷新
> 2. **静默刷新** - 如果即将过期，使用 refresh_token 换取新 token
> 3. **用户无感** - 整个过程在后台完成，用户完全无感知
>
> 这是一种预防性设计，避免请求时才发现过期导致用户体验下降。"

#### Q3: Wire 协议的作用是什么？

**A**:
> "Wire 协议是 Kimi CLI 的事件流通信层，实现了 Soul（后端）和 UI（前端）的解耦：
>
> 1. **单向事件流** - Soul 只负责发送事件（`TurnBegin`、`TextPart`、`ToolCall` 等）
> 2. **UI 监听更新** - UI 层监听事件并更新界面
> 3. **多 UI 支持** - Shell、Web、ACP 三种 UI 用同一套事件协议
>
> 这种设计让 Kimi CLI 可以轻松支持多种前端，而不需要修改核心逻辑。"

#### Q4: 斜杠命令和普通对话有什么区别？

**A**:
> "斜杠命令以 `/` 开头，和普通对话有两个关键区别：
>
> 1. **直接执行** - 斜杠命令不进入 Agent 循环，直接调用对应函数
> 2. **同步异步兼容** - 通过 `isinstance(ret, Awaitable)` 判断，自动处理同步和异步命令
>
> 常见命令如 `/help`（帮助）、`/clear`（清空上下文）、`/compact`（压缩）等，主要用于元操作而不是 AI 对话。"

#### Q5: Ralph 模式适合什么场景？

**A**:
> "Ralph 模式是一种反思循环，适合需要迭代优化的复杂任务：
>
> 1. **工作原理** - Turn 1 生成初版 → Turn 2 反思问题 → Turn 3 改进版本 → 重复 N 次
> 2. **适用场景** - 设计方案、代码重构、文档优化等需要多次迭代的任务
> 3. **权衡取舍** - 会消耗更多 token 和时间，默认禁用
>
> 实际项目中很少使用，除非用户明确需要高质量的迭代优化结果。"

---

### 📊 关键数据流

```
用户输入 "帮我写个 Python 脚本"
       ↓
[OAuth] 静默刷新 token (后台)
       ↓
[Wire] TurnBegin → UI 更新状态
       ↓
[判断] 提取文本 → "帮我写个 Python 脚本"
       ↓
[路由] 不是命令 → 不是 Ralph → 进入 _turn()
       ↓
[执行] Agent 循环（详见第 2 步）
       ↓
[Wire] TurnEnd → UI 恢复输入框
```

---

### 🔍 实际调用链

```python
# 用户在 Shell 中输入
"帮我写脚本"
    ↓
# Shell UI 调用
await soul.run("帮我写脚本")
    ↓
# run() 方法
1. await oauth.ensure_fresh()      # Token 刷新
2. wire_send(TurnBegin(...))       # 通知 UI
3. user_message = Message(...)     # 包装消息
4. text_input = extract_text()     # 提取文本
5. if text.startswith("/"):        # 检查命令
       # 否
6. elif max_ralph_iterations != 0: # 检查 Ralph
       # 否
7. else:
       await self._turn(user_message)  # 进入 Agent 循环
8. wire_send(TurnEnd())            # 通知 UI 完成
```

---

**状态**: ✅ Day 1 第 2.5 步完成（30 分钟）
**关键收获**: 深入理解了 `run()` 方法的每一行代码，掌握了 OAuth 刷新、Wire 协议、命令分发、Ralph 模式等核心机制
**下一步**: 继续第 3 步 - 工具系统深入（toolset.py）

---

## 📋 Day 1 - 第 2.6 步：`_turn()` 方法深度剖析 ✅

### `_turn()` 方法完整解析

> 文件：`src/kimi_cli/soul/kimisoul.py` 第 265-275 行

这是 `run()` 和 `_agent_loop()` 之间的**桥梁层**，负责准备工作和安全检查。

---

### 📖 方法签名

```python
async def _turn(self, user_message: Message) -> TurnOutcome:
```

**参数**：
- `user_message`: 用户输入消息（已经被 `run()` 包装为 `Message` 对象）

**返回值** `TurnOutcome`：
```python
class TurnOutcome:
    stop_reason: TurnStopReason  # "no_tool_calls" | "tool_rejected"
    final_message: Message | None  # LLM 的最终回复
    step_count: int  # 这次对话用了多少步推理
```

---

### 🔍 完整代码

```python
async def _turn(self, user_message: Message) -> TurnOutcome:
    # 1. 检查 LLM 是否配置
    if self._runtime.llm is None:
        raise LLMNotSet()

    # 2. 检查模型能力是否满足需求
    if missing_caps := check_message(user_message, self._runtime.llm.capabilities):
        raise LLMNotSupported(self._runtime.llm, list(missing_caps))

    # 3. 创建检查点（第一次运行时创建 Checkpoint 0）
    await self._checkpoint()

    # 4. 添加用户消息到上下文（内存 + 磁盘）
    await self._context.append_message(user_message)
    logger.debug("Appended user message to context")

    # 5. 进入 Agent 主循环
    return await self._agent_loop()
```

---

### 🎯 逐行详解

#### 1️⃣ **LLM 配置检查**（第 266-267 行）

```python
if self._runtime.llm is None:
    raise LLMNotSet()
```

##### 为什么需要这个检查？

**问题场景**：
```bash
# 用户没有配置任何 LLM 就启动 Kimi CLI
kimi

# 或者配置文件损坏
~/.kimi/config.toml  # 空文件或格式错误
```

##### `LLMNotSet` 异常定义：

```python
class LLMNotSet(Exception):
    """Raised when the LLM is not set."""

    def __init__(self) -> None:
        super().__init__("LLM not set")
```

##### 实际错误提示：

```
❌ Error: LLM not set

Please configure your LLM provider in ~/.kimi/config.toml:

[llm]
provider = "openai"
model = "gpt-4"
api_key = "sk-..."
```

##### `self._runtime.llm` 的结构：

```python
class Runtime:
    llm: LLM | None  # LLM 配置对象
    config: Config
    oauth: OAuth
    ...

class LLM:
    provider: str           # "openai" | "kimi" | "anthropic"
    model_name: str         # "gpt-4" | "moonshot-v1-32k"
    chat_provider: ChatProvider  # Kosong 的聊天提供商
    capabilities: set[ModelCapability]  # 模型能力集
    max_context_size: int   # 上下文长度限制
```

---

#### 2️⃣ **模型能力检查**（第 269-270 行）✨

```python
if missing_caps := check_message(user_message, self._runtime.llm.capabilities):
    raise LLMNotSupported(self._runtime.llm, list(missing_caps))
```

##### 这是 Python 3.8+ 的 **海象操作符** (Walrus Operator)

等价于：
```python
missing_caps = check_message(user_message, self._runtime.llm.capabilities)
if missing_caps:
    raise LLMNotSupported(self._runtime.llm, list(missing_caps))
```

##### `check_message()` 函数实现

**文件位置**: `src/kimi_cli/soul/message.py` 第 64-76 行

```python
def check_message(
    message: Message,
    model_capabilities: set[ModelCapability]
) -> set[ModelCapability]:
    """Check the message content, return the missing model capabilities."""
    capabilities_needed = set[ModelCapability]()

    # 遍历消息中的每个内容部分
    for part in message.content:
        if isinstance(part, ImageURLPart):
            capabilities_needed.add("image_in")  # 需要图片输入能力
        elif isinstance(part, VideoURLPart):
            capabilities_needed.add("video_in")  # 需要视频输入能力
        elif isinstance(part, ThinkPart):
            capabilities_needed.add("thinking")  # 需要思考链能力

    # 返回缺失的能力（需要的 - 模型支持的）
    return capabilities_needed - model_capabilities
```

##### `ModelCapability` 的定义

```python
type ModelCapability = Literal[
    "image_in",     # 图片输入（如 GPT-4V、Claude 3）
    "video_in",     # 视频输入（如 Gemini）
    "audio_in",     # 音频输入
    "thinking",     # 思考链（如 o1）
    "streaming",    # 流式输出
    "tools",        # 工具调用
]
```

##### 实际场景示例

###### **场景 1：用户用 GPT-3.5 发送图片**

```python
# 用户消息
user_message = Message(
    role="user",
    content=[
        TextPart(text="这是什么图片？"),
        ImageURLPart(url="data:image/png;base64,...")
    ]
)

# GPT-3.5 的能力集
gpt35_capabilities = {"streaming", "tools"}  # 不支持图片

# check_message() 检测到需要 "image_in"
missing_caps = check_message(user_message, gpt35_capabilities)
# → {"image_in"}

# 抛出异常
raise LLMNotSupported(llm, ["image_in"])
```

**错误提示**：
```
❌ Error: LLM model 'gpt-3.5-turbo' does not support required capability: image_in.

Please use a vision-capable model like:
  - gpt-4-vision-preview
  - claude-3-opus-20240229
  - gemini-pro-vision
```

###### **场景 2：用户用 o1 模型（支持思考链）**

```python
# o1 模型的能力集
o1_capabilities = {"thinking", "tools"}

# 用户发送普通文本
user_message = Message(role="user", content="帮我写脚本")

# check_message() 检测到不需要特殊能力
missing_caps = check_message(user_message, o1_capabilities)
# → set()  空集，通过检查 ✅
```

###### **场景 3：用户用 Gemini 发送视频**

```python
# Gemini 的能力集
gemini_capabilities = {"image_in", "video_in", "streaming", "tools"}

# 用户发送视频
user_message = Message(
    role="user",
    content=[
        TextPart(text="分析这个视频"),
        VideoURLPart(url="data:video/mp4;base64,...")
    ]
)

# check_message() 检测到需要 "video_in"
missing_caps = check_message(user_message, gemini_capabilities)
# → set()  Gemini 支持视频，通过检查 ✅
```

##### `LLMNotSupported` 异常定义

```python
class LLMNotSupported(Exception):
    """Raised when the LLM does not have required capabilities."""

    def __init__(self, llm: LLM, capabilities: list[ModelCapability]):
        self.llm = llm
        self.capabilities = capabilities
        capabilities_str = "capability" if len(capabilities) == 1 else "capabilities"
        super().__init__(
            f"LLM model '{llm.model_name}' does not support required {capabilities_str}: "
            f"{', '.join(capabilities)}."
        )
```

---

#### 3️⃣ **创建检查点**（第 272 行）🔖

```python
await self._checkpoint()  # this creates the checkpoint 0 on first run
```

##### 为什么需要检查点？

检查点是 **DMail（时间旅行）功能** 的基础设施：

```
Checkpoint 0: 初始状态（对话开始前）
     ↓
Checkpoint 1: 用户消息添加后
     ↓
Checkpoint 2: LLM 第 1 次推理后
     ↓
Checkpoint 3: LLM 第 2 次推理后
     ↓
...
```

如果 Agent 走错路了，可以 **回到过去的检查点** 重新开始：

```python
# DMail 工具调用
send_dmail(
    checkpoint_id=1,  # 回到 Checkpoint 1
    message="换个思路，不要用递归"
)

# Agent 会：
# 1. 丢弃 Checkpoint 2、3 的所有状态
# 2. 回到 Checkpoint 1（撤销后续所有消息）
# 3. 添加新消息 "换个思路，不要用递归"
# 4. 从新分支重新推理
```

##### `_checkpoint()` 实现

```python
async def _checkpoint(self):
    await self._context.checkpoint(self._checkpoint_with_user_message)
```

**注意注释**：`this creates the checkpoint 0 on first run`

- **第一次调用**（在 `_turn()` 中）：创建 Checkpoint 0（对话初始状态）
- **后续调用**（在 `_agent_loop()` 中）：在每个 Step 前创建检查点

##### Context 的 `checkpoint()` 方法

**文件位置**: `src/kimi_cli/soul/context.py`

```python
class Context:
    _checkpoints: list[Checkpoint] = []

    async def checkpoint(self, checkpoint_with_user_message: bool):
        checkpoint_id = len(self._checkpoints)
        self._checkpoints.append(
            Checkpoint(
                checkpoint_id=checkpoint_id,
                message_count=len(self._history),  # 记录当前消息数量
                with_user_message=checkpoint_with_user_message,
            )
        )
```

**检查点存储的信息**：
```python
@dataclass
class Checkpoint:
    checkpoint_id: int          # 检查点编号
    message_count: int          # 当前有多少条消息
    with_user_message: bool     # 这个检查点是否包含用户消息
```

##### DMail 时间旅行示例

```
初始状态:
  history = []
  checkpoints = []

↓ await self._checkpoint()  # Checkpoint 0
  checkpoints = [Checkpoint(id=0, message_count=0)]

↓ await self._context.append_message(user_message)
  history = [Message(role="user", content="写个递归函数")]

↓ _agent_loop() → _step() → _checkpoint()  # Checkpoint 1
  checkpoints = [Checkpoint(id=0, ...), Checkpoint(id=1, message_count=1)]

↓ LLM 推理 + 添加 assistant 消息
  history = [
      Message(role="user", content="写个递归函数"),
      Message(role="assistant", content="def fib(n): return ..."),
  ]

↓ _step() → _checkpoint()  # Checkpoint 2
  checkpoints = [..., Checkpoint(id=2, message_count=2)]

↓ 用户调用 SendDMail(checkpoint_id=1, message="改用循环")

↓ 回溯到 Checkpoint 1
  await self._context.revert_to(checkpoint_id=1)
  # history 恢复到只有 1 条消息
  history = [Message(role="user", content="写个递归函数")]

↓ 添加新消息
  await self._context.append_message(dmail_message)
  history = [
      Message(role="user", content="写个递归函数"),
      Message(role="user", content="改用循环"),  # 新分支
  ]

↓ 重新推理
  # Agent 看到新的指令，生成不同的代码
```

---

#### 4️⃣ **添加用户消息到上下文**（第 273-274 行）💾

```python
await self._context.append_message(user_message)
logger.debug("Appended user message to context")
```

##### `append_message()` 实现

**文件位置**: `src/kimi_cli/soul/context.py` 第 162-169 行

```python
async def append_message(self, message: Message | Sequence[Message]):
    logger.debug("Appending message(s) to context: {message}", message=message)

    # 1. 规范化输入（单个消息 → 列表）
    messages = [message] if isinstance(message, Message) else message

    # 2. 添加到内存中的历史记录
    self._history.extend(messages)

    # 3. 持久化到 JSONL 文件（异步写入）
    async with aiofiles.open(self._file_backend, "a", encoding="utf-8") as f:
        for message in messages:
            # 每条消息一行 JSON
            await f.write(message.model_dump_json(exclude_none=True) + "\n")
```

##### JSONL 文件格式示例

**文件位置**：`~/.kimi/sessions/<session-id>/context.jsonl`

```jsonl
{"role":"user","content":"帮我写个 Python 脚本"}
{"role":"assistant","content":"好的，我来帮你写脚本","tool_calls":[{"id":"call_abc","function":{"name":"WriteFile","arguments":"{\"path\":\"script.py\"}"}}]}
{"role":"tool","content":[{"type":"text","text":"<system>File written successfully</system>"}],"tool_call_id":"call_abc"}
{"role":"assistant","content":"脚本已经写好了"}
{"role":"_usage","token_count":1250}
```

**每一行代表**：
- 第 1 行：用户消息
- 第 2 行：Assistant 消息（包含工具调用）
- 第 3 行：工具结果消息
- 第 4 行：Assistant 最终回复
- 第 5 行：Token 使用量记录（特殊角色 `_usage`）

##### 为什么要持久化？

1. **会话恢复**：关闭 CLI 后可以恢复对话
   ```bash
   # 第一天
   kimi
   > 帮我写个脚本
   > (Ctrl-D 退出)

   # 第二天
   kimi --resume last
   > 继续改进那个脚本  # 可以接着上次的对话
   ```

2. **会话导出**：`/export` 命令导出对话历史
   ```bash
   > /export ~/my-session.jsonl
   ✓ Session exported to ~/my-session.jsonl
   ```

3. **会话导入**：`/import` 命令导入别人的会话
   ```bash
   > /import ~/colleague-session.jsonl
   ✓ Session imported (23 messages)
   ```

4. **审计日志**：记录完整的对话历史（用于调试、分析）

5. **DMail 回溯**：时间旅行需要读取历史消息

##### 为什么用 JSONL 格式？

**JSONL** = JSON Lines（每行一个独立的 JSON 对象）

**优势**：
- ✅ **追加友好**：新消息直接追加到文件末尾，无需重写整个文件
- ✅ **性能好**：不需要解析整个文件，只读需要的行
- ✅ **容错性强**：单行损坏不影响其他行
- ✅ **流式处理**：可以边读边处理，适合大文件
- ✅ **易于调试**：文本格式，可以直接用编辑器查看

**对比 JSON 格式**：
```json
// 传统 JSON（不适合追加）
{
  "messages": [
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "..."}
  ]
}

// 追加新消息需要：
// 1. 读取整个文件
// 2. 解析 JSON
// 3. 添加新消息
// 4. 重新序列化
// 5. 重写整个文件
// 😱 性能差，容易出错
```

```jsonl
// JSONL（适合追加）
{"role":"user","content":"..."}
{"role":"assistant","content":"..."}
{"role":"user","content":"新消息"}  ← 直接追加一行，完成！✅
```

---

#### 5️⃣ **记录日志**（第 274 行）

```python
logger.debug("Appended user message to context")
```

这是一条 **debug 级别** 的日志，默认不显示。

##### 开启 debug 日志

```bash
# 方式 1: 命令行参数
kimi --log-level debug

# 方式 2: 环境变量
export KIMI_LOG_LEVEL=debug
kimi

# 方式 3: 配置文件
# ~/.kimi/config.toml
[logging]
level = "debug"
```

##### 日志输出示例

```
2026-03-07 15:30:42.123 | DEBUG | kimi_cli.soul.kimisoul:_turn:274 - Appended user message to context
```

**包含信息**：
- 时间戳：`2026-03-07 15:30:42.123`
- 级别：`DEBUG`
- 模块：`kimi_cli.soul.kimisoul`
- 函数：`_turn`
- 行号：`274`
- 消息：`Appended user message to context`

##### 日志级别说明

```python
# Kimi CLI 使用 loguru 库
logger.trace()    # 最详细（包括变量值、调用栈）
logger.debug()    # 调试信息（函数调用、状态变化）
logger.info()     # 一般信息（用户可见的操作）
logger.warning()  # 警告信息（可能有问题但不影响运行）
logger.error()    # 错误信息（操作失败）
logger.critical() # 严重错误（系统崩溃）
```

---

#### 6️⃣ **进入 Agent 主循环**（第 275 行）🔁

```python
return await self._agent_loop()
```

**这是真正开始工作的地方**！

- `_turn()` 只是准备工作（检查、添加消息、创建检查点）
- `_agent_loop()` 才是核心推理循环（详见 Day 1 第 2 步）

**返回值** `TurnOutcome` 包含：
```python
TurnOutcome(
    stop_reason="no_tool_calls",  # 或 "tool_rejected"
    final_message=Message(...),   # LLM 的最终回复
    step_count=3,                 # 这次对话用了 3 步推理
)
```

---

## 🎨 完整数据流图解

```
┌─────────────────────────────────────────────────────────────┐
│ run("帮我写个脚本")                                          │
│   ↓ 包装为 Message                                          │
│ _turn(Message(role="user", content="帮我写个脚本"))         │
└─────────────────────────────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│ 1️⃣ 检查 LLM 是否配置                                        │
│    if self._runtime.llm is None:                            │
│        raise LLMNotSet() ❌                                  │
│    ✅ 通过（LLM 已配置）                                     │
└────────────────────────┬────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│ 2️⃣ 检查模型能力                                             │
│    check_message(user_message, llm.capabilities)            │
│                                                              │
│    用户消息内容: [TextPart(text="帮我写个脚本")]           │
│    需要的能力: set()  (无特殊要求)                         │
│    模型能力: {"streaming", "tools"}                         │
│    缺失能力: set() - set() = set() (无缺失)                │
│    ✅ 通过                                                   │
└────────────────────────┬────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│ 3️⃣ 创建检查点 0                                             │
│    await self._checkpoint()                                 │
│                                                              │
│    Context._checkpoints:                                    │
│      [Checkpoint(id=0, message_count=0)]  ← 新建           │
│    ✅ Checkpoint 0 created                                  │
└────────────────────────┬────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│ 4️⃣ 添加消息到上下文                                         │
│    await self._context.append_message(user_message)        │
│                                                              │
│    📝 内存: self._history.extend([message])                 │
│       self._history = [                                     │
│           Message(role="user", content="帮我写个脚本")      │
│       ]                                                      │
│                                                              │
│    💾 磁盘: ~/.kimi/sessions/.../context.jsonl              │
│       {"role":"user","content":"帮我写个脚本"}\n            │
│    ✅ Message appended                                      │
└────────────────────────┬────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│ 5️⃣ 记录日志                                                 │
│    logger.debug("Appended user message to context")        │
│    ✅ Logged (debug 级别，默认不显示)                       │
└────────────────────────┬────────────────────────────────────┘
         ↓
┌─────────────────────────────────────────────────────────────┐
│ 6️⃣ 进入 Agent 主循环                                        │
│    return await self._agent_loop()                         │
│                                                              │
│    开始循环推理：                                           │
│      Step 1 → LLM 推理 → 工具调用                          │
│      Step 2 → LLM 推理 → 返回结果                          │
│                                                              │
│    返回: TurnOutcome(                                       │
│        stop_reason="no_tool_calls",                         │
│        final_message=Message(...),                          │
│        step_count=2                                         │
│    )                                                        │
└─────────────────────────────────────────────────────────────┘
```

---

## ⚠️ 异常处理流程

### 异常 1: `LLMNotSet`

```python
try:
    await soul._turn(user_message)
except LLMNotSet:
    wire_send(TextPart(text="""
        ❌ LLM not configured.

        Please set up your LLM in ~/.kimi/config.toml:

        [llm]
        provider = "openai"
        model = "gpt-4"
        api_key = "sk-..."

        Or set environment variables:
        export OPENAI_API_KEY="sk-..."
    """))
```

### 异常 2: `LLMNotSupported`

```python
try:
    await soul._turn(user_message)
except LLMNotSupported as e:
    # e.llm: LLM 对象
    # e.capabilities: 缺失的能力列表

    suggestions = {
        "image_in": ["gpt-4-vision-preview", "claude-3-opus", "gemini-pro-vision"],
        "video_in": ["gemini-pro-vision", "gemini-1.5-pro"],
        "thinking": ["o1-preview", "o1-mini"],
    }

    missing = e.capabilities[0]
    models = suggestions.get(missing, [])

    wire_send(TextPart(text=f"""
        ❌ Model '{e.llm.model_name}' does not support: {', '.join(e.capabilities)}

        Suggested models for this task:
        {chr(10).join(f'  - {m}' for m in models)}

        To switch model:
        > /model {models[0] if models else 'gpt-4'}
    """))
```

---

## 💡 核心设计思想

### 1. **防御式编程** 🛡️

```python
# 检查 1: LLM 配置
if self._runtime.llm is None:
    raise LLMNotSet()

# 检查 2: 模型能力
if missing_caps := check_message(...):
    raise LLMNotSupported(...)
```

**原则**：
- ✅ **提前失败（Fail Fast）**：在最早的阶段发现问题
- ✅ **明确错误**：给出具体的错误信息和解决方案
- ✅ **避免浪费**：不把无效请求发送到 LLM API

### 2. **职责分离** 📦

```python
run()          # 负责：OAuth、命令分发、流程控制
_turn()        # 负责：准备工作和安全检查
_agent_loop()  # 负责：循环推理、停止判断
_step()        # 负责：单步 LLM 调用、工具执行
```

**每个方法只做一件事**，便于理解、测试和维护。

### 3. **状态持久化** 💾

```python
# 双重保存机制
self._history.extend(messages)  # 内存（快速访问）
await f.write(message.json())   # 磁盘（持久化）
```

**优势**：
- ✅ 断电/崩溃后可恢复
- ✅ 支持会话导入导出
- ✅ 支持 DMail 时间旅行
- ✅ 提供完整的审计日志

### 4. **检查点机制** 🔖

```python
await self._checkpoint()  # Checkpoint 0 (初始状态)
await self._context.append_message(user_message)
# 进入循环后还会有更多检查点...
```

**类比 Git**：
```
git commit -m "Initial state"        ← Checkpoint 0
git commit -m "User message added"   ← Checkpoint 1
git commit -m "LLM response 1"       ← Checkpoint 2
git commit -m "LLM response 2"       ← Checkpoint 3

# 回到 Checkpoint 1
git reset --hard HEAD~2
```

**用途**：
- ✅ DMail 时间旅行（回到过去重新开始）
- ✅ 错误恢复（推理出错后回滚）
- ✅ 会话快照（保存关键状态）

---

## 🎓 面试话术（必背！）

### Q1: `_turn()` 方法的主要职责是什么？

**A**:
> "`_turn()` 是 Agent 循环前的**准备层**，负责四件事：
>
> 1. **安全检查** - 确保 LLM 已配置，且支持用户消息需要的能力（图片、视频、思考链）
> 2. **创建检查点** - 为 DMail 时间旅行功能打下基础，类似 Git 的 commit
> 3. **持久化消息** - 把用户消息同时保存到内存（快速访问）和 JSONL 文件（持久化）
> 4. **启动循环** - 调用 `_agent_loop()` 开始真正的推理
>
> 这体现了**职责单一**和**防御式编程**的设计思想。"

### Q2: 为什么要检查模型能力？

**A**:
> "因为不同 LLM 支持的功能不同。比如 GPT-3.5 不支持图片输入，o1 支持思考链。如果用户用 GPT-3.5 发送图片，`check_message()` 会检测到缺失 `image_in` 能力，立即抛出 `LLMNotSupported` 异常，给用户明确的错误提示和建议的替代模型，避免请求发送到 API 后才失败。
>
> 这是**提前失败（Fail Fast）**的设计原则，既节省 token 费用，又提升用户体验。"

### Q3: 检查点机制的作用是什么？

**A**:
> "检查点是为 **DMail 时间旅行** 功能设计的，类似 Git 的 commit 机制。Agent 在每个关键节点（Turn 开始、每个 Step 前）创建检查点，记录当时的消息数量和状态。
>
> 如果 Agent 走错路了，用户可以调用 `SendDMail` 工具回到过去的检查点，添加新指令从新分支重新开始。比如 Agent 用递归写代码，用户可以回到初始状态，让它改用循环实现。
>
> 这在复杂任务中特别有用，避免从头开始，节省时间和 token。"

### Q4: 为什么要把消息持久化到 JSONL 文件？

**A**:
> "有五个原因：
>
> 1. **会话恢复** - 关闭 CLI 后可以恢复对话，支持 `--resume` 参数
> 2. **会话导出/导入** - 支持 `/export` 和 `/import` 命令，团队协作时很有用
> 3. **审计日志** - 完整记录所有对话历史，便于调试和分析
> 4. **DMail 回溯** - 时间旅行需要读取历史消息重建状态
> 5. **性能优化** - JSONL 格式（每行一个 JSON）适合追加写入，无需重写整个文件
>
> 相比传统 JSON，JSONL 追加性能好、容错性强、易于流式处理，是日志类数据的最佳选择。"

### Q5: 海象操作符在这里的作用是什么？

**A**:
> "海象操作符 `:=` 是 Python 3.8+ 的特性，可以在表达式中赋值。
>
> ```python
> if missing_caps := check_message(...):
>     raise LLMNotSupported(...)
> ```
>
> 这一行代码同时做了两件事：
> 1. 调用 `check_message()` 并赋值给 `missing_caps`
> 2. 检查 `missing_caps` 是否为真（非空集合）
>
> 好处是代码更简洁，且 `missing_caps` 可以在后续的异常处理中使用。不用海象操作符需要写两行代码。"

---

## 📊 与其他方法的协作关系

```
┌─────────────────────────────────────────────────────────┐
│                    KimiSoul 方法层次                     │
└─────────────────────────────────────────────────────────┘

run()               ← 入口层（用户交互）
  │ 功能：OAuth 刷新、命令分发、Wire 事件
  │
  ↓ 调用
_turn()             ← 准备层（安全检查）✅ 本节重点
  │ 功能：LLM 检查、能力检查、检查点、消息持久化
  │
  ↓ 调用
_agent_loop()       ← 循环层（重复推理）
  │ 功能：循环控制、自动压缩、停止判断
  │
  ↓ 循环调用
_step()             ← 执行层（单步推理）
  │ 功能：调用 LLM、执行工具、返回结果
  │
  ↓ 返回
TurnOutcome         ← 结果对象
    stop_reason: "no_tool_calls" | "tool_rejected"
    final_message: Message | None
    step_count: int
```

---

**状态**: ✅ Day 1 第 2.6 步完成（40 分钟）
**关键收获**: 深入理解了 `_turn()` 方法的守门员角色，掌握了模型能力检查、检查点机制、JSONL 持久化等核心设计
**下一步**: 继续第 3 步 - 工具系统深入（toolset.py）

---

## 📋 Day 1 - 第 3 步：工具的实际执行 (`tool.call()`) ✅

> 文件：`src/kimi_cli/tools/file/read.py`, `src/kimi_cli/tools/shell/__init__.py`, `src/kimi_cli/tools/think/__init__.py`

---

## 概述

在 Kimi CLI 中，**工具(Tool)就是 Agent 可以调用的函数**。每个工具都是一个 Python 类，继承自 `CallableTool2`，实现了 `__call__` 方法。当 LLM 决定调用某个工具时，`KimiToolset` 会：

1. 解析工具调用参数
2. 通过依赖注入创建工具实例
3. 调用工具的 `__call__` 方法
4. 返回工具执行结果

下面我会通过**三个真实工具**，从简单到复杂，讲解工具是如何设计和执行的。

---

## 案例 1: Think 工具 (最简单的工具)

### 工具定义

```python
# src/kimi_cli/tools/think/__init__.py
from kosong.tooling import CallableTool2, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field

class Params(BaseModel):
    thought: str = Field(description="A thought to think about.")

class Think(CallableTool2[Params]):
    name: str = "Think"
    description: str = load_desc(Path(__file__).parent / "think.md", {})
    params: type[Params] = Params

    @override
    async def __call__(self, params: Params) -> ToolReturnValue:
        return ToolOk(output="", message="Thought logged")
```

### 核心概念

1. **参数定义 (`Params`)**:
   - 使用 Pydantic `BaseModel` 定义工具的输入参数
   - `Field` 的 `description` 会发送给 LLM，让 LLM 知道如何填写参数
   - LLM 看到的 JSON Schema 大致如下：
     ```json
     {
       "name": "Think",
       "parameters": {
         "type": "object",
         "properties": {
           "thought": {"type": "string", "description": "A thought to think about."}
         },
         "required": ["thought"]
       }
     }
     ```

2. **工具类 (`Think`)**:
   - 继承 `CallableTool2[Params]` (泛型类型确保参数类型安全)
   - `name`: 工具名称，LLM 会看到这个名字
   - `description`: 工具的详细说明 (从 `think.md` 加载)
   - `params`: 参数类型 (Pydantic 模型)

3. **执行方法 (`__call__`)**:
   - **输入**: `params: Params` (已经被 Pydantic 验证和解析)
   - **输出**: `ToolReturnValue` (可以是 `ToolOk` 或 `ToolError`)
   - Think 工具非常简单，只是记录了思考内容，不做任何实际操作

### 调用流程

```
LLM 决定 → kosong.step() 触发 on_tool_call
  ↓
KimiToolset.handle() 解析参数
  ↓
Think.__call__(params=Params(thought="..."))
  ↓
返回 ToolOk(output="", message="Thought logged")
```

### 实际效果

- **LLM 的工具调用**:
  ```json
  {
    "name": "Think",
    "arguments": {"thought": "我需要先检查文件是否存在"}
  }
  ```

- **执行结果**:
  ```json
  {
    "tool_call_id": "call_123",
    "return_value": {
      "output": "",
      "message": "Thought logged"
    }
  }
  ```

---

## 案例 2: ReadFile 工具 (典型的文件操作工具)

### 工具定义（简化版）

```python
# src/kimi_cli/tools/file/read.py
from kaos.path import KaosPath
from kosong.tooling import CallableTool2, ToolError, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field

class Params(BaseModel):
    path: str = Field(description="The path to the file to read...")
    line_offset: int = Field(description="...", default=1, ge=1)
    n_lines: int = Field(description="...", default=MAX_LINES, ge=1)

class ReadFile(CallableTool2[Params]):
    name: str = "ReadFile"
    params: type[Params] = Params

    def __init__(self, runtime: Runtime) -> None:
        super().__init__(description=load_desc(...))
        self._runtime = runtime
        self._work_dir = runtime.builtin_args.KIMI_WORK_DIR

    async def __call__(self, params: Params) -> ToolReturnValue:
        # 1. 参数验证
        if not params.path:
            return ToolError(message="File path cannot be empty.", brief="Empty file path")

        # 2. 路径解析和安全检查
        p = KaosPath(params.path).expanduser()
        if err := await self._validate_path(p):
            return err
        p = p.canonical()

        # 3. 文件存在性检查
        if not await p.exists():
            return ToolError(message=f"`{params.path}` does not exist.", brief="File not found")

        # 4. 文件类型检查
        header = await p.read_bytes(MEDIA_SNIFF_BYTES)
        file_type = detect_file_type(str(p), header=header)
        if file_type.kind in ("image", "video"):
            return ToolError(message="...", brief="Unsupported file type")

        # 5. 读取文件内容 (带行号)
        lines: list[str] = []
        current_line_no = 0
        async for line in p.read_lines(errors="replace"):
            current_line_no += 1
            if current_line_no < params.line_offset:
                continue
            lines.append(truncate_line(line, MAX_LINE_LENGTH))
            if len(lines) >= params.n_lines or len(lines) >= MAX_LINES:
                break

        # 6. 格式化输出 (带行号，类似 cat -n)
        lines_with_no: list[str] = []
        for line_num, line in zip(range(params.line_offset, ...), lines):
            lines_with_no.append(f"{line_num:6d}\t{line}")

        # 7. 返回结果
        return ToolOk(
            output="".join(lines_with_no),
            message=f"{len(lines)} lines read from file starting from line {params.line_offset}."
        )
```

### 核心概念

1. **依赖注入 (`__init__`)**:
   - 工具可以在构造函数中接收依赖 (如 `runtime: Runtime`)
   - `KimiToolset` 在创建工具时会自动注入这些依赖
   - 这些依赖在工具的整个生命周期中可用

2. **复杂参数 (`Params`)**:
   - 多个参数，支持默认值 (`default=1`)
   - 参数验证 (`ge=1` 表示 greater or equal to 1)
   - Pydantic 会在 `__call__` 之前自动验证参数

3. **错误处理**:
   - 返回 `ToolError` 而不是抛出异常
   - `message`: 详细的错误信息 (给 LLM 看)
   - `brief`: 简短的错误摘要 (给用户看)

4. **异步 I/O**:
   - 使用 `async for` 异步读取文件
   - 使用 `KaosPath` (PyKAOS 抽象层，支持本地和远程 SSH)

5. **安全性**:
   - 路径验证 (`_validate_path`)
   - 防止读取工作目录外的文件 (除非使用绝对路径)
   - 文件类型检测 (拒绝二进制/媒体文件)

### 调用流程

```
LLM 决定读取文件 → kosong.step() 触发
  ↓
KimiToolset.handle() 解析参数
  ↓
ReadFile.__call__(params=Params(path="test.py", line_offset=1, n_lines=100))
  ↓
执行过程:
  1. 验证路径 (安全检查)
  2. 检查文件存在
  3. 检测文件类型
  4. 异步读取文件内容
  5. 格式化为带行号的输出
  ↓
返回 ToolOk(output="     1\tdef foo():\n     2\t    ...", message="100 lines read...")
```

### 实际效果

- **LLM 的工具调用**:
  ```json
  {
    "name": "ReadFile",
    "arguments": {
      "path": "src/main.py",
      "line_offset": 1,
      "n_lines": 50
    }
  }
  ```

- **执行结果**:
  ```json
  {
    "tool_call_id": "call_456",
    "return_value": {
      "output": "     1\timport asyncio\n     2\t...",
      "message": "50 lines read from file starting from line 1."
    }
  }
  ```

---

## 案例 3: Shell 工具 (最复杂的工具，涉及用户批准和流式输出)

### 工具定义（简化版）

```python
# src/kimi_cli/tools/shell/__init__.py
import kaos
from kosong.tooling import CallableTool2, ToolReturnValue
from pydantic import BaseModel, Field

class Params(BaseModel):
    command: str = Field(description="The bash command to execute.")
    timeout: int = Field(description="...", default=60, ge=1, le=300)

class Shell(CallableTool2[Params]):
    name: str = "Shell"
    params: type[Params] = Params

    def __init__(self, approval: Approval, environment: Environment):
        super().__init__(description=load_desc(...))
        self._approval = approval
        self._shell_path = environment.shell_path

    async def __call__(self, params: Params) -> ToolReturnValue:
        builder = ToolResultBuilder()

        # 1. 参数验证
        if not params.command:
            return builder.error("Command cannot be empty.", brief="Empty command")

        # 2. 用户批准 (安全机制)
        if not await self._approval.request(
            self.name,
            "run command",
            f"Run command `{params.command}`",
            display=[ShellDisplayBlock(language="bash", command=params.command)],
        ):
            return ToolRejectedError()

        # 3. 定义回调函数 (流式输出)
        def stdout_cb(line: bytes):
            line_str = line.decode(encoding="utf-8", errors="replace")
            builder.write(line_str)  # 实时追加输出

        def stderr_cb(line: bytes):
            line_str = line.decode(encoding="utf-8", errors="replace")
            builder.write(line_str)

        # 4. 执行命令
        try:
            exitcode = await self._run_shell_command(
                params.command, stdout_cb, stderr_cb, params.timeout
            )

            if exitcode == 0:
                return builder.ok("Command executed successfully.")
            else:
                return builder.error(f"Command failed with exit code: {exitcode}.")
        except TimeoutError:
            return builder.error(f"Command killed by timeout ({params.timeout}s)")

    async def _run_shell_command(self, command: str, stdout_cb, stderr_cb, timeout: int) -> int:
        # 启动进程
        process = await kaos.exec(*self._shell_args(command), env=get_clean_env())

        # 异步读取 stdout 和 stderr
        async def _read_stream(stream: AsyncReadable, cb):
            while True:
                line = await stream.readline()
                if line:
                    cb(line)  # 每读一行就调用回调
                else:
                    break

        # 并发读取两个流
        try:
            await asyncio.wait_for(
                asyncio.gather(
                    _read_stream(process.stdout, stdout_cb),
                    _read_stream(process.stderr, stderr_cb),
                ),
                timeout,
            )
            return await process.wait()
        except TimeoutError:
            await process.kill()
            raise
```

### 核心概念

1. **Approval 机制** (用户批准):
   - Shell 工具执行命令前需要用户批准
   - `self._approval.request()` 会通过 Wire 协议发送 `ApprovalRequest` 给 UI
   - UI 显示批准对话框，等待用户确认
   - 如果用户拒绝，抛出 `ToolRejectedError`

2. **ToolResultBuilder** (结果构建器):
   - 支持流式输出 (`builder.write()`)
   - 每次 `write()` 都会通过 Wire 协议发送 `StepUpdated` 消息给 UI
   - 用户可以实时看到命令的输出 (类似终端)

3. **异步进程管理**:
   - 使用 `kaos.exec()` 启动进程 (支持本地和 SSH)
   - 并发读取 stdout 和 stderr (`asyncio.gather`)
   - 超时处理 (`asyncio.wait_for` + `process.kill`)

4. **回调函数** (流式处理):
   - `stdout_cb` 和 `stderr_cb` 在每读到一行时被调用
   - 回调函数负责将输出写入 `builder`
   - 这种设计避免了一次性加载所有输出到内存

### 调用流程

```
LLM 决定执行命令 → kosong.step() 触发
  ↓
KimiToolset.handle() 解析参数
  ↓
Shell.__call__(params=Params(command="ls -la", timeout=60))
  ↓
执行过程:
  1. 验证命令
  2. 发送 ApprovalRequest → Wire → UI → 用户确认
  3. 启动进程 (kaos.exec)
  4. 并发读取 stdout/stderr
  5. 每读一行就调用回调 → builder.write() → StepUpdated → UI
  6. 等待进程结束，返回 exit code
  ↓
返回 builder.ok("Command executed successfully.")
```

### 实际效果

- **LLM 的工具调用**:
  ```json
  {
    "name": "Shell",
    "arguments": {
      "command": "ls -la",
      "timeout": 60
    }
  }
  ```

- **用户批准对话框** (UI 显示):
  ```
  ┌─────────────────────────────────────┐
  │ Shell wants to run command          │
  │                                     │
  │ $ ls -la                            │
  │                                     │
  │ [Approve] [Reject]                  │
  └─────────────────────────────────────┘
  ```

- **流式输出** (实时显示):
  ```
  total 48
  drwxr-xr-x  12 user  staff   384 Mar  8 10:00 .
  drwxr-xr-x   6 user  staff   192 Mar  7 09:00 ..
  -rw-r--r--   1 user  staff  1024 Mar  8 09:30 main.py
  ...
  ```

- **最终结果**:
  ```json
  {
    "tool_call_id": "call_789",
    "return_value": {
      "output": "total 48\ndrwxr-xr-x  12 user  staff   384...",
      "message": "Command executed successfully."
    }
  }
  ```

---

## 工具设计的核心模式

### 1. 参数定义 (Pydantic)

```python
class Params(BaseModel):
    # 必需参数
    input_file: str = Field(description="...")

    # 可选参数 (带默认值)
    output_format: str = Field(description="...", default="json")

    # 参数验证
    timeout: int = Field(description="...", ge=1, le=300)

    # 枚举类型
    mode: Literal["fast", "slow"] = Field(description="...", default="fast")
```

### 2. 依赖注入

```python
class MyTool(CallableTool2[Params]):
    def __init__(self, runtime: Runtime, approval: Approval, config: Config):
        super().__init__(description=...)
        # 保存依赖供 __call__ 使用
        self._runtime = runtime
        self._approval = approval
        self._config = config
```

**`KimiToolset` 如何注入依赖?**

```python
# src/kimi_cli/soul/toolset.py
class KimiToolset:
    def __init__(self, tools: list[type[CallableTool2]], dependencies: dict):
        self._dependencies = dependencies  # 如 {"runtime": Runtime(), "approval": Approval()}
        self._tool_instances = {}

        for tool_cls in tools:
            # 检查工具的 __init__ 需要哪些参数
            sig = inspect.signature(tool_cls.__init__)
            kwargs = {}
            for param_name in sig.parameters:
                if param_name in self._dependencies:
                    kwargs[param_name] = self._dependencies[param_name]

            # 创建工具实例
            self._tool_instances[tool_cls.name] = tool_cls(**kwargs)
```

### 3. 错误处理

```python
async def __call__(self, params: Params) -> ToolReturnValue:
    # 方式 1: 返回 ToolError (推荐)
    if not params.path:
        return ToolError(message="Path cannot be empty.", brief="Empty path")

    # 方式 2: 捕获异常
    try:
        result = await risky_operation()
        return ToolOk(output=result, message="Success")
    except Exception as e:
        return ToolError(message=f"Failed: {e}", brief="Operation failed")
```

### 4. 流式输出

```python
async def __call__(self, params: Params) -> ToolReturnValue:
    builder = ToolResultBuilder()

    # 流式写入
    for i in range(100):
        result = await compute_step(i)
        builder.write(f"Step {i}: {result}\n")  # 实时发送给 UI

    return builder.ok("All steps completed")
```

### 5. 用户批准

```python
async def __call__(self, params: Params) -> ToolReturnValue:
    # 危险操作前请求批准
    if not await self._approval.request(
        self.name,
        "delete file",
        f"Delete `{params.path}`",
    ):
        return ToolRejectedError()

    # 执行实际操作
    await delete_file(params.path)
    return ToolOk(message="File deleted")
```

---

## 工具执行的完整生命周期

```
1. LLM 生成工具调用
   ↓
2. kosong.step() 触发 on_tool_call
   ↓
3. KimiToolset.handle(tool_call)
   ├─ 查找工具实例 (根据 tool_call.name)
   ├─ 解析参数 (JSON → Pydantic)
   ├─ Pydantic 验证参数
   └─ 创建异步任务: tool.__call__(params)
   ↓
4. tool.__call__(params) 执行
   ├─ 参数验证
   ├─ 用户批准 (如果需要)
   ├─ 执行实际操作
   ├─ 流式输出 (如果需要)
   └─ 返回 ToolOk 或 ToolError
   ↓
5. 异步任务完成，返回 ToolResult
   ↓
6. kimisoul._step() 收集所有工具结果
   ↓
7. 工具结果追加到 Context
   ↓
8. 下一次 LLM 调用会看到工具结果
```

---

## 总结

**工具的本质**:
- 工具是 Agent 的"手"和"眼"，让 Agent 可以与外界交互
- 每个工具都是一个异步函数，接收参数，返回结果
- 工具的设计遵循"声明式参数 + 命令式执行"的模式

**三种工具复杂度**:
1. **Think**: 纯粹的记录工具，无副作用
2. **ReadFile**: 典型的 I/O 工具，有安全检查和错误处理
3. **Shell**: 复杂工具，涉及用户批准、流式输出和进程管理

**关键设计原则**:
1. **参数验证优先**: 使用 Pydantic 在执行前验证参数
2. **错误不抛异常**: 返回 `ToolError` 而不是抛出异常
3. **安全第一**: 危险操作需要用户批准
4. **流式优于批量**: 大输出使用 `ToolResultBuilder` 流式发送
5. **异步无阻塞**: 所有 I/O 操作都是异步的

**依赖注入的优势**:
- 工具不需要知道如何获取依赖 (如 `Runtime`, `Approval`)
- `KimiToolset` 负责管理依赖的生命周期
- 方便测试 (可以注入 mock 对象)

这就是 Kimi CLI 工具系统的核心设计!每个工具都是一个独立的模块，通过统一的接口与 Agent 交互。

---

**状态**: ✅ Day 1 第 3 步完成（45 分钟）
**关键收获**: 深入理解了工具的设计模式，掌握了 Think/ReadFile/Shell 三种典型工具的实现，学会了依赖注入、流式输出、用户批准等高级技巧
**下一步**: 继续第 4 步 - 运行项目体验实际效果

---

## 📋 Day 1 - 第 3.1 步：Think 工具逐行解析 ✅

> 文件：`src/kimi_cli/tools/think/__init__.py` (22 行)

这是最简单的工具实现，非常适合深入理解工具系统的每一个细节。

---

### 完整代码

```python
# src/kimi_cli/tools/think/__init__.py
     1│ from pathlib import Path
     2│ from typing import override
     3│
     4│ from kosong.tooling import CallableTool2, ToolOk, ToolReturnValue
     5│ from pydantic import BaseModel, Field
     6│
     7│ from kimi_cli.tools.utils import load_desc
     8│
     9│
    10│ class Params(BaseModel):
    11│     thought: str = Field(description=("A thought to think about."))
    12│
    13│
    14│ class Think(CallableTool2[Params]):
    15│     name: str = "Think"
    16│     description: str = load_desc(Path(__file__).parent / "think.md", {})
    17│     params: type[Params] = Params
    18│
    19│     @override
    20│     async def __call__(self, params: Params) -> ToolReturnValue:
    21│         return ToolOk(output="", message="Thought logged")
```

---

### 第 1-2 行：标准库导入

```python
from pathlib import Path
from typing import override
```

- **`Path`**: 用于处理文件路径，这里用来定位工具描述文件 `think.md`
- **`override`**: Python 3.12+ 的类型提示装饰器，明确表示 `__call__` 是重写父类方法
  - 提供更好的 IDE 支持和类型检查
  - 如果父类方法签名改变，会在类型检查时报错

---

### 第 4-5 行：Kosong 框架导入

```python
from kosong.tooling import CallableTool2, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field
```

**Kosong 工具系统的三大核心类型**:

1. **`CallableTool2[Params]`**: 泛型基类
   - 所有工具都继承自它
   - 泛型参数 `Params` 指定参数类型
   - 自动将 Pydantic 模型转换为 JSON Schema 发送给 LLM

2. **`ToolReturnValue`**: 工具返回值的统一接口
   ```python
   class ToolReturnValue(BaseModel):
       is_error: bool              # 是否是错误
       output: str | list[ContentPart]  # 给 LLM 看的输出
       message: str                # 给 LLM 看的解释性消息
       display: list[DisplayBlock] # 给用户看的显示块
       extras: dict | None         # 额外的调试信息
   ```

3. **`ToolOk`**: `ToolReturnValue` 的成功子类
   ```python
   class ToolOk(ToolReturnValue):
       def __init__(self, *, output: str, message: str = "", brief: str = ""):
           super().__init__(
               is_error=False,  # 自动设置为 False
               output=output,
               message=message,
               display=[BriefDisplayBlock(text=brief)] if brief else [],
           )
   ```

**Pydantic**:
- **`BaseModel`**: 所有参数类的基类，提供数据验证和序列化
- **`Field`**: 字段描述器，支持：
  - `description`: 描述字段用途（发送给 LLM）
  - `default`: 默认值
  - `ge`/`le`: 数值范围验证
  - `pattern`: 正则验证
  - `examples`: 示例值

---

### 第 7 行：工具工具函数导入

```python
from kimi_cli.tools.utils import load_desc
```

**`load_desc()` 函数**: 加载工具描述文件并通过 Jinja2 渲染

```python
def load_desc(path: Path, context: dict[str, object] | None = None) -> str:
    """Load a tool description from a file, rendered via Jinja2."""
    description = path.read_text(encoding="utf-8")
    env = Environment(
        variable_start_string="${",  # 使用 ${...} 而非 {{ }}
        variable_end_string="}",
        undefined=_KeepPlaceholderUndefined,  # 未定义变量保留原样
    )
    template = env.from_string(description)
    return template.render(context or {})
```

**为什么用 Jinja2?**
- 支持模板变量（如 `${MAX_LINES}`）
- 可以根据运行时配置动态生成描述
- 例如 ReadFile 工具的描述中包含 `${MAX_LINES}` 变量

**实际效果**:
```python
# think.md 内容
"Use the tool to think about something. It will not obtain new information..."

# load_desc() 返回
"Use the tool to think about something. It will not obtain new information..."
```

---

### 第 10-11 行：参数定义

```python
class Params(BaseModel):
    thought: str = Field(description=("A thought to think about."))
```

**核心概念**:

1. **Pydantic 模型**:
   - 继承自 `BaseModel`
   - 自动验证参数类型
   - 自动生成 JSON Schema

2. **`Field` 的作用**:
   - `description`: 告诉 LLM 这个参数是做什么的
   - LLM 会根据 description 决定如何填写参数

3. **自动生成的 JSON Schema**:
   ```python
   # CallableTool2.__init__() 内部调用
   self.params.model_json_schema(schema_generator=_GenerateJsonSchemaNoTitles)
   ```

   生成结果:
   ```json
   {
     "type": "object",
     "properties": {
       "thought": {
         "type": "string",
         "description": "A thought to think about."
       }
     },
     "required": ["thought"]
   }
   ```

4. **LLM 看到的完整工具定义**:
   ```json
   {
     "name": "Think",
     "description": "Use the tool to think about something...",
     "parameters": {
       "type": "object",
       "properties": {
         "thought": {"type": "string", "description": "A thought to think about."}
       },
       "required": ["thought"]
     }
   }
   ```

---

### 第 14-17 行：工具类定义

```python
class Think(CallableTool2[Params]):
    name: str = "Think"
    description: str = load_desc(Path(__file__).parent / "think.md", {})
    params: type[Params] = Params
```

**逐行解析**:

#### 第 14 行：泛型继承

```python
class Think(CallableTool2[Params]):
```

- **泛型语法 `[Params]`**: 告诉 `CallableTool2` 参数类型
- 类型检查器（pyright）会验证 `__call__` 的参数类型
- `CallableTool2.__init__()` 会自动提取 `Params` 并生成 JSON Schema

#### 第 15 行：工具名称

```python
name: str = "Think"
```

- **必需字段**: 如果不提供会抛出 `ValueError`
- **用途**:
  - LLM 通过这个名字调用工具
  - `KimiToolset` 通过这个名字查找工具实例
  - Wire 协议中的工具调用事件也会携带这个名字

#### 第 16 行：工具描述

```python
description: str = load_desc(Path(__file__).parent / "think.md", {})
```

- **`Path(__file__).parent`**: 获取当前文件所在目录
  - `__file__`: `/Users/.../kimi_cli/tools/think/__init__.py`
  - `Path(__file__).parent`: `/Users/.../kimi_cli/tools/think/`
  - 最终路径: `/Users/.../kimi_cli/tools/think/think.md`

- **`load_desc(..., {})`**: 第二个参数是 Jinja2 上下文
  - Think 工具没有模板变量，所以传空字典
  - 其他工具可能有变量，如 `{"MAX_LINES": 1000}`

- **`think.md` 内容**:
  ```markdown
  Use the tool to think about something. It will not obtain new information or
  change the database, but just append the thought to the log. Use it when
  complex reasoning or some cache memory is needed.
  ```

- **用途**: 告诉 LLM 什么时候使用这个工具
  - "not obtain new information" → 不适合获取数据
  - "complex reasoning" → 适合推理过程
  - "cache memory" → 适合临时记录

#### 第 17 行：参数类型声明

```python
params: type[Params] = Params
```

- **为什么要声明?**
  - `CallableTool2.__init__()` 会检查这个字段
  - 用于生成 JSON Schema
  - 用于 Pydantic 验证

- **`type[Params]` vs `Params`**:
  - `type[Params]`: 类型是"Params 类本身"（不是实例）
  - 类似于 Java 的 `Class<Params>`

---

### 第 19-21 行：工具执行方法

```python
@override
async def __call__(self, params: Params) -> ToolReturnValue:
    return ToolOk(output="", message="Thought logged")
```

**逐行解析**:

#### 第 19 行：`@override` 装饰器

```python
@override
```

- Python 3.12+ 的新特性
- 明确表示这是重写父类的方法
- 如果父类没有这个方法，类型检查器会报错
- 提高代码可维护性

#### 第 20 行：方法签名

```python
async def __call__(self, params: Params) -> ToolReturnValue:
```

- **`async def`**: 异步方法
  - 所有工具都是异步的
  - 支持 I/O 操作（文件、网络、进程）
  - 不会阻塞 Agent 循环

- **`__call__`**: 让实例可以像函数一样调用
  ```python
  tool = Think()
  result = await tool(params)  # 等价于 tool.__call__(params)
  ```

- **`params: Params`**: 已验证的参数对象
  - `CallableTool2.call()` 已经用 Pydantic 验证过
  - 保证类型安全，不需要再检查

- **`-> ToolReturnValue`**: 返回类型
  - 必须是 `ToolReturnValue` 或其子类
  - 如果返回其他类型，会被包装成 `ToolError`

#### 第 21 行：返回结果

```python
return ToolOk(output="", message="Thought logged")
```

- **`ToolOk`**: 表示成功执行
  - `is_error=False` (自动设置)
  - `output=""`: 给 LLM 看的输出（空字符串）
  - `message="Thought logged"`: 给 LLM 看的消息

- **为什么 `output=""` ?**
  - Think 工具不产生实际输出
  - 只是记录思考过程（日志中可见）
  - LLM 看到空输出，知道这只是一个记录操作

- **LLM 看到的工具结果**:
  ```json
  {
    "role": "tool",
    "tool_call_id": "call_123",
    "content": [
      {
        "type": "text",
        "text": ""  // output
      }
    ]
  }
  ```

  以及一个隐含的消息提示:
  ```
  Thought logged
  ```

---

## 工具的完整调用链

### 1. LLM 决定调用工具

```json
{
  "role": "assistant",
  "content": "让我先思考一下这个问题...",
  "tool_calls": [
    {
      "id": "call_abc123",
      "name": "Think",
      "arguments": {"thought": "我需要先分析用户的需求"}
    }
  ]
}
```

### 2. `kosong.step()` 触发 `on_tool_call`

```python
# packages/kosong/src/kosong/__init__.py
async def on_tool_call(tool_call: ToolCall):
    tool_calls.append(tool_call)
    result = toolset.handle(tool_call)  # 启动工具执行
    if isinstance(result, ToolResult):
        future = ToolResultFuture()
        future.set_result(result)
        tool_result_futures[tool_call.id] = future
    else:
        tool_result_futures[tool_call.id] = result
```

### 3. `KimiToolset.handle()` 解析并启动工具

```python
# src/kimi_cli/soul/toolset.py
def handle(self, tool_call: ToolCall) -> HandleResult:
    # 1. 查找工具实例
    tool = self._tool_instances.get(tool_call.name)  # 获取 Think 实例

    # 2. 创建异步任务
    async def _call():
        try:
            ret = await tool.call(tool_call.arguments)  # 调用 Think.call()
            return ToolResult(tool_call_id=tool_call.id, return_value=ret)
        except Exception as e:
            return ToolResult(
                tool_call_id=tool_call.id,
                return_value=ToolRuntimeError(str(e))
            )

    return asyncio.create_task(_call())  # 立即返回 Task
```

### 4. `CallableTool2.call()` 验证参数

```python
# packages/kosong/src/kosong/tooling/__init__.py
async def call(self, arguments: JsonType) -> ToolReturnValue:
    try:
        # Pydantic 验证参数
        params = self.params.model_validate(arguments)
        # arguments: {"thought": "我需要先分析用户的需求"}
        # params: Params(thought="我需要先分析用户的需求")
    except pydantic.ValidationError as e:
        return ToolValidateError(str(e))

    # 调用工具的 __call__ 方法
    ret = await self.__call__(params)

    if not isinstance(ret, ToolReturnValue):
        ret = ToolError(message=f"Invalid return type: {type(ret)}")

    return ret
```

### 5. `Think.__call__()` 执行

```python
# src/kimi_cli/tools/think/__init__.py
async def __call__(self, params: Params) -> ToolReturnValue:
    # params.thought: "我需要先分析用户的需求"
    # 不做任何操作，直接返回成功
    return ToolOk(output="", message="Thought logged")
```

### 6. 结果返回给 `_step()`

```python
# src/kimi_cli/soul/kimisoul.py
async def _step(self) -> StepOutcome | None:
    result = await kosong.step(...)

    # 等待所有工具完成
    results = await result.tool_results()
    # results: [ToolResult(
    #   tool_call_id="call_abc123",
    #   return_value=ToolOk(output="", message="Thought logged")
    # )]

    # 将工具结果转换为 Message
    tool_messages = [
        Message(
            role="tool",
            tool_call_id=r.tool_call_id,
            content=r.return_value.output  # ""
        )
        for r in results
    ]

    # 追加到上下文
    await self._context.append_message(tool_messages)
```

### 7. 下一轮 LLM 看到工具结果

```json
{
  "role": "tool",
  "tool_call_id": "call_abc123",
  "content": ""
}
```

LLM 会知道：
- Think 工具已经执行完毕
- 没有产生输出（说明只是记录）
- 可以继续推理下一步

---

## 核心设计原则解析

### 1. 为什么继承 `CallableTool2[Params]`?

**优势**:
- ✅ **类型安全**: `__call__` 的参数类型由泛型保证
- ✅ **自动验证**: Pydantic 自动验证参数
- ✅ **自动转换**: 自动生成 JSON Schema 发送给 LLM
- ✅ **错误处理**: 验证失败自动返回 `ToolValidateError`

**对比旧版 `CallableTool`**:
```python
# 旧版（不推荐）
class OldTool(CallableTool):
    async def __call__(self, *args, **kwargs) -> ToolReturnValue:
        thought = kwargs.get("thought")  # 需要手动提取
        if not thought or not isinstance(thought, str):  # 需要手动验证
            return ToolError(...)
        ...

# 新版（推荐）
class NewTool(CallableTool2[Params]):
    async def __call__(self, params: Params) -> ToolReturnValue:
        thought = params.thought  # 类型安全，自动补全
        ...
```

### 2. 为什么用 `ToolOk` 而不是直接返回字符串?

**统一接口的优势**:
- ✅ **双重输出**: `output` 给 LLM，`display` 给用户
- ✅ **错误区分**: `is_error` 让 LLM 知道是否成功
- ✅ **额外信息**: `extras` 可以携带调试数据
- ✅ **Wire 协议**: 可以通过 Wire 发送给 UI

**实际例子**:
```python
# Shell 工具的输出
return builder.ok("Command executed successfully.")
# output: "total 48\ndrwxr-xr-x  12 user  staff   384..."  (给 LLM)
# display: [ShellDisplayBlock(...)]                      (给用户，带语法高亮)
# message: "Command executed successfully."              (给 LLM)
```

### 3. 为什么 Think 工具的 `output=""` ?

**设计哲学**:
- Think 工具是"纯思考"，不产生数据
- 类似于 `console.log()` 或 `logger.debug()`
- 帮助 LLM 组织推理过程，但不改变上下文

**实际使用场景**:
```
用户: "帮我分析这个 bug"

LLM: (调用 Think)
  thought: "首先我需要读取相关文件，然后分析堆栈信息，最后定位根因"

LLM: (调用 ReadFile)
  path: "error.log"

LLM: (调用 Think)
  thought: "从日志看，是空指针异常，可能是配置未初始化"

LLM: "我分析了日志，发现是配置文件中缺少 xxx 字段导致的..."
```

### 4. 为什么用 `load_desc()` 而不是直接写字符串?

**优势**:
- ✅ **分离关注点**: 代码 vs 文档
- ✅ **多语言支持**: 可以根据配置加载不同语言的描述
- ✅ **动态参数**: 支持 Jinja2 变量（如 `${MAX_LINES}`）
- ✅ **易于维护**: 修改描述不需要改代码

**实际例子**:
```python
# ReadFile 的 read.md
"Read a file from the working directory. Max ${MAX_LINES} lines allowed."

# load_desc()
description = load_desc(
    Path(__file__).parent / "read.md",
    {"MAX_LINES": 1000}
)
# 结果: "Read a file from the working directory. Max 1000 lines allowed."
```

---

## 总结：Think 工具的设计精髓

### 最小化设计
- 只有 22 行代码
- 0 个依赖注入
- 0 个副作用
- 展示了工具系统的核心框架

### 关键技术点
1. **Pydantic 验证**: 参数类型安全
2. **泛型继承**: 编译时类型检查
3. **异步执行**: 不阻塞 Agent 循环
4. **统一返回值**: `ToolReturnValue` 接口
5. **模板描述**: Jinja2 动态生成

### 可扩展性
- 想添加参数? 修改 `Params` 类
- 想添加依赖? 添加 `__init__` 参数
- 想添加逻辑? 修改 `__call__` 方法
- 想修改描述? 编辑 `think.md` 文件

### 为什么 Think 是最好的学习起点?
1. **简单**: 无依赖、无副作用、无复杂逻辑
2. **完整**: 展示了工具系统的所有核心概念
3. **实用**: 实际项目中频繁使用
4. **可测试**: 易于编写单元测试

---

**状态**: ✅ Day 1 第 3.1 步完成（30 分钟）
**关键收获**: 逐行理解了 Think 工具的实现，掌握了 CallableTool2、Pydantic、ToolReturnValue 等核心概念，理解了从 LLM 调用到工具执行的完整链路
**下一步**: 继续第 4 步 - 运行项目体验实际效果

---

## 📋 Day 1 - 第 4 步：运行 Kimi CLI 体验功能 🚀

> 目标：配置并运行 Kimi CLI，体验基本交互、工具调用和 Approval 机制

---

## 环境检查

```bash
# 1. 确认工作目录
cd /Users/thosor/Desktop/kimi-cli
pwd
# 输出: /Users/thosor/Desktop/kimi-cli

# 2. 检查版本
uv run kimi info
# 输出:
# kimi-cli version: 1.17.0
# agent spec versions: 1
# wire protocol: 1.3
# python version: 3.14.3

# 3. 查看帮助
uv run kimi --help
```

---

## 配置方式（选择其一）

### 方式 1: 交互式配置 (推荐 - 最简单)

```bash
# 运行 Kimi CLI
uv run kimi

# 在 Shell 中执行配置命令
/login
# 或
/setup

# 按照向导完成配置:
# 1. 选择 API 平台
#    - Kimi Code (推荐，支持搜索和抓取)
#    - Moonshot AI 开放平台 (moonshot.cn - 中国区)
#    - Moonshot AI Open Platform (moonshot.ai - 全球区)
#
# 2. 输入 API 密钥
#    - 如: sk-xxxxxxxxxxxxxxxxxx
#
# 3. 选择模型
#    - kimi-for-coding (推荐)
#    - kimi-k2-thinking-turbo
#    - 等

# 配置会自动保存到 ~/.kimi/config.toml
```

### 方式 2: 环境变量 (临时测试)

```bash
# 使用 Kimi API
export KIMI_API_KEY="sk-your-api-key"
export KIMI_MODEL_NAME="kimi-for-coding"
uv run kimi

# 或使用 OpenAI API
export OPENAI_API_KEY="sk-your-openai-key"
export OPENAI_BASE_URL="https://api.openai.com/v1"
uv run kimi --model gpt-4
```

### 方式 3: 手动编辑配置文件

```bash
# 创建配置目录
mkdir -p ~/.kimi

# 创建配置文件
cat > ~/.kimi/config.toml << 'EOF'
default_model = "kimi-for-coding"

[providers.kimi-for-coding]
type = "kimi"
base_url = "https://api.kimi.com/coding/v1"
api_key = "sk-your-api-key"

[models.kimi-for-coding]
provider = "kimi-for-coding"
model = "kimi-for-coding"
max_context_size = 262144

[loop_control]
max_steps_per_turn = 100
max_retries_per_step = 3
max_ralph_iterations = 0
EOF

# 运行
uv run kimi
```

---

## Shell 模式 - 基本命令

启动 Kimi CLI 后，你会进入 Shell 模式（交互式终端界面）。以下是常用命令：

### 信息查询命令

```bash
# 查看所有可用命令
/help

# 查看当前模型信息
/model

# 查看版本信息
/version

# 查看会话信息
/session

# 查看可用工具列表
/tools
```

### 会话管理命令

```bash
# 查看会话列表
/sessions

# 切换到指定会话
/session <session-id>

# 清空当前会话
/clear

# 保存当前会话
/save

# 重命名会话
/rename <new-name>
```

### 配置命令

```bash
# 登录/配置 API
/login
# 或
/setup

# 退出登录
/logout

# 切换模型
/model
# 然后从列表中选择

# 开启/关闭 YOLO 模式（自动批准）
/yolo on
/yolo off
```

### Shell 模式切换

```bash
# 按 Ctrl-X 进入 Shell 命令模式
# 在这个模式下，你可以直接执行 shell 命令

# 例如:
ls -la
pwd
cat file.txt

# 再次按 Ctrl-X 返回 Agent 对话模式
```

### 其他快捷键

```bash
# Ctrl-D: 退出 Kimi CLI
# Ctrl-C: 中断当前操作
# Ctrl-V: 粘贴图片（如果模型支持）
# Ctrl-E: 打开外部编辑器编辑输入
```

---

## 体验流程

### 1. 启动并配置

```bash
# 启动
cd /Users/thosor/Desktop/kimi-cli
uv run kimi

# 如果是第一次运行，执行
/login

# 按照提示完成配置
```

### 2. 基本对话测试

```bash
# 简单对话
你好，请介绍一下你自己

# 观察:
# - Agent 的响应过程
# - 是否有思考过程 (Thinking)
# - 响应时间
```

### 3. 工具调用测试

```bash
# 测试文件读取工具
请读取当前目录的 README.md 文件

# 观察:
# 1. Agent 决定调用 ReadFile 工具
# 2. 显示工具调用参数
#    Tool Call: ReadFile
#    {
#      "path": "README.md",
#      "line_offset": 1,
#      "n_lines": 100
#    }
# 3. 显示文件内容（带行号）
# 4. Agent 根据内容给出总结
```

### 4. Approval 机制测试

```bash
# 测试 Shell 工具（需要用户批准）
请列出当前目录的文件

# 观察批准流程:
# 1. Agent 决定调用 Shell 工具
# 2. 显示批准对话框:
#    ┌─────────────────────────────────────┐
#    │ Shell wants to run command          │
#    │                                     │
#    │ $ ls -la                            │
#    │                                     │
#    │ [y] Approve  [n] Reject             │
#    │ [e] Edit     [a] Auto-approve       │
#    └─────────────────────────────────────┘
#
# 3. 按 'y' 批准
# 4. 看到实时的命令输出
# 5. Agent 根据输出给出分析
```

### 5. 多步推理测试

```bash
# 复杂任务测试
请帮我分析这个项目的代码结构，重点关注 tools 目录

# 观察多步执行:
# Step 1: Agent 调用 Think 工具
#   thought: "我需要先列出 tools 目录的结构"
#
# Step 2: Agent 调用 Shell 工具
#   command: "find src/kimi_cli/tools -type f -name '*.py' | head -20"
#   (需要批准)
#
# Step 3: Agent 调用 ReadFile 工具
#   读取几个关键文件
#
# Step 4: Agent 调用 Think 工具
#   thought: "从代码结构看，工具系统采用了..."
#
# Step 5: Agent 返回最终分析结果
```

### 6. Think 工具测试

```bash
# 让 Agent 使用 Think 工具组织思路
请解释一下 Python 的装饰器是如何工作的，要详细推理

# 观察 Think 工具的使用:
# - Agent 会多次调用 Think 工具记录推理步骤
# - 每次 Think 调用都会显示:
#   Tool Call: Think
#   {
#     "thought": "首先，装饰器本质上是一个函数..."
#   }
#   Tool Result: Thought logged
#
# - 最后给出经过深思熟虑的答案
```

---

## 关键观察点

### 1. Wire 协议的事件流

在 Shell UI 中，你会看到这些事件：

```
TurnBegin           # 对话开始
  ↓
StepBegin           # 推理步骤开始
  ↓
TextPart            # Agent 输出文本
  ↓
ToolCall            # 工具调用
  - 显示工具名称
  - 显示参数 JSON
  ↓
ApprovalRequest     # 请求用户批准 (Shell/危险操作)
  - 显示批准对话框
  - 等待用户响应
  ↓
ApprovalResponse    # 用户响应
  ↓
StepUpdated         # 工具执行中 (流式输出)
  - 实时显示命令输出
  ↓
ToolResult          # 工具执行完成
  - 显示结果摘要
  ↓
StepEnd             # 推理步骤结束
  ↓
TurnEnd             # 对话结束
```

### 2. Context 的增长

```bash
# 查看当前 Context 大小
/session

# 输出类似:
# Session: abc123
# Messages: 15
# Tokens: ~8000 / 262144
#
# 每次对话都会追加:
# - User 消息
# - Assistant 消息
# - Tool Call 消息
# - Tool Result 消息
```

### 3. Approval 的三种响应

```
y (Yes)    → 批准执行
n (No)     → 拒绝执行 (Agent 会收到 ToolRejectedError)
e (Edit)   → 编辑命令后执行
a (Auto)   → 本次会话自动批准所有命令 (YOLO 模式)
```

### 4. YOLO 模式

```bash
# 开启 YOLO 模式（自动批准所有操作）
/yolo on

# 或启动时指定
uv run kimi --yolo

# 或启动时指定
uv run kimi -y

# 现在所有工具调用都不需要批准

# 关闭 YOLO 模式
/yolo off
```

---

## 常见场景演示

### 场景 1: 代码分析

```bash
请分析 src/kimi_cli/tools/think/__init__.py 的实现原理

# Agent 执行流程:
# 1. ReadFile 读取文件
# 2. Think 分析代码结构
# 3. 返回详细解释
```

### 场景 2: 文件操作

```bash
请在当前目录创建一个 test.py 文件，内容是 Hello World

# Agent 执行流程:
# 1. Shell 工具: cat > test.py << 'EOF' ... (需要批准)
# 2. ReadFile 验证文件已创建
# 3. 返回确认消息
```

### 场景 3: 信息搜索（需要配置搜索服务）

```bash
搜索 Python asyncio 的最佳实践

# Agent 执行流程:
# 1. SearchWeb 工具搜索
# 2. FetchURL 抓取相关网页
# 3. 整理并返回总结
```

### 场景 4: 调试帮助

```bash
我的代码报错了: AttributeError: 'NoneType' object has no attribute 'split'
请帮我分析可能的原因

# Agent 执行流程:
# 1. Think: 分析错误类型
# 2. 询问代码位置
# 3. ReadFile 读取代码
# 4. Think: 定位问题
# 5. 给出修复建议
```

---

## 配置文件位置

```bash
# 配置文件
~/.kimi/config.toml

# 会话存储
~/.kimi/sessions/<work-dir-hash>/<session-id>/

# 日志文件
~/.kimi/logs/kimi.log

# MCP 配置
~/.kimi/mcp/

# 查看配置
cat ~/.kimi/config.toml

# 查看日志（调试时有用）
tail -f ~/.kimi/logs/kimi.log
```

---

## 故障排查

### 问题 1: "No LLM configured"

```bash
# 原因: 未配置 API
# 解决: 运行 /login 或设置环境变量
/login
```

### 问题 2: "API key invalid"

```bash
# 原因: API 密钥错误
# 解决: 检查配置文件或重新登录
cat ~/.kimi/config.toml
/login
```

### 问题 3: 工具调用失败

```bash
# 查看详细日志
uv run kimi --debug

# 日志位置
~/.kimi/logs/kimi.log
```

### 问题 4: 无法读取文件

```bash
# 原因: 文件在工作目录外
# 解决: 使用绝对路径或添加到工作空间
uv run kimi --work-dir /path/to/project
uv run kimi --add-dir /path/to/extra/dir
```

---

## 性能提示

### 1. 减少 Token 消耗

```bash
# 限制文件读取行数
请读取 README.md 的前 50 行

# 使用 grep 而非读取整个文件
请在 README.md 中搜索 "installation" 相关内容
```

### 2. 使用 Thinking 模式

```bash
# 对于复杂问题，开启 Thinking 模式
/model
# 选择支持 Thinking 的模型

# 或启动时指定
uv run kimi --thinking
```

### 3. 会话管理

```bash
# 定期清理长会话
/clear

# 或开启新会话
/session new
```

---

## 下一步实验

### 实验 1: 自定义工具

```bash
# 创建一个简单的自定义工具
# 参考 src/kimi_cli/tools/think/__init__.py
# 实现一个 "统计代码行数" 的工具
```

### 实验 2: 观察 Context

```bash
# 多次对话后，查看 session 文件
cat ~/.kimi/sessions/*/latest/context.jsonl

# 观察:
# - 消息格式
# - Tool Call 如何存储
# - Tool Result 如何存储
```

### 实验 3: 压缩机制

```bash
# 让 Agent 进行大量对话
# 观察 Context 压缩

# 查看日志
tail -f ~/.kimi/logs/kimi.log | grep -i compact
```

---

**状态**: ⏳ Day 1 第 4 步进行中
**关键收获**:
- 掌握了 Kimi CLI 的配置方式
- 理解了 Shell 模式的命令系统
- 学会了观察工具调用和 Approval 流程
- 了解了配置文件和会话存储结构

**下一步**:
1. 实际运行并体验以上场景
2. 观察 Wire 协议的事件流
3. 理解 Context 的增长和压缩
4. 准备 Day 2 的自定义工具开发

---

## 📋 Day 1 - 第 5 步：调试 Agent 运行流程 🐛

> 目标：通过调试器深入理解 Agent 的执行过程

---

## 调试方法汇总

### 方法 1: 命令行调试 (pdb/ipdb) ⭐ 推荐新手

```bash
# 运行带断点的调试脚本
cd /Users/thosor/Desktop/kimi-cli
uv run python examples/custom-kimi-soul/debug_with_breakpoints.py

# 或者简单版本
uv run python examples/custom-kimi-soul/debug_agent.py
```

**优点**:
- ✅ 无需配置,直接运行
- ✅ 在关键位置自动暂停
- ✅ 有详细的提示信息

**pdb 常用命令**:
```bash
n          # next - 执行下一行
s          # step - 进入函数内部
c          # continue - 继续到下一个断点
p 变量名    # print - 打印变量值
l          # list - 查看当前代码
q          # quit - 退出调试
```

---

### 方法 2: VS Code 图形化调试 ⭐ 推荐熟手

**步骤**:
1. 打开 VS Code
2. 按 `F5` 或点击调试图标
3. 选择 "🔍 Debug Agent with Breakpoints"
4. 在代码中点击行号添加断点

**优点**:
- ✅ 图形化界面,更直观
- ✅ 可以查看调用栈
- ✅ 鼠标悬停查看变量
- ✅ 支持条件断点

---

### 方法 3: 日志调试

在代码中添加日志:

```python
from loguru import logger

# 在关键位置添加日志
logger.debug(f"Step {step_no}: {len(result.tool_calls)} tool calls")
logger.info(f"Context: {self._context.token_count} tokens")
```

然后运行:
```bash
uv run kimi --debug

# 查看日志
tail -f ~/.kimi/logs/kimi.log
```

---

## 关键调试点

### 🎯 断点 1: Agent 入口 - `run()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:237`

**关键操作**:
```python
async def run(self, user_input: str | list[ContentPart]):
    # 🔴 在这里打断点,查看用户输入
    wire_send(TurnBegin(user_input=user_input))
    user_message = Message(role="user", content=user_input)
```

**查看内容**:
- `user_input` - 用户原始输入
- `user_message` - 包装后的消息对象

---

### 🎯 断点 2: Turn 准备 - `_turn()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:265`

**关键操作**:
```python
async def _turn(self, user_message: Message) -> TurnOutcome:
    # 🔴 检查 LLM 配置
    if self._runtime.llm is None:
        raise LLMNotSet()

    # 🔴 创建检查点
    await self._checkpoint()

    # 🔴 添加消息到上下文
    await self._context.append_message(user_message)
```

**查看内容**:
- `self._runtime.llm` - LLM 实例
- `self._context.messages` - 当前对话历史
- `self._context.token_count` - Token 数量

---

### 🎯 断点 3: Agent 循环 - `_agent_loop()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:357`

**关键操作**:
```python
async def _agent_loop(self) -> TurnOutcome:
    step_no = 0
    while step_no < max_steps:
        step_no += 1
        # 🔴 在这里打断点,观察循环
        step_outcome = await self._step()
```

**查看内容**:
- `step_no` - 当前步数
- `max_steps` - 最大步数限制
- `step_outcome` - 步骤结果

---

### 🎯 断点 4: 单步执行 - `_step()` 方法

**位置**: `src/kimi_cli/soul/kimisoul.py:478`

**关键操作**:
```python
async def _step(self) -> StepOutcome | None:
    # 🔴 调用 LLM
    result = await kosong.step(
        chat_provider=self._runtime.llm.chat_provider,
        messages=self._context.messages,
        toolset=self._agent.toolset,
    )

    # 🔴 等待工具执行
    results = await result.tool_results()
```

**查看内容**:
- `result.message` - LLM 返回的消息
- `result.tool_calls` - 工具调用列表
- `results` - 工具执行结果

---

### 🎯 断点 5: 工具调用 - `KimiToolset.handle()`

**位置**: `src/kimi_cli/soul/toolset.py:200`

**关键操作**:
```python
def handle(self, tool_call: ToolCall) -> HandleResult:
    # 🔴 查找工具实例
    tool = self._tool_instances.get(tool_call.name)

    # 🔴 创建异步任务
    async def _call():
        ret = await tool.call(tool_call.arguments)
        return ToolResult(...)
```

**查看内容**:
- `tool_call.name` - 工具名称
- `tool_call.arguments` - 工具参数
- `tool` - 工具实例

---

## 实用调试场景

### 场景 1: 查看 LLM 如何决定调用工具

```bash
# 1. 在 _step() 打断点
# 2. 执行到 kosong.step() 返回后
(Pdb) p len(result.tool_calls)
2  # LLM 决定调用 2 个工具

(Pdb) p [(tc.name, tc.arguments) for tc in result.tool_calls]
[('Think', {'thought': '我需要读取文件'}),
 ('ReadFile', {'path': 'README.md'})]
```

### 场景 2: 查看工具执行结果

```bash
# 1. 在 _step() 打断点
# 2. 执行到 tool_results() 返回后
(Pdb) p len(results)
2  # 2 个工具都执行完了

(Pdb) p results[0].return_value
ToolOk(output='', message='Thought logged')

(Pdb) p results[1].return_value
ToolOk(output='     1\t# Kimi CLI\n...', message='100 lines read')
```

### 场景 3: 查看 Context 增长

```bash
# 1. 在 _turn() 开始时
(Pdb) p len(self._context.messages)
1  # 只有系统消息

# 2. 添加用户消息后
(Pdb) n
(Pdb) p len(self._context.messages)
2  # 增加了用户消息

# 3. 执行一个 step 后
(Pdb) c  # 继续到下一个断点
(Pdb) p len(self._context.messages)
5  # assistant + 2个tool_call + 2个tool_result
```

---

## 调试文件说明

我已经为你创建了以下调试文件:

1. **`debug_agent.py`** - 简单的调试脚本
   - 显示 Agent 初始化过程
   - 执行一次对话
   - 查看结果

2. **`debug_with_breakpoints.py`** ⭐ 推荐
   - 在 4 个关键点自动暂停
   - 有详细的提示信息
   - 教你如何查看变量

3. **`DEBUG_GUIDE.md`** - 完整的调试指南
   - 所有断点位置
   - pdb 命令速查表
   - 常见问题排查

4. **`.vscode/launch.json`** - VS Code 调试配置
   - 3 个预定义的调试任务
   - 按 F5 直接启动

---

## 快速开始

### 命令行调试 (最快)

```bash
cd /Users/thosor/Desktop/kimi-cli
uv run python examples/custom-kimi-soul/debug_with_breakpoints.py
```

按提示操作:
1. 在断点 1 按 `c` 继续
2. 在断点 2 按 `p soul._agent.toolset.tools` 查看工具
3. 在断点 3 按 `s` 进入 `run()` 方法
4. 在 `_step()` 中按 `n` 单步执行

---

## 调试技巧

### 1. 查看完整对话历史

```python
(Pdb) for i, m in enumerate(soul._context.messages):
...     print(f"{i}. {m.role}: {str(m.content)[:50]}...")
```

### 2. 查看工具列表

```python
(Pdb) for t in soul._agent.toolset.tools:
...     print(f"  - {t.name}: {t.description[:50]}...")
```

### 3. 追踪工具调用

```python
(Pdb) b src/kimi_cli/soul/toolset.py:200
(Pdb) c
# 每次调用工具时都会暂停
```

### 4. 条件断点

```python
# 只在调用特定工具时暂停
import pdb
if tool_call.name == "Shell":
    pdb.set_trace()
```

---

## 常见问题

### Q1: 如何进入函数内部?

```bash
(Pdb) s  # step into
```

### Q2: 如何跳过循环?

```bash
(Pdb) unt 500  # until line 500
# 或
(Pdb) r  # return (执行到函数返回)
```

### Q3: 如何查看调用栈?

```bash
(Pdb) w  # where
(Pdb) bt  # backtrace
```

### Q4: 如何执行 Python 代码?

```bash
(Pdb) !print(soul._context.token_count)
(Pdb) !import json; print(json.dumps(tool_call.arguments, indent=2))
```

---

**状态**: ✅ Day 1 第 5 步完成（30 分钟）
**关键收获**:
- 掌握了 3 种调试方法 (pdb/VS Code/日志)
- 知道了 5 个关键断点位置
- 学会了查看 Context/Runtime/Agent 的数据结构
- 理解了从用户输入到工具调用的完整流程

**下一步**: 实际运行调试脚本,跟踪一次完整的对话过程

