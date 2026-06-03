# KimiCLI 源码分析（八）：run_soul() 并发编排器深度讲解

我来详细讲解 `run_soul` 函数。这是 KimiCLI 中**最核心的协调函数**。

让我先读取完整代码：

完美！现在我给你**深度讲解** `run_soul` 函数：

---

## 🎯 **run_soul 的核心职责**

```Plain
┌─────────────────────────────────────────────────────────────┐
│                      run_soul()                              │
│  协调 Soul 和 UI 的并发执行，通过 Wire 通信                 │
└─────────────────────────────────────────────────────────────┘
          ↓
    ┌─────────────────┬─────────────────┐
    ↓                 ↓                 ↓
Soul处理请求    UI显示消息      取消信号处理
```

**用一句话**：`run_soul` 是一个**并发编排器**，让 Soul（后端）和 UI（前端）同时运行，通过 Wire 通信。

---

## 📋 **函数签名详解**

```python
async def run_soul(
    soul: Soul,                              # ① 后端 Agent
    user_input: str | list[ContentPart],    # ② 用户输入
    ui_loop_fn: UILoopFn,                   # ③ UI 循环函数
    cancel_event: asyncio.Event,            # ④ 取消事件
    wire_file: WireFile | None = None,      # ⑤ 可选：Wire 文件后端
) -> None:
```

| 参数 | 类型 | 作用 |
| --- | --- | --- |
| `soul` | `Soul` (Protocol) | 实现 `Soul` 接口的对象（通常是 `KimiSoul`） |
| `user_input` | 字符串或内容块列表 | 用户的问题或指令 |
| `ui_loop_fn` | 异步函数 | 接收 `Wire` 对象，实现 UI 的事件循环 |
| `cancel_event` | `asyncio.Event` | 外部可以通过设置这个事件来中断执行 |
| `wire_file` | 可选 | 用于持久化 Wire 消息的文件后端 |

---

## 🔄 **执行流程 - 6个阶段**

### **阶段1️⃣：创建 Wire（第176-177行）**

```python
wire = Wire(file_backend=wire_file)           # ← 创建通信通道
wire_token = _current_wire.set(wire)          # ← 存入 ContextVar
```

**做了什么**：

- **Wire** = 通信桥梁，Soul 和 UI 通过它传递消息
- **ContextVar** = 线程/协程本地变量，存储当前 wire
- 当 Soul 调用 `wire_send()` 时，自动找到这个 wire
- 不需要显式传递 wire 对象

**可视化**：

```Plain
Soul 内部的任何地方
    ↓
调用 wire_send(msg)
    ↓
从 ContextVar 获取 wire
    ↓
wire.soul_side.send(msg)
    ↓
UI 通过 wire.ui_side.listen() 接收
```

---

### **阶段2️⃣：启动 UI 循环任务（第179-180行）**

```python
logger.debug("Starting UI loop with function: {ui_loop_fn}", ui_loop_fn=ui_loop_fn)
ui_task = asyncio.create_task(ui_loop_fn(wire))
```

**做了什么**：

- 把 UI 循环函数包装成一个 **asyncio Task**
- 立即启动执行（非阻塞）
- 在后台持续运行，等待来自 Soul 的消息

**在 debug_run_soul.py 中的对应代码**：

```python
async def mock_ui_loop(wire):
    print("[UI] UI loop started")
    async for msg in wire.ui_side.listen():  # ← 持续监听
        print(f"[UI] Received: {msg}")
```

---

### **阶段3️⃣：启动 Soul 任务（第182-183行）**

```python
logger.debug("Starting soul run")
soul_task = asyncio.create_task(soul.run(user_input))
```

**做了什么**：

- 把 Soul 的执行包装成一个 **asyncio Task**
- 立即启动，开始处理用户输入

**里面发生了什么**（简化）：

```python
# soul.run() 内部：
async def run(self, user_input):
    wire_send(TurnBegin(user_input=user_input))  # ← 告诉UI："开始了"
    
    # 核心逻辑
    while True:
        wire_send(StepBegin(n=step_no))          # ← "第X步开始"
        result = await kosong.step(...)          # ← 调用LLM
        wire_send(TextPart(text=result))         # ← "LLM回复"
        wire_send(ToolCall(...))                 # ← "要调用工具了"
        # ... 工具执行 ...
        wire_send(ToolResult(...))               # ← "工具结果"
        if should_stop:
            break
    
    wire_send(TurnEnd())                         # ← "结束了"
```

---

### **阶段4️⃣：监听取消事件（第185-189行）**

```python
cancel_event_task = asyncio.create_task(cancel_event.wait())
await asyncio.wait(
    [soul_task, cancel_event_task],
    return_when=asyncio.FIRST_COMPLETED,  # ← 关键！谁先完成就返回
)
```

**做了什么**：

- 创建3个并发任务：`soul_task`、`ui_task`、`cancel_event_task`
- **等待第一个完成**（可能是以下情况之一）：
1. ✅ `soul_task` 完成 → Soul 处理完请求
2. ⛔ `cancel_event` 被设置 → 用户取消
3. 💥 `soul_task` 出错 → 异常

**类比**：

```Plain
三个并发的进程在跑步：
Soul 进程 ——→ 完成！
UI 进程    → 还在运行
取消进程   → 等待信号

只要其中一个到达终点，就停止等待
```

---

### **阶段5️⃣：处理完成情况（第191-204行）**

#### **情况A：取消被触发**

```python
if cancel_event.is_set():
    logger.debug("Cancelling the run task")
    soul_task.cancel()  # ← 发送取消信号
    try:
        await soul_task  # ← 等待它关闭
    except asyncio.CancelledError:
        raise RunCancelled from None  # ← 抛出 RunCancelled 异常
```

**执行流程**：

```Plain
用户 Ctrl+C
    ↓
cancel_event.set()
    ↓
asyncio.wait() 返回
    ↓
if cancel_event.is_set(): ✅ 进这个分支
    ↓
soul_task.cancel()  ← 强制停止 Soul
    ↓
等待 Soul 清理资源
    ↓
raise RunCancelled  ← 告诉调用方"被取消了"
```

#### **情况B：Soul 自然完成**

```python
else:
    assert soul_task.done()  # ← 确保 Soul 已完成
    cancel_event_task.cancel()  # ← 停止监听取消事件
    with contextlib.suppress(asyncio.CancelledError):
        await cancel_event_task  # ← 等它真的停止
    soul_task.result()  # ← 获取结果，如果出错会抛异常
```

**执行流程**：

```Plain
Soul 完成 user_input 处理
    ↓
asyncio.wait() 返回
    ↓
else: ✅ 进这个分支
    ↓
stop_monitoring_cancel_event()
    ↓
get_result_or_raise_if_error()
```

---

### **阶段6️⃣：清理资源（第205-218行）**

```python
finally:  # ← 无论如何都会执行！
    logger.debug("Shutting down the UI loop")
    
    # ① 关闭 Wire（这会停止 UI 循环的 listen()）
    wire.shutdown()
    await wire.join()  # ← 等待 Wire 完全关闭
    
    try:
        # ② 等待 UI 任务完成（最多等0.5秒）
        await asyncio.wait_for(ui_task, timeout=0.5)
    except QueueShutDown:
        logger.debug("UI loop shut down")
        pass
    except TimeoutError:
        # UI 没有及时关闭
        logger.warning("UI loop timed out")
    finally:
        # ③ 恢复 ContextVar
        _current_wire.reset(wire_token)
```

**清理流程图**：

```Plain
wire.shutdown()
    ↓
UI 循环的 listen() 接收到 shutdown 信号
    ↓
async for msg in wire.ui_side.listen():  # ← 这里退出
    ...
    ↓
ui_task 完成
    ↓
_current_wire.reset(wire_token)  ← 恢复全局状态
    ↓
函数返回
```

---

## 🎨 **时间序列图**

```Plain
时间轴：
|
|  t=0    wire = Wire()
|         wire_token = set(wire)
|         ui_task = create_task(mock_ui_loop(wire))
|         soul_task = create_task(soul.run(input))
|         cancel_task = create_task(cancel_event.wait())
|
|  t=1    Soul: wire_send(TurnBegin(...))
|         UI: receive TurnBegin
|
|  t=2    Soul: wire_send(StepBegin(...))
|         UI: receive StepBegin
|
|  t=3    Soul: call LLM API
|         (可能需要几秒)
|
|  t=4    Soul: wire_send(TextPart(...))
|         UI: display response
|
|  t=5    Soul: wire_send(ToolCall(...))
|         UI: receive ToolCall
|
|  t=6    Soul: call tool
|
|  t=7    Soul: wire_send(ToolResult(...))
|         UI: receive ToolResult
|
|  t=8    Soul: wire_send(TurnEnd(...))
|         soul_task.done() = True
|         asyncio.wait() 返回
|
|  t=9    if soul_task.done():
|             ✅ 进 else 分支
|
|  t=10   wire.shutdown()
|         UI: listen() 接收到信号，循环结束
|
|  t=11   await wire.join()
|         await ui_task (最多等0.5秒)
|
|  t=12   _current_wire.reset(wire_token)
|         return
|
```

---

## 🔐 **关键设计细节**

### **1. ContextVar 的妙用**

```python
wire_token = _current_wire.set(wire)  # ← 每个协程有自己的 wire
```

**为什么这样设计**？

- Soul 内部有很多嵌套的异步函数、工具执行等
- 每个地方都需要访问 wire
- 如果每个函数都要显式传递 wire 参数，会很繁琐
- ContextVar 让我们在任何地方都能访问当前的 wire

```python
# Soul 内部任何深层函数都能这样做：
def wire_send(msg):
    wire = get_wire_or_none()  # ← 自动找到当前 wire
    assert wire is not None
    wire.soul_side.send(msg)
```

### **2. FIRST_COMPLETED 的妙用**

```python
await asyncio.wait(
    [soul_task, cancel_event_task],
    return_when=asyncio.FIRST_COMPLETED,  # ← 第一个完成就返回
)
```

**为什么**？

- 如果用 `FIRST_EXCEPTION`，没有异常但 UI 循环出错就无法处理
- 如果等待所有任务完成，UI 循环永远不会停止（在等待 Wire 消息）
- `FIRST_COMPLETED` 是最合适的：谁先完成就停止等待

### **3. finally 块保证清理**

```python
finally:
    wire.shutdown()  # ← 无论如何都要关闭 Wire
    ...
    _current_wire.reset(wire_token)  # ← 无论如何都要恢复状态
```

**即使发生异常也能安全关闭**：

```Plain
Soul 抛异常
    ↓
finally 块执行
    ↓
wire.shutdown()  # ← 即使异常也要关闭
    ↓
UI 循环停止
    ↓
异常继续传播给调用方
```

---

## 📊 **状态机总结**

```Plain
初始状态
    ↓
[创建 Wire + 启动任务]
    ↓
并发运行中
├─ Soul 处理请求
├─ UI 显示消息
└─ 监听取消信号
    ↓
[等待第一个完成]
    ↓
完成条件检查
├─ Soul 完成 → 正常路径
├─ 取消事件 → 取消路径
└─ 异常 → 异常路径
    ↓
[清理资源]
├─ 关闭 Wire
├─ 停止 UI 循环
└─ 恢复状态
    ↓
返回或抛异常
```

---

## 💡 **现实类比**

想象一个餐厅：

- **Soul** = 厨房（后端处理）
- **UI** = 前台侍应（显示进度）
- **Wire** = 通讯系统（厨房和前台沟通）

```Plain
客户点餐
    ↓
厨房开始做菜 (Soul)
前台记录订单 (UI)
它们通过铃声沟通 (Wire)
    ↓
厨房每做好一道菜就按铃声通知
前台立即把菜送给顾客
    ↓
所有菜都做好或客户取消
    ↓
厨房停止，前台打烊
    ↓
返回结果
```

---

## 🎯 **总结：run_soul 的本质**

```python
async def run_soul(...):
    """
    核心职责：
    1. 创建通信通道 (Wire)
    2. 并发运行 Soul 和 UI
    3. 监听用户取消信号
    4. 等待 Soul 完成或被取消
    5. 清理资源并返回
    """
```

**一句话**：`run_soul` 是一个**并发协调函数**，让后端（Soul）和前端（UI）同时运行、实时通信、优雅取消。

现在你理解了吗？有哪个细节需要我再深入讲解？

## 总结：ContextVar 的关键特性

| 特性 | 说明 |
| --- | --- |
| 继承 | 子协程创建时继承父协程的 ContextVar 值 |
| 隔离 | 每个协程有自己的快照，相互不影响 |
| 修改不传播 | 子协程修改 ContextVar 不影响父协程 |
| 持久性 | 即使父协程 reset，子协程的值不变 |
| 独立生命周期 | 每个协程的 ContextVar 值独立管理 |

## `run()` 函数详细讲解

```python
async def run(self, user_input: str | list[ContentPart]):
    # Refresh OAuth tokens on each turn to avoid idle-time expirations.
    await self._runtime.oauth.ensure_fresh(self._runtime)

    wire_send(TurnBegin(user_input=user_input))
    user_message = Message(role="user", content=user_input)
    text_input = user_message.extract_text(" ").strip()

    if command_call := parse_slash_command_call(text_input):
        command = self._find_slash_command(command_call.name)
        if command is None:
            wire_send(TextPart(text=f'Unknown slash command "/{command_call.name}".'))
        else:
            ret = command.func(self, command_call.args)
            if isinstance(ret, Awaitable):
                await ret
    elif self._loop_control.max_ralph_iterations != 0:
        runner = FlowRunner.ralph_loop(
            user_message,
            self._loop_control.max_ralph_iterations,
        )
        await runner.run(self, "")
    else:
        await self._turn(user_message)

    wire_send(TurnEnd())
```

这个函数是 **KimiSoul 处理一个完整用户输入的入口点**。它通过三层路由逻辑，将用户输入分发给不同的处理器。

### 1. OAuth 令牌刷新

```python
await self._runtime.oauth.ensure_fresh(self._runtime)
```

在每个 turn 开始时刷新 OAuth 令牌，防止长期空闲导致令牌过期。如果用户与 Kimi 对话间隔太长（比如 30 分钟没有交互），OAuth 令牌可能失效。这一行确保在执行任何操作前，令牌都是最新的，每次 `run()` 被调用时都会执行。

### 2. 发送 TurnBegin 事件

```python
wire_send(TurnBegin(user_input=user_input))
```

向 Wire（UI 线路）发送一个 `TurnBegin` 事件，标记新 turn 的开始。UI 前端（Shell UI 或 Web UI）通过 Wire 接收这个事件，用于更新 UI 状态（显示输入框失焦、禁用输入）、记录日志、显示"正在处理"的动画。用户输入可以是纯文本 `str` 或包含富文本的 `list[ContentPart]`（如 `TextPart`、`ImagePart`）。

### 3. 消息转换

```python
user_message = Message(role="user", content=user_input)
text_input = user_message.extract_text(" ").strip()
```

第一行将原始输入转换为 Kosong `Message` 对象，设置 `role="user"`，这个对象后续会被追加到 `Context`（对话历史）中。第二行从 `Message` 中提取纯文本——如果输入包含图片、代码等，`extract_text()` 会将它们转换为文本，`.strip()` 去除首尾空白。`text_input` 用于后续检查是否是斜杠命令。

### 4. 三层路由逻辑

这是整个函数的核心。根据用户输入的类型，分发到三个不同的处理器。

**第一层：斜杠命令（Slash Commands）**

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

触发条件是用户输入以 `/` 开头且能被解析为斜杠命令。`parse_slash_command_call` 使用赋值表达式（`:=`）解析输入，成功则返回包含 `name` 和 `args` 的 `SlashCommandCall` 对象。命令从 `_slash_command_map` 中查找，这个映射在 `__init__` 中由 `_build_slash_commands()` 构建，包含 Soul 级命令（`/help`、`/clear`）和 Skill 命令（`/skill:code-review`）。如果命令的返回值是 `Awaitable` 则 `await`，否则同步执行，实现了对同步和异步命令的统一处理。

**第二层：Flow 循环（Flow Runner）**

```python
elif self._loop_control.max_ralph_iterations != 0:
    runner = FlowRunner.ralph_loop(
        user_message,
        self._loop_control.max_ralph_iterations,
    )
    await runner.run(self, "")
```

触发条件是不是斜杠命令，且 `max_ralph_iterations != 0`（Flow 循环未被禁用）。Flow 是一种声明式工作流定义方式，包含多个节点（Node）和边（Edge），可实现复杂的决策树、分支逻辑、循环等。`ralph_loop` 是用于实现 Kimi 迭代决策逻辑的特殊 Flow，`max_ralph_iterations` 限制最大迭代次数防止无限循环。Flow 运行器内部会多次调用 `self._turn()` 或 `self._step()`，实现多步推理。

**第三层：标准 Turn（单步推理）**

```python
else:
    await self._turn(user_message)
```

当不是斜杠命令且未启用 Flow 循环时走这条路。`_turn()` 的执行步骤是：检查 LLM 是否已配置 → 检查输入内容类型是否被 LLM 支持 → 创建 checkpoint（上下文快照）→ 将用户消息追加到对话历史 → 进入 `_agent_loop()` 执行多步推理。

### 5. 发送 TurnEnd 事件

```python
wire_send(TurnEnd())
```

无论走哪条处理路径，最终都会向 Wire 发送 `TurnEnd` 事件，通知 UI 前端恢复输入框为可交互状态、记录完整的 turn 日志、隐藏加载动画。

---

### 执行流程图

```Plain
run(user_input)
    │
    ├─ [1] 刷新 OAuth 令牌
    ├─ [2] 发送 TurnBegin 事件
    ├─ [3] 将输入转换为 Message + 提取纯文本
    │
    ├─ [4] 路由分发
    │    ├─ 是斜杠命令?  ──YES──→ 查找并执行命令
    │    ├─ 启用 Flow?   ──YES──→ FlowRunner.ralph_loop → runner.run()
    │    └─ 否则                → _turn() → _agent_loop()
    │                                └─ LLM 生成 → 工具调用 → 追加历史 → 循环
    │
    └─ [5] 发送 TurnEnd 事件
```

---

### 关键特性一览

| 特性 | 说明 |
| --- | --- |
| 三层路由 | 支持斜杠命令、Flow 循环和标准推理三种处理方式 |
| Wire 事件 | 通过 `TurnBegin` 和 `TurnEnd` 与 UI 同步进度 |
| OAuth 刷新 | 每次 turn 前自动刷新令牌，防止过期 |
| 异步支持 | 所有操作都是异步的，不阻塞 UI 或其他并发任务 |
| 灵活分发 | 可配置斜杠命令、Flow 循环、LLM 能力，实现不同的 Agent 行为 |
| 可等待返回 | 斜杠命令执行结果可以是同步或异步，框架自动处理 |

## `/` 命令在整个项目中的处理流程

整个斜杠命令系统分为三层架构，从底层基础设施到上层分发，每一层职责明确。

### 第一层：基础设施 — `utils/slashcmd.py`

这是整个系统的通用基础，提供了三个核心组件。

`**SlashCommand**`：命令的数据结构，保存 `name`、`description`、`func` 和 `aliases`。

`**SlashCommandRegistry**`：命令注册表，通过 `@registry.command` 装饰器注册命令，支持别名。内部维护两个字典——`_commands` 只含主名称（用于列举），`_command_aliases` 把主名称和别名都映射到同一命令（用于查找）。

`**parse_slash_command_call()**`：解析用户输入，检查是否以 `/` 开头，再用正则匹配命令名，支持带 `:` 的复合名称（如 `skill:code-review`），返回 `SlashCommandCall(name, args, raw_input)`。

```python
def parse_slash_command_call(user_input: str) -> SlashCommandCall | None:
    user_input = user_input.strip()
    if not user_input or not user_input.startswith("/"):
        return None
    name_match = re.match(r"^\/([a-zA-Z0-9_-]+(?::[a-zA-Z0-9_-]+)*)", user_input)
    # ...
    return SlashCommandCall(name=command_name, args=raw_args, raw_input=user_input)
```

---

### 第二层：Soul 级命令 — `soul/slash.py`

```python
registry = SlashCommandRegistry[SoulSlashCmdFunc]()
```

这里注册的是需要访问 LLM 和上下文的命令，函数签名是 `(soul: KimiSoul, args: str)`。当前所有 Soul 级命令：

| 命令 | 作用 |
| --- | --- |
| `/init` | 分析代码库生成 `AGENTS.md` |
| `/compact` | 压缩对话上下文（可加焦点说明） |
| `/clear`（别名 `/reset`） | 清空上下文 |
| `/yolo` | 切换 YOLO 模式（免审批） |
| `/add-dir` | 向工作区添加目录 |
| `/export` | 导出上下文到 Markdown 文件 |
| `/import` | 从文件或 session 导入上下文 |

除以上静态注册的命令外，文件末尾通过 `import` 语句加载各子模块中的 Soul 命令（`debug`、`export_import`、`oauth`、`setup`、`update`、`usage`），实现命令的模块化组织。

---

### 第三层：Shell 级命令 — `ui/shell/slash.py`

```python
registry = SlashCommandRegistry[ShellSlashCmdFunc]()
shell_mode_registry = SlashCommandRegistry[ShellSlashCmdFunc]()
```

这里有两个注册表——`registry` 是 Agent 模式下可用的 Shell 命令，`shell_mode_registry` 是 Shell 模式（Ctrl-X 切换）下可用的命令。函数签名是 `(app: Shell, args: str)`，可以访问整个 Shell 实例（例如通过 `raise Reload()` 重新加载应用）。

| 命令 | 作用 |
| --- | --- |
| `/exit`（别名 `/quit`） | 退出 |
| `/help`（别名 `/h`、`/?`） | 显示帮助 |
| `/version` | 显示版本 |
| `/model` | 切换 LLM 模型 |
| `/editor` | 设置外部编辑器 |
| `/changelog`（别名 `/release-notes`） | 显示更新日志 |
| `/feedback` | 提交反馈 |
| `/clear`（别名 `/reset`） | 清空上下文 + Reload |
| `/new` | 新建 session |
| `/sessions`（别名 `/resume`） | 列出并切换 session |
| `/web` | 打开 Web UI |
| `/mcp` | 显示 MCP 服务器信息 |
| `/skill:xxx` | 动态注册的 Skill 命令（由 KimiSoul 生成） |

---

### 命令的完整分发流程

以用户输入 `/compact 只保留数据库部分` 为例：

```Plain
用户输入 "/compact 只保留数据库部分"
        │
        ▼
Shell._run_slash_command()  [ui/shell/__init__.py]
  先在 shell_slash_registry 中查找 "compact"
  ── 找不到（compact 是 Soul 命令）
        │
        ▼
  await self.run_soul_command(raw_input)
  ── 原始文本传给 Soul
        │
        ▼
run_soul() → soul.run(user_input)  [kimisoul.py]
  parse_slash_command_call → name="compact"
  self._find_slash_command("compact")
  ── 从 _slash_command_map 中找到
        │
        ▼
  command.func(self, "只保留数据库部分")
  ── 执行 soul/slash.py 中的 compact() 函数
```

---

### Shell 如何拼装可用命令列表

```python
self._available_slash_commands: dict[str, SlashCommand[Any]] = {
    **{cmd.name: cmd for cmd in soul.available_slash_commands},
    **{cmd.name: cmd for cmd in shell_slash_registry.list_commands()},
}
```

Shell 在初始化时合并了两个来源：`soul.available_slash_commands`（Soul 级命令 + 动态生成的 `/skill:xxx` 命令）和 `shell_slash_registry.list_commands()`（Shell 自己的命令）。这个合并字典用于 `/help` 展示所有命令、Tab 自动补全、以及验证用户输入的命令是否合法。

---

### Shell 命令与 Soul 命令的关键区别

| 维度 | Shell 命令 | Soul 命令 |
| --- | --- | --- |
| 注册位置 | `ui/shell/slash.py` | `soul/slash.py` |
| 函数参数 | `(app: Shell, args: str)` | `(soul: KimiSoul, args: str)` |
| 执行时机 | Shell 层拦截，不进入 Soul | 通过 `run_soul_command` 送入 Soul |
| 能力 | 可 `raise Reload()` 重载整个应用 | 可操作 LLM、Context、Wire |
| 典型命令 | `/model`、`/sessions`、`/web` | `/compact`、`/clear`、`/init` |

## Shell 主循环的三路分发逻辑

斜杠命令**一定会**先经过 `Shell._run_slash_command()`，原因就在主循环的这段代码：

```python
if user_input.mode == PromptMode.SHELL:
    await self._run_shell_command(user_input.command)
    continue

if slash_cmd_call := parse_slash_command_call(user_input.command):
    await self._run_slash_command(slash_cmd_call)
    continue

await self.run_soul_command(user_input.content)
console.print()
```

这是一个严格的顺序判断结构，三个分支互斥：

```Plain
用户输入 "/compact 只保留数据库部分"
        │
        ▼
① mode == SHELL?  ── No（正常是 Agent 模式）
        │
        ▼
② parse_slash_command_call() 解析成功?
   "/compact ..." 以 "/" 开头 ── Yes ✓
        │
        ▼
  await self._run_slash_command(slash_cmd_call)
  continue  ← 直接跳回 while 顶部，后续分支不再执行
        │
③ run_soul_command()  ← 这里永远到不了
```

关键在于第②个 `if` 命中后紧跟的 `**continue**`——只要 `parse_slash_command_call` 解析成功，就立即调用 `_run_slash_command()` 并跳回循环顶部，第③步的 `run_soul_command` 根本不会执行。

---

### 什么情况下会绕过 Shell 直接走 `run_soul_command`？

只有两种特殊路径会跳过主循环的第②步：

**情况一：Shell 命令内部主动调用**

```python
# ui/shell/slash.py — clear 命令的实现
async def clear(app: Shell, args: str):
    await app.run_soul_command("/clear")   # 直接调用，绕过主循环
    raise Reload()
```

Shell 的 `/clear` 命令在执行时会内部调用 `run_soul_command("/clear")`，把 Soul 级的 `/clear` 命令直接送给 Soul 处理，同时自己再触发一次 `Reload()`（重新加载整个 Shell 应用）。这里绕过了主循环，所以不经过第②步的解析。

**情况二：**`**parse_slash_command_call**`** 解析失败**

如果用户输入格式不合法（如 `/compact/foo`，斜杠后紧跟非字母字符），正则不匹配，返回 `None`，则会落到第③步走 `run_soul_command()`，由 Soul 层再处理。

---

### 完整分发路径总结

```Plain
正常路径（Shell UI 下所有 "/" 开头输入）：
  主循环 parse_slash_command_call
    → _run_slash_command
      ├─ 在 shell_slash_registry 找到  → 直接执行 Shell 命令函数
      └─ 找不到                        → run_soul_command → soul.run()

特殊路径（极少数场景）：
  Shell 命令内部主动调用 app.run_soul_command("/xxx")  → 直接到 Soul
  ACP / Web UI 等非 Shell 入口                        → 直接调用 soul.run()，完全没有 Shell 这层
```

在标准 Shell UI 下，`/compact` 一定先过 `_run_slash_command()`，在里面判断 `compact` 不在 `shell_slash_registry` 后，再转发给 `run_soul_command()`，最终进入 `soul.run()` 的斜杠命令路由。

## Web 模式下斜杠命令的处理方式

在 Web 模式下，**没有 Shell 这层拦截**，`/compact` 被当作普通文本直接发到后端，在 `KimiSoul.run()` 里才被识别为斜杠命令。

### Web 模式的完整链路

```Plain
① 用户在浏览器输入框输入 "/compact 只保留数据库部分"
          │
          ▼  (useSlashCommands.ts 只做 UI 补全提示，不做路由)
② 用户按 Enter，触发 handlePromptSubmit()
   messageText = "/compact 只保留数据库部分"
          │
          ▼
③ await sendMessage(messageText)
   ── 原文本不做任何解析，直接打包成 JSON-RPC
          │
          ▼
④ WebSocket 发送 JSON-RPC "prompt" 消息
   {
     "jsonrpc": "2.0",
     "method": "prompt",
     "id": "xxx",
     "params": { "user_input": "/compact 只保留数据库部分" }
   }
          │
          ▼
⑤ 后端 WireServer._handle_prompt()
   await run_soul(self._soul, msg.params.user_input, ...)
   ── user_input 原始字符串直接传给 Soul
          │
          ▼
⑥ KimiSoul.run(user_input)
   parse_slash_command_call("/compact ...") → name="compact"
   self._find_slash_command("compact") → 找到！
   command.func(self, "只保留数据库部分")
   ── 执行 soul/slash.py 中的 compact()
```

---

### Shell 模式 vs Web 模式的关键差异

| 维度 | Shell 模式 | Web 模式 |
| --- | --- | --- |
| Shell 命令拦截 | ✅ `_run_slash_command()` 先判断 | ❌ 不存在 |
| 传到 Soul 的内容 | `raw_input`（原始字符串） | WebSocket 收到的 `user_input` 原始字符串 |
| Soul 层解析 | ✅ `KimiSoul.run()` 再次解析 | ✅ `KimiSoul.run()` 解析（唯一一次） |
| Shell 专属命令 | `/model`、`/sessions`、`/web` 等可执行 | ❌ 执行不了，`_find_slash_command` 找不到 |

---

### Web 模式里打 `/model` 会怎样？

`/model` 是 Shell 专属命令，只注册在 `shell_slash_registry` 里，没有出现在 `soul.available_slash_commands` 中。走到 `KimiSoul.run()` 时，`_slash_command_map` 里找不到 `model`，会直接向 Wire 发送错误提示：

```python
if command is None:
    wire_send(TextPart(text='Unknown slash command "/model".'))
```

用户会在 Web 界面看到 `Unknown slash command "/model".`。

---

### Web 前端的 `/` 补全是纯 UI 功能

`useSlashCommands.ts` 只负责：检测输入框里是否正在输入 `/xxx`、显示下拉补全菜单、选中后将命令填入输入框。它不做任何路由或执行，选完后文本照样原样发出，完全由后端决定怎么处理。

前端展示的命令列表来自后端 `Initialize` 响应：

```python
# wire/server.py
slash_commands: list[JsonType] = []
for cmd in self._soul.available_slash_commands:
    slash_commands.append(
        cast(JsonType, {"name": cmd.name, "description": cmd.description, "aliases": cmd.aliases})
    )
```

后端初始化时只把 **Soul 级命令**暴露给 Web 前端，所以 Web 补全菜单里根本不会出现 `/model`、`/sessions` 这类 Shell 专属命令，从源头上避免了用户在 Web 模式下触发无效命令。

## `command.func(self, command_call.args)` 的完整执行过程

### `command.func` 是什么？

`SlashCommand` 的数据结构：

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class SlashCommand[F: Callable[..., None | Awaitable[None]]]:
    name: str
    description: str
    func: F
    aliases: list[str]
```

`command.func` 就是注册时存进去的**函数对象本身**。`@registry.command` 装饰器不包装函数，只是把函数存到注册表里，然后原样返回：

```python
def _register(f: F) -> F:
    cmd = SlashCommand[F](
        name=primary,
        description=(f.__doc__ or "").strip(),
        func=f,      # ← 把函数本身存进来
        aliases=alias_list,
    )
    self._commands[primary] = cmd
    # ...
    return f         # ← 装饰器原样返回函数，compact 本身没有变化
```

所以 `command.func` 就是 `soul/slash.py` 里定义的那个 `compact` 函数，没有任何包装层。

---

### 调用 `command.func(self, command_call.args)`

```python
ret = command.func(self, command_call.args)
if isinstance(ret, Awaitable):
    await ret
```

展开就是 `ret = compact(soul实例, "只保留数据库部分")`。`compact` 是 `async def`，**调用时并不立刻执行函数体**，而是返回一个 coroutine 对象：

```python
ret = compact(self, "只保留数据库部分")
# ret 此时是: <coroutine object compact at 0x...>
# 函数体一行都没有执行！
```

---

### `isinstance(ret, Awaitable)` 的兼容设计

- `async def` 函数调用后返回 coroutine，是 `Awaitable` → True → `await ret`
- 普通 `def` 函数返回 `None` → `isinstance(None, Awaitable)` → False → 直接结束

这个设计让框架同时兼容同步命令（如 `/version` 只是打印一行）和异步命令（如 `/compact` 需要调用 LLM），不强制所有命令都写成 `async def`。`await ret` 执行后，`compact` 的函数体才真正开始运行。

---

### `compact()` 函数体执行

```python
@registry.command
async def compact(soul: KimiSoul, args: str):
    if soul.context.n_checkpoints == 0:
        wire_send(TextPart(text="The context is empty."))
        return

    await soul.compact_context(custom_instruction=args.strip())
    wire_send(TextPart(text="The context has been compacted."))
    wire_send(StatusUpdate(
        context_usage=snap.context_usage,
        context_tokens=snap.context_tokens,
        max_context_tokens=snap.max_context_tokens,
    ))
```

执行步骤：检查 context 是否为空（空则提示并返回）→ 调用 `compact_context()` 执行压缩 → 发送完成提示 → 发送 `StatusUpdate` 让 UI 刷新 token 用量。

---

### 深入 `compact_context()` 做了什么

```python
async def compact_context(self, custom_instruction: str = "") -> None:
    wire_send(CompactionBegin())                         # ① 通知 UI 压缩开始
    compaction_result = await _compact_with_retry()     # ② 调用 LLM 生成摘要（带重试）
    await self._context.clear()                         # ③ 清空现有 context
    await self._checkpoint()                            # ④ 创建新 checkpoint
    await self._context.append_message(compaction_result.messages)  # ⑤ 写入摘要
    await self._context.update_token_count(...)         # ⑥ 更新 token 计数
    wire_send(CompactionEnd())                          # ⑦ 通知 UI 压缩结束
```

核心是 `self._compaction.compact()`，它把整个对话历史 + `custom_instruction="只保留数据库部分"` 一起交给 LLM，让 LLM 生成一段摘要，然后用摘要替换原来的全部对话历史。

---

### 完整调用栈

```Plain
KimiSoul.run("/compact 只保留数据库部分")
    │
    ├─ parse_slash_command_call() → SlashCommandCall(name="compact", args="只保留数据库部分")
    ├─ _find_slash_command("compact") → SlashCommand(func=<compact函数>)
    ├─ ret = command.func(self, "只保留数据库部分")  ← 返回 coroutine，函数体未执行
    ├─ isinstance(ret, Awaitable) → True
    └─ await ret  ← 这里才真正进入 compact() 函数体
           │
           ├─ 检查 n_checkpoints
           └─ await soul.compact_context("只保留数据库部分")
                   │
                   ├─ wire_send(CompactionBegin())
                   ├─ LLM 调用（带重试）生成摘要
                   ├─ context.clear()
                   ├─ context.append_message(摘要)
                   └─ wire_send(CompactionEnd())
```

---

### 一个容易踩的坑

```python
# ✅ 正确：调用函数得到 coroutine，再 await
ret = command.func(self, args)
await ret

# ✅ 等价的一步写法
await command.func(self, args)

# ❌ 错误：直接 await 函数对象，不是调用它
await command.func   # 报错，func 本身不是 awaitable
```

框架用两步走（先调用再判断是否 await）而不是直接 `await command.func(self, args)`，正是为了兼容那些返回 `None` 的同步命令——如果直接 `await None`，Python 会抛出 `TypeError`。

## `SimpleCompaction.compact()` 详细讲解

整个函数做的事可以用一句话概括：**把历史对话喂给 LLM，让它生成一段摘要，再用这段摘要替换掉原来的对话历史**。分三个阶段执行。

---

### 阶段一：`prepare()` — 决定哪些消息要压缩、哪些要保留

```python
def prepare(self, messages: Sequence[Message], *, custom_instruction: str = "") -> PrepareResult:
    # 从尾部往前找，保留最近的 max_preserved_messages 条消息
    for index in range(len(history) - 1, -1, -1):
        if history[index].role in {"user", "assistant"}:
            n_preserved += 1
            if n_preserved == self.max_preserved_messages:
                preserve_start_index = index
                break

    to_compact = history[:preserve_start_index]   # 前面的消息 → 压缩
    to_preserve = history[preserve_start_index:]  # 最近的消息 → 原样保留
```

默认 `max_preserved_messages = 2`，保留最近 2 条，其余全部压缩：

```Plain
消息1  消息2  消息3  ...  消息8  消息9  消息10
|__________要被压缩___________|  |__保留__|
      → 打包成 compact_message        ↑ to_preserve
```

然后把要压缩的消息格式化成一条大的 `compact_message`：

```python
compact_message = Message(role="user", content=[])
for i, msg in enumerate(to_compact):
    compact_message.content.append(
        TextPart(text=f"## Message {i + 1}\nRole: {msg.role}\nContent:\n")
    )
    compact_message.content.extend(
        part for part in msg.content if not isinstance(part, ThinkPart)  # 去掉 thinking
    )
prompt_text = "\n" + prompts.COMPACT   # 追加压缩指令
if custom_instruction:
    prompt_text += f"\n\n**User's Custom Compaction Instruction:**\n{custom_instruction}"
compact_message.content.append(TextPart(text=prompt_text))
```

最终 `compact_message` 的内容结构（以 `/compact 只保留数据库部分` 为例）：

```Plain
## Message 1
Role: user
Content: <消息1的内容>

## Message 2
Role: assistant
Content: <消息2的内容>

...（所有要压缩的消息）

---
The above is a list of messages in an agent conversation. You are now given a task to compact...
（compact.md 的完整 prompt）

**User's Custom Compaction Instruction:**
只保留数据库部分
```

---

### 阶段二：`kosong.step()` — 调一次 LLM 生成摘要

```python
result = await kosong.step(
    chat_provider=llm.chat_provider,
    system_prompt="You are a helpful assistant that compacts conversation context.",
    toolset=EmptyToolset(),     # 压缩不需要工具
    history=[compact_message],  # 只有一条消息（上面构建的）
)
```

| 参数 | 值 | 意义 |
| --- | --- | --- |
| `system_prompt` | `"You are a helpful assistant that compacts conversation context."` | 告诉 LLM 它是压缩专家 |
| `toolset` | `EmptyToolset()` | 压缩只需要输出文本，不调用任何工具 |
| `history` | `[compact_message]` | 一条消息，包含所有历史 + 压缩指令 |

发给 LLM 的请求格式：

```Plain
System: "You are a helpful assistant that compacts conversation context."
User:   "## Message 1\nRole: user\n..."
        "## Message 2\nRole: assistant\n..."
        ...
        "---\nThe above is a list of messages..."
        "只保留数据库部分"
```

LLM 按照 `compact.md` 规定的格式输出结构化摘要：

```xml
<current_focus>
正在实现用户登录接口
</current_focus>

<environment>
- Python 3.12, FastAPI, PostgreSQL
</environment>

<completed_tasks>
- 数据库连接配置: 使用 asyncpg + SQLAlchemy
</completed_tasks>

<code_state>
<file>src/db.py
...
</file>
</code_state>
```

---

### 阶段三：组装新的 Context

```python
content: list[ContentPart] = [
    system("Previous context has been compacted. Here is the compaction output:")
]
compacted_msg = result.message
# 去掉 thinking 部分，只保留最终输出
content.extend(part for part in compacted_msg.content if not isinstance(part, ThinkPart))
compacted_messages: list[Message] = [Message(role="user", content=content)]
compacted_messages.extend(to_preserve)
return CompactionResult(messages=compacted_messages, usage=result.usage)
```

最终返回的 `CompactionResult.messages` 结构：

```Plain
新的 Context（替换掉原来的全部历史）：
┌──────────────────────────────────────────────────────────────┐
│ Message(role="user", content=[                               │
│   SystemPart("Previous context has been compacted..."),      │
│   TextPart(<LLM 生成的 XML 格式摘要>),                       │
│ ])                                                           │
├──────────────────────────────────────────────────────────────┤
│ 消息9（to_preserve 第1条）                                   │
├──────────────────────────────────────────────────────────────┤
│ 消息10（to_preserve 第2条）                                  │
└──────────────────────────────────────────────────────────────┘
```

**为什么用 **`**role="user"**`** 包装摘要？** LLM 对话格式要求 user/assistant 交替出现。摘要放在 user 消息里作为"系统记忆"，被 `SystemPart` 包裹告知 LLM 这是压缩后的背景信息，而非真正的用户提问。

**为什么两处都去掉 **`**ThinkPart**`**？** thinking 模式下 LLM 的推理过程（`<think>...</think>`）不应该被纳入摘要，无论是压缩输入还是压缩输出，只保留最终的文字结论。

---

### 完整流程图

```Plain
compact(messages, llm, custom_instruction="只保留数据库部分")
        │
        ▼
prepare()
  ├─ 前 N-2 条 → to_compact
  │    ↓
  │  拼成 compact_message（格式化历史 + compact.md 指令 + 自定义指令）
  └─ 后 2 条   → to_preserve（原样保留）
        │
        ▼
kosong.step(
  system="You are a helpful assistant...",
  history=[compact_message]     ← 一次 LLM 调用
)
  → result.message = LLM 生成的 XML 格式摘要
        │
        ▼
组装新 Context：
  [
    Message(role="user", content=[
        SystemPart("Previous context compacted..."),
        TextPart(<摘要>)      ← 替换掉原来 N-2 条
    ]),
    消息N-1,    ← 保留最近 2 条
    消息N,
  ]
        │
        ▼
返回 CompactionResult
  ├─ messages: 上面的新 Context
  └─ usage: 本次压缩消耗的 token 数
```

整个过程只调了**一次 LLM**，原来的 N 条历史消息变成"1条摘要 + 保留的2条最近消息"，大幅节省 Context 窗口空间。

## `compact_context()` 替换机制：内存与磁盘的完整替换

`SimpleCompaction.compact()` 是一个**纯函数**设计——输入 messages，输出新 messages，不产生任何副作用。真正完成"替换"的是它的调用方 `KimiSoul.compact_context()`，采用三步走完成内存和磁盘的双重替换。

---

### 三步替换的核心代码

```python
# compact_context() 中的关键三行
wire_send(CompactionBegin())
compaction_result = await _compact_with_retry()
await self._context.clear()                                       # 第一步：清空
await self._checkpoint()                                          # 第二步：写入 checkpoint 标记
await self._context.append_message(compaction_result.messages)   # 第三步：写入摘要
await self._context.update_token_count(...)
wire_send(CompactionEnd())
```

---

### 第一步：`self._context.clear()` — 内存 + 磁盘全清空

```python
async def clear(self):
    # 旧文件 rotate（重命名为 context.jsonl.1），不是直接删
    rotated_file_path = await next_available_rotation(self._file_backend)
    await aiofiles.os.replace(self._file_backend, rotated_file_path)
    self._file_backend.touch()   # 新建一个空文件

    # 内存清空
    self._history.clear()        # list 清空
    self._token_count = 0
    self._next_checkpoint_id = 0
```

执行后的状态：

- **内存**：`self._history = []`（空列表）
- **磁盘**：原 `context.jsonl` 重命名为 `context.jsonl.1`（做了备份），新建一个空的 `context.jsonl`

rotate 而不是直接删除，是为了保留历史快照，方便调试和恢复。

---

### 第二步：`self._checkpoint()` — 写入起点标记

```python
async def checkpoint(self, add_user_message: bool):
    checkpoint_id = self._next_checkpoint_id
    self._next_checkpoint_id += 1

    async with aiofiles.open(self._file_backend, "a", encoding="utf-8") as f:
        await f.write(json.dumps({"role": "_checkpoint", "id": checkpoint_id}) + "\n")
```

这一步只往空文件里写一行 `{"role": "_checkpoint", "id": 0}`，标记新 context 的起点。内存 `_history` 不变（还是空列表）。checkpoint 记录的是"从这一行往后都是新一轮对话"，重启时可以据此定位最新的有效 context。

---

### 第三步：`self._context.append_message()` — 写入摘要

```python
async def append_message(self, message: Message | Sequence[Message]):
    messages = [message] if isinstance(message, Message) else message
    self._history.extend(messages)    # 内存写入

    async with aiofiles.open(self._file_backend, "a", encoding="utf-8") as f:
        for message in messages:
            await f.write(message.model_dump_json(exclude_none=True) + "\n")  # 磁盘写入
```

`compaction_result.messages` 就是摘要 + 保留的最近 2 条消息，这里**同时写入内存和磁盘**，完成持久化。

---

### 完整状态变化图

```Plain
【压缩前】
内存 _history:   [msg1, msg2, ..., msg8, msg9, msg10]
磁盘 context.jsonl: {msg1}\n{msg2}\n...\n{msg8}\n{msg9}\n{msg10}\n

    ↓ await _compact_with_retry()
      → 摘要内容：[摘要msg, msg9, msg10]

    ↓ await self._context.clear()
内存 _history:   []
磁盘 context.jsonl:   （空文件）
磁盘 context.jsonl.1: {msg1}\n...（原文件备份）

    ↓ await self._checkpoint()
内存 _history:   []（不变）
磁盘 context.jsonl: {"role":"_checkpoint","id":0}\n

    ↓ await self._context.append_message(compaction_result.messages)
内存 _history:   [摘要msg, msg9, msg10]
磁盘 context.jsonl: {"role":"_checkpoint",...}\n{摘要msg}\n{msg9}\n{msg10}\n

【压缩后】
内存 _history:   [摘要msg, msg9, msg10]   ← 原来 10 条 → 现在 3 条
磁盘 context.jsonl: 同上                  ← 已持久化，进程重启也不丢失
```

---

### 职责分离设计

这里有一个清晰的**职责分离**设计：

`SimpleCompaction.compact()` 只负责"生成摘要"——给它一组消息，它返回压缩后的新消息列表，不关心怎么存储、不修改任何状态，是一个可以独立测试的纯函数。

`KimiSoul.compact_context()` 负责"替换 context"——它是"指挥官"，调用 `compact()` 拿到结果，再调用 `clear()` + `append_message()` 完成替换，并通过 `wire_send` 通知前端压缩的开始和结束。

这种设计使得存储层（`Context`）、压缩算法（`SimpleCompaction`）和调度层（`KimiSoul`）三者完全解耦：可以换一个压缩算法而不动存储逻辑，也可以换一个存储后端而不动压缩逻辑。

## MCP 工具加载机制：MCP 是 tool，不是 skill

MCP 服务器里的每个工具都被封装为 `MCPTool` 对象，直接注册进 `KimiToolset` 作为普通 **tool** 使用，和内置的 Shell、ReadFile 等工具平等对待，不会变成 skill。整个流程分三个阶段。

---

### 阶段一：加载 — 连接服务器，包装成 MCPTool

`KimiToolset.load_mcp_tools()` 负责连接 MCP 服务器并拿到工具列表：

```python
class MCPTool[T: ClientTransport](CallableTool):
    def __init__(
        self,
        server_name: str,
        mcp_tool: mcp.Tool,
        client: fastmcp.Client[T],
        *,
        runtime: Runtime,
        **kwargs: Any,
    ):
        super().__init__(
            name=mcp_tool.name,
            description=(
                f"This is an MCP (Model Context Protocol) tool from MCP server `{server_name}`.\n\n"
                f"{mcp_tool.description or 'No description provided.'}"
            ),
            parameters=mcp_tool.inputSchema,
            **kwargs,
        )
```

`MCPTool` 继承自 `CallableTool`，构造时将 MCP 协议的 `mcp.Tool` 原始对象转换为框架内统一的工具格式，主要做两件事：

description 前缀注入了 `This is an MCP (Model Context Protocol) tool from MCP server \`{server_name}\，让 LLM 知道这个工具来自哪个 MCP 服务器；`parameters` 直接使用 `mcp_tool.inputSchema`，这是 MCP 协议标准的 JSON Schema 格式，无需二次转换。

---

### 阶段二：注册 — 和内置工具放进同一个字典

```python
for tool in await client.list_tools():
    server_info.tools.append(
        MCPTool(server_name, tool, client, runtime=runtime)
    )

for tool in server_info.tools:
    self.add(tool)   # ← 注册进 _tool_dict，和 Shell/ReadFile 平等对待
```

`self.add(tool)` 把 `MCPTool` 写入 `KimiToolset._tool_dict`，以工具名为 key。这个字典里同时存放着所有内置工具（`BashTool`、`ReadFileTool`、`WriteFileTool` 等），MCP 工具和内置工具没有任何区别，都是 `_tool_dict` 里的一个条目。

---

### 阶段三：使用 — 走统一的 tool_call 分发路径

LLM 返回 tool_call 请求时，`KimiToolset.handle()` 按工具名从 `_tool_dict` 查找并执行：

```python
async def handle(self, tool_use: ToolUse) -> ToolResult:
    tool = self._tool_dict.get(tool_use.name)
    if tool is None:
        return ToolResult(error=f"Tool {tool_use.name!r} not found")
    return await tool(tool_use.input)
```

无论是内置工具还是 MCP 工具，执行路径完全相同。`MCPTool.__call__()` 内部会通过 `fastmcp.Client` 将调用转发给对应的 MCP 服务器：

```python
async def __call__(self, input: dict[str, Any]) -> ToolResult:
    result = await self._client.call_tool(self._mcp_tool.name, input)
    # 将 MCP 协议的 CallToolResult 转换为框架内的 ToolResult
    return ToolResult(content=result.content)
```

---

### MCP tool 与 skill 的本质区别

| 维度 | MCP tool | skill |
| --- | --- | --- |
| 触发方 | LLM 主动调用（tool_call） | 用户通过 `/skill` 斜杠命令手动触发 |
| 生命周期 | 随 session 启动时加载，随时可被 LLM 调用 | 触发时临时执行，执行完毕即结束 |
| 注册位置 | `KimiToolset._tool_dict` | 斜杠命令的 `_command_dict` |
| 与 LLM 的关系 | LLM 可见（通过 `list_tools()` 暴露给 LLM） | LLM 不可见，只有用户能触发 |
| 典型用途 | 文件操作、网页抓取、数据库查询等需要 LLM 决策调用的能力 | 一次性任务脚本、自定义工作流 |

---

### 加载时序图

```Plain
KimiSoul 初始化
    │
    ▼
KimiToolset.load_mcp_tools()
    │
    ├─ 读取 ~/.config/kimi-cli/mcp_servers.json
    │   → [{name: "filesystem", command: "npx", args: [...]}, ...]
    │
    ├─ for each server:
    │     fastmcp.Client(transport).connect()
    │         │
    │         ▼
    │     client.list_tools()          ← MCP 协议：tools/list
    │         → [mcp.Tool(name, description, inputSchema), ...]
    │         │
    │         ▼
    │     MCPTool(server_name, mcp_tool, client)   ← 包装
    │         │
    │         ▼
    │     KimiToolset.add(mcp_tool)    ← 注册进 _tool_dict
    │
    ▼
LLM 推理阶段
    │
    ├─ LLM 收到 tool list（含 MCP 工具的 name + description + schema）
    │
    ├─ LLM 返回 tool_call: {name: "read_file", input: {path: "..."}}
    │
    ▼
KimiToolset.handle(tool_use)
    │
    ├─ _tool_dict["read_file"]  →  MCPTool 实例
    │
    ▼
MCPTool.__call__(input)
    │
    ▼
fastmcp.Client.call_tool("read_file", input)   ← MCP 协议：tools/call
    │
    ▼
ToolResult(content=...)    ← 返回给 LLM
```

整个流程的核心思想是**协议适配器模式**：MCP 协议是外部标准，框架内部有自己的 `CallableTool` 抽象，`MCPTool` 充当两者之间的适配器，对外实现 MCP 协议，对内实现 `CallableTool` 接口，使得上层代码完全感知不到某个工具是否来自 MCP。

## `SlashCommandRegistry` 详细讲解

### 泛型类实例化：`SlashCommandRegistry[SoulSlashCmdFunc]()`

```python
class SlashCommandRegistry[F: Callable[..., None | Awaitable[None]]]:
```

`[F: ...]` 是 Python 3.12 的新语法（PEP 695），等价于旧写法 `class SlashCommandRegistry(Generic[F])`。`SoulSlashCmdFunc` 是类型参数，约束这个 registry 只能存放"接受 `(KimiSoul, str)` 的函数"。**这只是给类型检查器看的**，运行时 `[SoulSlashCmdFunc]` 完全被忽略，`()` 才是真正创建实例。

内部维护两个字典：

```python
self._commands: dict[str, SlashCommand[F]] = {}         # 主名 → 命令
self._command_aliases: dict[str, SlashCommand[F]] = {}  # 主名/别名 → 命令（含别名）
```

---

### `@registry.command` 装饰器的两种用法

`command` 方法用 `@overload` 声明了两种签名，靠运行时 `func is not None` 区分：

**用法一：直接装饰（无括号）**

```python
@registry.command
async def compact(soul: KimiSoul, args: str):
    ...
```

Python 把 `compact` 函数对象作为第一个位置参数传给 `command(func=compact)`，走这条分支：

```python
if func is not None:        # func = compact 函数，不是 None
    return _register(func)  # 直接注册，命令名 = 函数名 "compact"
```

`_register` 内部执行逻辑：

```python
primary = name or f.__name__   # name=None，所以 primary = "compact"
cmd = SlashCommand(name="compact", description=compact.__doc__, func=compact, aliases=[])
self._commands["compact"] = cmd
self._command_aliases["compact"] = cmd
return f   # 返回原函数本身，compact 变量不变
```

**用法二：带参数装饰（有括号）**

```python
@registry.command(name="add-dir")
async def add_dir(soul: KimiSoul, args: str):
    ...

@registry.command(aliases=["reset"])
async def clear(soul: KimiSoul, args: str):
    ...
```

`registry.command(name="add-dir")` 调用时 `func=None`，走这条分支：

```python
return _register   # 返回 _register 函数本身（还没注册）
```

Python 再用返回的 `_register` 去装饰 `add_dir`，等价于 `_register(add_dir)`，这时才真正注册，命令名用传入的 `"add-dir"` 而非函数名。`aliases=["reset"]` 同理，注册时会额外在 `_command_aliases` 里写入 `"reset"` → 同一个 `SlashCommand` 对象的映射。

---

### 整体数据流

```Plain
模块导入时（Python 执行装饰器）
  ↓
registry._commands = {
    "init":    SlashCommand(name="init",    func=<init函数>),
    "compact": SlashCommand(name="compact", func=<compact函数>),
    "clear":   SlashCommand(name="clear",   func=<clear函数>, aliases=["reset"]),
    "add-dir": SlashCommand(name="add-dir", func=<add_dir函数>),
    ...
}
registry._command_aliases = {
    "init":    ...,
    "compact": ...,
    "clear":   ...,
    "reset":   ...,    ← 别名，指向同一个 SlashCommand 对象
    "add-dir": ...,
    ...
}

KimiSoul.__init__
  ↓
_build_slash_commands()
  → soul_slash_registry.list_commands()   ← 取出上面所有命令
  → 再追加 skill:/xxx、flow:/xxx 动态命令
  ↓
self._slash_command_map = {
    "compact": SlashCommand(...),
    "reset":   SlashCommand(...),   ← reset 别名也在这里
    ...
}

用户输入 "/compact keep foo"
  ↓
parse_slash_command_call → SlashCommandCall(name="compact", args="keep foo")
  ↓
self._find_slash_command("compact") → SlashCommand(func=<compact函数>)
  ↓
command.func(self, "keep foo") → 调用 compact(soul=self, args="keep foo")
```

---

### 关键设计点：注册是副作用，函数本体无侵入

`_register` 最后 `return f`（返回原函数），所以装饰后 `compact` 变量本身没变，仍是普通的 async 函数，可以直接调用测试，注册只是**副作用**，对函数本体零侵入。

对比一下有侵入的做法会是什么样：

```python
# 有侵入的写法（框架不采用这种方式）
@registry.command
async def compact(soul: KimiSoul, args: str):
    ...
# compact 变成了一个 SlashCommand 对象，失去了原来的 async 函数身份
# 无法直接 await compact(soul, args) 测试
```

KimiCLI 的实现 `return f` 保留了原函数，使得单元测试可以直接 `await compact(mock_soul, "")` 而不需要经过 registry，测试成本极低。

这和 Flask 的 `@app.route` 装饰器是同一种设计哲学——路由注册和函数本体完全分离，视图函数始终是普通函数。

## 从零理解装饰器与 SlashCommandRegistry

上面介绍了 `SlashCommandRegistry` 的设计细节，这里从最基础的概念补充，把整个机制连贯地串一遍。

---

### 一、装饰器是什么

Python 里 `@xxx` 其实就是**函数调用的语法糖**，完全等价于：

```python
@registry.command
async def compact(soul, args):
    ...

# 完全等价于：
async def compact(soul, args):
    ...
compact = registry.command(compact)
```

就这一句话，`@` 只是让这个替换自动发生。

---

### 二、`registry.command` 是一个"双面"函数

它需要同时支持两种写法：

```python
@registry.command                      # 写法A：没有括号
@registry.command(name="add-dir")      # 写法B：有括号
```

翻译成等价代码：

```python
# 写法A 等价于：
compact = registry.command(compact)         # 传进去的是函数

# 写法B 等价于：
_decorator = registry.command(name="add-dir")   # 传进去的是关键字参数
add_dir = _decorator(add_dir)                   # 再用返回值装饰函数
```

所以 `registry.command` 需要判断**第一个参数是函数还是没有**：

```python
def command(self, func=None, *, name=None, aliases=None):
    def _register(f):
        primary = name or f.__name__
        cmd = SlashCommand(name=primary, func=f, ...)
        self._commands[primary] = cmd
        return f   # 关键：返回原函数，不改变它

    if func is not None:   # 写法A：直接传入了函数
        return _register(func)
    return _register       # 写法B：返回 _register，等着被调用
```

---

### 三、`SlashCommand` 是什么

就是一个**数据容器**，把命令的元信息打包在一起：

```python
@dataclass
class SlashCommand:
    name: str          # 命令名，比如 "compact"
    description: str   # 来自函数的 docstring
    func: F            # 函数本身
    aliases: list[str]
```

`@dataclass` 自动生成 `__init__`，等价于手写：

```python
class SlashCommand:
    def __init__(self, name, description, func, aliases):
        self.name = name
        self.description = description
        self.func = func
        self.aliases = aliases
```

---

### 四、`[SoulSlashCmdFunc]` 的 `[]` 是什么

这是 Python 3.12 的**泛型**语法，作用是**告诉类型检查器**这个 registry 里存的函数是什么签名。运行时完全忽略 `[]` 里的内容，`SlashCommandRegistry[SoulSlashCmdFunc]()` 和 `SlashCommandRegistry()` 执行效果完全一样。可以理解为一个给 pyright / ty 这类工具看的注释，帮助 IDE 做自动补全和类型推断。

---

### 五、整个流程串起来

```
① 模块被 import 时，Python 从上到下执行代码

② 遇到 registry = SlashCommandRegistry()
   → 创建一个空的 registry，里面两个空字典

③ 遇到 @registry.command
   async def compact(soul, args): ...

   Python 执行：compact = registry.command(compact)
   → command() 发现 func=compact（不是 None）
   → 调用 _register(compact)
   → 创建 SlashCommand(name="compact", func=compact, ...)
   → 存入 registry._commands["compact"] = SlashCommand(...)
   → 返回 compact 本身（函数没变）

④ 之后每个 @registry.command 装饰的函数都重复③

⑤ KimiSoul 初始化时：
   commands = soul_slash_registry.list_commands()
   → 返回 registry._commands 里所有的 SlashCommand 对象

⑥ 用户输入 "/compact keep foo"：
   parse_slash_command_call("/compact keep foo")
   → 返回 SlashCommandCall(name="compact", args="keep foo")

   command = self._slash_command_map["compact"]
   → 找到 SlashCommand(name="compact", func=<compact函数>)

   command.func(self, "keep foo")
   → 就是调用 compact(soul=self, args="keep foo")
```

---

### 六、一句话总结

`registry` 就是一个**字典的包装器**，`@registry.command` 装饰器的唯一作用是**在 Python 加载文件时，把函数 + 函数名自动存进字典里**。之后查找时按名字从字典取出函数再调用，就这么简单。装饰器机制看起来"魔法"，拆开来本质只是一次函数调用加一次字典写入。
