# KimiCLI 源码分析（三）：LaborMarket 共享机制详解

# "共享 LaborMarket"的真实含义

## 常见误解澄清

"动态子 Agent 共享 LaborMarket"这句话容易被误解为"动态子 Agent 能获取主 Agent"。这是错的。正确理解是：动态子 Agent 和主 Agent 共享的是**同一个 LaborMarket 对象**，而 LaborMarket 里存储的是**子 Agent**，不是主 Agent 本身。

---

## LaborMarket 的数据结构

```Python
class LaborMarket:
    def __init__(self):
        self.fixed_subagents: dict[str, Agent] = {}    # 固定子 Agent
        self.dynamic_subagents: dict[str, Agent] = {}  # 动态子 Agent

    @property
    def subagents(self) -> dict[str, Agent]:
        return {**self.fixed_subagents, **self.dynamic_subagents}
        # 返回所有子 Agent（固定+动态）的合并

```

LaborMarket 里存的是子 Agent，**不是主 Agent**。

---

## 启动流程中 LaborMarket 的构建过程

```Plain
1️⃣  创建 LaborMarket（空的）
   labor_market = LaborMarket()
   └─ fixed_subagents = {}
   └─ dynamic_subagents = {}

2️⃣  加载固定子 Agent（从 YAML）
   结果：labor_market.fixed_subagents = {"coder": Agent(...)}

3️⃣  恢复动态子 Agent（从 state.json）
   结果：labor_market.dynamic_subagents = {
       "test_debugger": Agent(...),
       "code_reviewer": Agent(...)
   }

4️⃣  创建主 Agent
   main_agent = Agent(
       runtime=Runtime(
           labor_market=labor_market,  # 持有 LaborMarket
           ...
       )
   )

```

主 Agent 持有 LaborMarket，但主 Agent 本身不在 LaborMarket 里。

---

## 三种 Agent 各自看到的视角

**主 Agent**：能看到 LaborMarket 里的所有子 Agent，可以通过 Task 工具调用任何一个。

**动态子 Agent（test_debugger）**：和主 Agent 共享同一个 LaborMarket 对象，因此也能看到所有同级 Agent（包括其他动态子 Agent 和固定子 Agent），可以通过 Task 工具调用它们。但**看不到主 Agent**——主 Agent 根本不在 LaborMarket 里。

**固定子 Agent（coder）**：拥有自己独立的隔离 LaborMarket（空的），看不到任何其他 Agent，完全封闭。

```Plain
主 Agent 视角：
  runtime.labor_market.subagents = {
      "coder": Agent(...),           # 固定子 Agent
      "test_debugger": Agent(...),   # 动态子 Agent
      "code_reviewer": Agent(...),   # 动态子 Agent
  }

动态子 Agent（test_debugger）视角（共享同一个 LaborMarket）：
  runtime.labor_market.subagents = {
      "coder": Agent(...),           # ✅ 可见
      "test_debugger": Agent(...),   # ✅ 自己
      "code_reviewer": Agent(...),   # ✅ 可见
      # ❌ 主 Agent 不在这里
  }

固定子 Agent（coder）视角（独立隔离的 LaborMarket）：
  runtime.labor_market.subagents = {}  # 空！看不到任何 Agent

```

---

## Task 工具如何使用 LaborMarket

```Python
# src/kimi_cli/tools/multiagent/task.py
class Task(CallableTool2[Params]):
    def __init__(self, runtime: Runtime):
        self._labor_market = runtime.labor_market  # 得到 LaborMarket

    async def __call__(self, params: Params) -> ToolReturnValue:
        subagents = self._labor_market.subagents   # 查询所有子 Agent

        if params.subagent_name not in subagents:
            return ToolError("Subagent not found")

        agent = subagents[params.subagent_name]    # 获取指定子 Agent
        # ... 启动这个 Agent

```

因为动态子 Agent 共享 LaborMarket，所以它的 Task 工具也能从 LaborMarket 里找到所有同级子 Agent，从而实现动态子 Agent 之间的相互调用。

---

## 为什么这样设计

**固定子 Agent 隔离**：固定子 Agent 从 sub.yaml 加载，是一个"完整的独立系统"，有自己的配置和子 Agent，不应该访问主 Agent 的其他子 Agent。

**动态子 Agent 共享**：动态子 Agent 通过 CreateSubagent 工具在运行时创建，处于同一个"会话作用域"下，可能需要互相协作。比如 `test_debugger` 可以通过 Task 工具调用 `code_reviewer` 来进行代码审查，这正是共享 LaborMarket 所赋予的能力。

---

## 一句总结

**"共享 LaborMarket"的真实含义：动态子 Agent 可以通过 Task 工具调用其他同级子 Agent，而不是能获取主 Agent。主 Agent 根本不存在于 LaborMarket 中**。

---

# KimiSoul 初始化三组件：steer_queue、slash_commands、slash_command_map

## 代码位置

```python
# KimiSoul.__init__() 第 123-126 行

self._steer_queue: asyncio.Queue[str | list[ContentPart]] = asyncio.Queue()

self._slash_commands = self._build_slash_commands()
self._slash_command_map = self._index_slash_commands(self._slash_commands)
```

---

## 第123行：`_steer_queue`

### 含义

"Steer"（转向）是指在 Agent 执行过程中，用户**实时干预**正在进行的任务。`_steer_queue` 就是接收这些实时干预消息的异步队列。

```python
asyncio.Queue[str | list[ContentPart]]
# 异步队列（FIFO）
# 可存储字符串或 ContentPart 列表
# 用于实时消息注入
```

### 工作流程

```Plain
Agent Step 1: 正在执行任务 A
  │
  ├─ 用户在 Web UI 发送了一条新消息
  │  └─ steer() 方法将消息放入 _steer_queue
  │
Agent Step 2: 继续执行...
  │
  └─ Agent 循环检查 _steer_queue
     └─ 发现有消息 → 停止当前任务，处理用户指令
```

### 具体实现

```python
# 用户发送实时消息时
def steer(self, content: str | list[ContentPart]) -> None:
    self._steer_queue.put_nowait(content)  # 立即加入队列（非阻塞）

# Agent 循环中消费队列
async def _consume_pending_steers(self) -> bool:
    consumed = False
    while not self._steer_queue.empty():
        content = self._steer_queue.get_nowait()
        await self._inject_steer(content)  # 注入到对话中
        consumed = True
    return consumed

# 如果有 steer 消息被注入，强制 Agent 再执行一步 LLM 推理
if step_outcome.stop_reason == "no_tool_calls" and has_steers:
    continue  # 强制继续执行
```

### Steer 如何注入对话

`_inject_steer` 会在对话历史中插入一个**虚拟的工具调用对**，让 Agent 看起来像是调用了一个名为 `_steer` 的工具，然后收到了用户的实时指令：

```python
async def _inject_steer(self, content: str | list[ContentPart]) -> None:
    steer_id = f"steer_{uuid4().hex[:8]}"
    await self._context.append_message([
        Message(
            role="assistant",
            content=[],
            tool_calls=[ToolCall(id=steer_id,
                                 function=ToolCall.FunctionBody(name="_steer", ...))],
        ),
        Message(
            role="tool",
            content=[system(f"The user has sent a real-time instruction:\n\n{text}")],
            tool_call_id=steer_id,
        ),
    ])
```

对话历史里多了一个虚拟轮次，Agent 自然地"看到"了用户的新指令，无需打断正在进行的推理循环。

---

## 第125行：`_build_slash_commands()`

### 含义

收集所有可用的斜杠命令，格式为 `/<command>`，例如 `/skill:code_review`、`/flow:decision`、`/help`。

### 实现逻辑

```python
def _build_slash_commands(self) -> list[SlashCommand[Any]]:
    # 1. 从全局 registry 获取内置命令
    commands: list[SlashCommand[Any]] = list(soul_slash_registry.list_commands())
    seen_names = {cmd.name for cmd in commands}

    # 2. 添加 Skill 类的命令（前缀 "skill:"）
    for skill in self._runtime.skills.values():
        if skill.type not in ("standard", "flow"):
            continue
        name = f"{SKILL_COMMAND_PREFIX}{skill.name}"  # e.g. "skill:code_review"
        if name in seen_names:
            continue
        commands.append(SlashCommand(
            name=name,
            func=self._make_skill_runner(skill),
            description=skill.description or "",
            aliases=[],
        ))
        seen_names.add(name)

    # 3. 添加 Flow 类的命令（前缀 "flow:"）
    for skill in self._runtime.skills.values():
        if skill.type != "flow" or skill.flow is None:
            continue
        command_name = f"{FLOW_COMMAND_PREFIX}{skill.name}"
        runner = FlowRunner(skill.flow, name=skill.name)
        commands.append(SlashCommand(
            name=command_name,
            func=runner.run,
            description=skill.description or "",
            aliases=[],
        ))

    return commands
```

返回一个包含三类命令的列表：内置命令、动态生成的 Skill 命令、动态生成的 Flow 命令。

---

## 第126行：`_index_slash_commands()`

### 为什么需要索引

`_slash_commands` 是一个列表，查找时需要遍历（O(n)）。用户每次输入命令都要查找一次，把列表转成字典可以做到 O(1) 查找。

### 实现

```python
@staticmethod
def _index_slash_commands(
    commands: list[SlashCommand[Any]],
) -> dict[str, SlashCommand[Any]]:
    indexed: dict[str, SlashCommand[Any]] = {}
    for command in commands:
        indexed[command.name] = command       # 按名称索引
        for alias in command.aliases:
            indexed[alias] = command          # 按别名也索引
    return indexed
```

结果是一个字典：

```python
_slash_command_map = {
    "skill:code_review":    SlashCommand(...),
    "skill:test_generator": SlashCommand(...),
    "flow:decision":        SlashCommand(...),
    "/help":                SlashCommand(...),
    "cr":                   SlashCommand(...),  # 别名也会被索引
}
```

### 使用方式

```python
def _find_slash_command(self, name: str) -> SlashCommand[Any] | None:
    return self._slash_command_map.get(name)  # O(1) 查找
```

---

## 完整执行流程

```Plain
用户输入 "/skill:code_review <代码>"
  ↓
parse_slash_command_call() 解析
  └─ 返回 { name: "skill:code_review", args: "<代码>" }
  ↓
_find_slash_command("skill:code_review")
  └─ 在 _slash_command_map 中 O(1) 查找，命中
  ↓
command.func(self, "<代码>")
  └─ 执行 _make_skill_runner 返回的函数
  └─ Skill 开始运行
```

---

## 三行代码总结

这三行代码为 Agent 的交互和命令执行搭建了基础设施：`_steer_queue` 负责在 Agent 运行时接收实时干预消息；`_slash_commands` 收集所有可用斜杠命令（内置 + Skill + Flow）；`_slash_command_map` 把命令列表转为字典，供 O(1) 快速查找。

---

# `_build_slash_commands()` 函数详解

这个函数的目的是**收集所有可用的斜杠命令**，来源有三类：内置命令（Soul 级别）、Skill 命令（standard/flow 类型）、Flow 命令（Prompt Flow）。

---

## 第1部分：初始化 + 收集内置命令

```python
commands: list[SlashCommand[Any]] = list(soul_slash_registry.list_commands())
seen_names = {cmd.name for cmd in commands}
```

`soul_slash_registry` 是一个全局的 `SlashCommandRegistry`（定义在 `src/kimi_cli/soul/slash.py`），负责注册 Soul 内置的斜杠命令，比如 `/help`、`/exit`、`/undo` 等系统级命令。`list_commands()` 获取所有已注册的内置命令。`seen_names` 维护一个已注册命令名的集合，**防止命名冲突**——同名命令会被跳过并记录警告日志。

---

## 第2部分：注册 Skill 命令

```python
for skill in self._runtime.skills.values():
    if skill.type not in ("standard", "flow"):
        continue
    name = f"{SKILL_COMMAND_PREFIX}{skill.name}"  # e.g. "skill:refactor-code"
    if name in seen_names:
        logger.warning(...)
        continue
    commands.append(
        SlashCommand(
            name=name,
            func=self._make_skill_runner(skill),
            description=skill.description or "",
            aliases=[],
        )
    )
    seen_names.add(name)
```

**类型过滤**：只处理 `type` 为 `"standard"` 或 `"flow"` 的 Skill。`"standard"` 是普通技能文件（`.md`/`.txt`），加载后作为用户提示注入 Agent；`"flow"` 是包含 Prompt Flow 的特殊技能。

**命名规则**：`skill:{skill_name}`，例如 `/skill:refactor-code`、`/skill:debug-python`。

`**_make_skill_runner(skill)**`** 的实现**：

```python
def _make_skill_runner(self, skill: Skill) -> Callable[[KimiSoul, str], Awaitable[None]]:
    async def _run_skill(soul: KimiSoul, args: str, *, _skill: Skill = skill) -> None:
        skill_text = await read_skill_text(_skill)  # 读取 Skill 的 .md/.txt 文件
        if skill_text is None:
            wire_send(TextPart(text=f'Failed to load skill.'))
            return
        extra = args.strip()
        if extra:
            skill_text = f"{skill_text}\n\nUser request:\n{extra}"  # 追加用户参数
        await soul._turn(Message(role="user", content=skill_text))
    _run_skill.__doc__ = skill.description
    return _run_skill
```

这个闭包用 `_skill=skill` 作为默认参数**捕获当前 Skill 对象**（避免循环变量问题）。当用户执行 `/skill:refactor-code some args` 时，函数会加载 Skill 文件内容，把用户提供的额外参数追加到末尾，然后将完整文本作为新用户消息发送给 Agent（`await soul._turn(...)`）。

---

## 第3部分：注册 Flow 命令

```python
for skill in self._runtime.skills.values():
    if skill.type != "flow":
        continue
    if skill.flow is None:
        logger.warning("Flow skill {name} has no flow; skipping", name=skill.name)
        continue
    command_name = f"{FLOW_COMMAND_PREFIX}{skill.name}"  # e.g. "flow:auto-refactor"
    if command_name in seen_names:
        continue
    runner = FlowRunner(skill.flow, name=skill.name)
    commands.append(
        SlashCommand(
            name=command_name,
            func=runner.run,
            description=skill.description or "",
            aliases=[],
        )
    )
    seen_names.add(command_name)
```

**第二次遍历**：这次只关注 `type == "flow"` 的 Skill，通过 `skill.flow` 字段获取 Flow 数据结构。

**命名规则**：`flow:{skill_name}`，例如 `/flow:auto-refactor`。

`**FlowRunner**`：

```python
class FlowRunner:
    def __init__(self, flow: Flow, *, name: str | None = None,
                 max_moves: int = DEFAULT_MAX_FLOW_MOVES) -> None:
        self._flow = flow
        self._name = name
        self._max_moves = max_moves

    async def run(self, soul: KimiSoul, args: str) -> None:
        # 遍历流程图：执行任务节点 → 到达决策节点 → 等待 Agent 选择 CONTINUE/STOP
        ...
```

FlowRunner 封装了一个有向图（FlowNode/FlowEdge），执行时按节点顺序推进，在决策节点等待 Agent 判断走哪条边，直到到达终点或超过最大步数。

---

## 完整执行流程

```Plain
用户输入 "/skill:refactor-code <args>"
  ↓
查找 _slash_command_map["skill:refactor-code"]，命中
  ↓
调用 _make_skill_runner 返回的 _run_skill(soul, "<args>")
  ↓
读取 Skill 文件内容 + 追加用户参数
  ↓
await soul._turn(Message(...)) → Agent 处理 Skill 文本

用户输入 "/flow:auto-refactor"
  ↓
查找 _slash_command_map["flow:auto-refactor"]，命中
  ↓
调用 FlowRunner.run(soul, "")
  ↓
遍历 Flow 图：任务节点 → 决策节点 → CONTINUE/STOP
  ↓
循环或结束
```

---

## 核心设计思想

`seen_names` 集合防止命名冲突，同名命令只注册一次。用 `_skill=skill` 默认参数在循环中正确捕获当前 Skill 对象（经典的 Python 闭包陷阱规避写法）。`SlashCommand` 统一了内置命令、Skill 命令、Flow 命令三种来源的接口，调用方只需关心 `func(soul, args)` 签名。两个循环分离遍历——虽然都扫描 `self._runtime.skills`，但通过类型过滤各司其职，代码意图清晰。

---

# `_make_skill_runner()` 详解

## 函数签名

```python
def _make_skill_runner(self, skill: Skill) -> Callable[[KimiSoul, str], None | Awaitable[None]]:
```

这是一个**工厂函数**（Factory Pattern），输入一个 `Skill` 对象，返回一个可调用对象（签名为 `(KimiSoul, str) -> None | Awaitable[None]`），也就是一个**闭包**。

---

## 为什么需要工厂函数？Python 闭包陷阱

假设直接在循环里定义函数（**错误的方式**）：

```python
# ❌ 错误：循环变量问题
for skill in self._runtime.skills.values():
    async def _run_skill(soul: KimiSoul, args: str) -> None:
        skill_text = await read_skill_text(skill)  # skill 是循环变量！
    commands.append(SlashCommand(func=_run_skill, ...))
```

问题在于：当 `/skill:xxx` 被执行时，`_run_skill` 函数会去查找 `skill` 变量，但此时循环已经结束，`skill` 指向**最后一个** Skill 对象，所有命令都会错误地执行同一个 Skill。

---

## 解决方案：默认参数捕获

```python
def _make_skill_runner(self, skill: Skill) -> ...:
    async def _run_skill(soul: KimiSoul, args: str, *, _skill: Skill = skill) -> None:
        #                                              ↑ 默认参数在函数定义时被计算
        skill_text = await read_skill_text(_skill)
        ...
    return _run_skill
```

Python 函数的**默认参数在函数定义时被计算**，而非调用时。当 `_make_skill_runner(python_skill)` 被调用时，`_run_skill` 里的 `_skill=python_skill` 立刻被固定——即使后续循环继续，这个函数永远指向 `python_skill`。

```Plain
# 循环第1次：skill = python_skill
_run_skill_1 = _make_skill_runner(python_skill)  → _skill=python_skill（已固定）

# 循环第2次：skill = javascript_skill
_run_skill_2 = _make_skill_runner(javascript_skill)  → _skill=javascript_skill（已固定）

# 执行 /skill:python 时，调用 _run_skill_1，正确！
```

---

## 函数体逐行讲解

### 第1步：读取 Skill 文件

```python
skill_text = await read_skill_text(_skill)
```

`read_skill_text()` 是异步函数，读取 Skill 目录下的 `SKILL.md` 文件内容（路径如 `~/.agents/skills/python-refactor/SKILL.md`）。

### 第2步：错误处理

```python
if skill_text is None:
    wire_send(TextPart(text=f'Failed to load skill "/{SKILL_COMMAND_PREFIX}{_skill.name}".'))
    return
```

如果文件不存在或读取失败，`read_skill_text()` 返回 `None`，通过 `wire_send()` 发送错误消息到 UI，然后直接返回。

### 第3步：追加用户参数

```python
extra = args.strip()
if extra:
    skill_text = f"{skill_text}\n\nUser request:\n{extra}"
```

`args` 是用户在斜杠命令后面输入的内容。例如 `/skill:refactor-code optimize this loop`，此时 `args = "optimize this loop"`，会被追加到 Skill 文本末尾：

```Plain
# 原始 Skill 文本
"You are a Python expert. Help refactor code."

# 最终传给 Agent 的文本
"You are a Python expert. Help refactor code.

User request:
optimize this loop"
```

### 第4步：发送给 Agent

```python
await soul._turn(Message(role="user", content=skill_text))
```

`soul._turn()` 处理一条新用户消息，将组合后的 `skill_text` 作为 `"user"` 角色消息发送给 Agent。

### 最后：绑定文档字符串

```python
_run_skill.__doc__ = skill.description
return _run_skill
```

把 Skill 的描述绑定为函数的 docstring，Shell UI 显示帮助时可以看到描述。

---

## 完整数据流

```Plain
用户输入 "/skill:refactor-code optimize this loop"
  ↓
KimiSoul 解析：command_name="skill:refactor-code", args="optimize this loop"
  ↓
_slash_command_map["skill:refactor-code"] → 找到对应 SlashCommand
  ↓
_run_skill(soul, "optimize this loop")
  ├─ read_skill_text(_skill) → 读取 SKILL.md
  ├─ extra = "optimize this loop"
  ├─ skill_text += "\n\nUser request:\noptimize this loop"
  └─ soul._turn(Message(role="user", content=skill_text))
       ↓
      Agent 接收消息并处理，生成响应发回 UI
```

---

## 为什么用闭包而不是类

用类也能实现（`class SkillRunner` + `__call__`），但闭包更简洁、轻量，且返回类型 `Callable[[KimiSoul, str], None | Awaitable[None]]` 表意明确，是 Python 函数式编程的惯用写法。

---

## 总结

| 概念 | 说明 |
| --- | --- |
| 工厂函数 | `_make_skill_runner()` 每次调用返回一个新的 `_run_skill` 函数 |
| 闭包陷阱 | 循环变量在调用时才求值，导致所有函数指向同一个变量 |
| 默认参数技巧 | `_skill: Skill = skill` 在函数定义时固定值，规避循环变量陷阱 |
| wire_send | 将消息发送到 UI 层的工具函数 |
| soul._turn | KimiSoul 处理一条新用户消息的入口方法 |

---

# Flow 执行机制详解：以 PR 提交 Flow 为例

## Flow 结构

```Plain
A (BEGIN)
  ↓
B (Decision) ← "当前分支有没有 dirty change？"
  ├─ [有]   → D (END)
  └─ [没有] → n1 (Task)
                ↓
             n2 (Task)
                ↓
             D (END)
```

节点说明：A 是流程起点（BEGIN）；B 是决策节点，询问是否有脏改动；n1 是 Task 节点，确保分支独立于 main；n2 是 Task 节点，创建并提交 PR；D 是终点（END）。

---

## 逐步执行过程

### 初始化

```python
current_id = self._flow.begin_id  # 'A'
moves = 0
total_steps = 0
```

### 第1轮：BEGIN 节点（A）

```python
node = self._flow.nodes['A']   # kind='begin'
edges = self._flow.outgoing['A']  # [FlowEdge(src='A', dst='B')]

if node.kind == "begin":
    current_id = edges[0].dst  # current_id = 'B'
    continue  # 跳过，不执行任何任务
```

BEGIN 节点不执行任何任务，直接跳到节点 B。

---

### 第2轮：Decision 节点（B）

进入 `_execute_flow_node()`，先构建提示词：

```python
# _build_flow_prompt() 针对 decision 节点
lines = [
    '当前分支有没有 dirty change？',
    '',
    'Available branches:',
    '- 有',
    '- 没有',
    '',
    'Reply with a choice using <choice>...</choice>.',
]
base_prompt = '\n'.join(lines)
```

将提示词发送给 Agent（`_flow_turn()`），Agent 执行 shell 命令检查 git 状态后回答：

```Plain
The current branch has no dirty changes.<choice>没有</choice>
```

解析 Agent 的选择：

```python
choice = parse_choice(result.final_message.extract_text(" "))
# choice = "没有"

next_id = self._match_flow_edge(edges, choice)
# 匹配 label == "没有" 的边
# next_id = 'n1'
```

返回 `('n1', 15)`，更新 `moves=1, total_steps=15, current_id='n1'`。

---

### 第3轮：Task 节点（n1）

```python
node = self._flow.nodes['n1']
# label='确保当前分支是一个不同于 main 的独立分支', kind='task'
edges = self._flow.outgoing['n1']  # [FlowEdge(src='n1', dst='n2')]
```

`_build_flow_prompt()` 对 task 节点直接返回 `node.label`，发给 Agent 执行。Agent 验证分支后回答 "Branch verification successful."，Task 节点直接返回唯一出边目标：

```python
if node.kind != "decision":
    return edges[0].dst, steps_used  # ('n2', 20)
```

更新 `moves=2, total_steps=35, current_id='n2'`。

---

### 第4轮：Task 节点（n2）

```python
node = self._flow.nodes['n2']
# label='根据当前分支相对于 main 分支的修改，push 并提交一个 PR...', kind='task'
edges = self._flow.outgoing['n2']  # [FlowEdge(src='n2', dst='D')]
```

Agent 执行 `gh` 命令创建 PR，成功后返回 `('D', 25)`。更新 `moves=3, total_steps=60, current_id='D'`。

---

### 第5轮：END 节点（D）

```python
node = self._flow.nodes['D']  # kind='end'

if node.kind == "end":
    logger.info("Agent flow reached END node D")
    return  # 流程结束
```

---

## 完整执行轨迹

| 轮数 | 节点 | 类型 | 操作 | 下一节点 | moves | total_steps |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | A | begin | 跳过 | B | 0 | 0 |
| 2 | B | decision | Agent 回答"没有" | n1 | 1 | 15 |
| 3 | n1 | task | 验证分支独立性 | n2 | 2 | 35 |
| 4 | n2 | task | 创建并提交 PR | D | 3 | 60 |
| 5 | D | end | 到达终点，返回 | - | - | - |

---

## 关键设计要点

**BEGIN 节点**：只标记入口，不执行任何任务，必须有一条出边连到第一个实际节点。

**Decision 节点**：构建包含所有可选分支的提示词发给 Agent，解析 `<choice>...</choice>` 标签匹配出边。如果回答无法解析，修改提示词重试，不增加 `moves` 计数。

**Task 节点**：直接将 `node.label` 作为任务发给 Agent，完成后无条件走唯一出边，不需要 Agent 做决策。

**两种计数器**：`moves` 统计节点执行数（防止无限循环），`total_steps` 统计 LLM token 总消耗（监控成本）。

---

## 一句总结

**Flow 执行是一个 while 循环：每轮取当前节点，BEGIN 节点直接跳转，Task 节点执行任务后走唯一出边，Decision 节点让 Agent 做选择后走对应出边，END 节点退出循环。整个过程由节点类型驱动，Agent 只在需要决策的地方介入**。

---

# `run_wire_stdio()` 详解：Wire 服务器模式

## KimiCLI 的多种运行模式

```Plain
run_shell()       → 本地 TUI Shell UI
run_print()       → 命令行输出模式（JSON/Plain）
run_acp()         → ACP（Agent Call Protocol）服务器
run_wire_stdio()  → Wire 协议服务器（通过 stdio）  ← 本章
run()             → 原生 Python 接口（返回 Generator）
```

---

## 函数本体

```python
async def run_wire_stdio(self) -> None:
    """Run the Kimi Code CLI instance as Wire server over stdio."""
    from kimi_cli.wire.server import WireServer

    async with self._env():
        server = WireServer(self._soul)
        await server.serve()
```

`**self._env()**` 是异步上下文管理器，负责保存当前工作目录、切换到 session 的工作目录、设置 OAuth 刷新机制，完成后恢复原工作目录。`**WireServer(self._soul)**` 创建服务器实例，传入 `KimiSoul` 对象。`**await server.serve()**` 启动服务器，开始监听 stdio，持续运行直到被中断。

---

## WireServer.serve() 详解

### 初始化 stdio 流

```python
self._reader, self._writer = await acp.stdio_streams(limit=STDIO_BUFFER_LIMIT)
```

`acp.stdio_streams()` 来自 ACP（Agent Call Protocol）库，创建标准输入/输出的异步包装。`_reader` 读取客户端发来的消息，`_writer` 写出发往客户端的消息，`limit=100MB` 防止缓冲区无限增长。

### 启动三个并发任务

```python
self._write_task = asyncio.create_task(self._write_loop())
stop_event = asyncio.Event()
read_task = asyncio.create_task(self._read_loop())
stop_task = asyncio.create_task(stop_event.wait())
```

三个任务各司其职：`_write_loop` 持续从发送队列读取消息并写入 stdout；`_read_loop` 持续从 stdin 读取客户端消息、解析 JSON-RPC、分发给 Soul；`stop_task` 等待 Ctrl+C 或其他中止信号。

### 主循环等待事件

```python
done, pending = await asyncio.wait(
    {read_task, stop_task},
    return_when=asyncio.FIRST_COMPLETED,
)
if stop_event.is_set():
    if self._cancel_event is not None:
        self._cancel_event.set()  # 通知 Soul 停止
    if not read_task.done():
        read_task.cancel()
elif read_task in done:
    read_task.result()  # 传播异常
```

同时等待两个任务中的任何一个完成。收到 Ctrl+C 时，通知 Soul 停止并取消 read_task；read_task 正常结束时，取 result 传播任何异常。

### 最终清理

```python
finally:
    remove_sigint()          # 移除信号处理器
    for task in pending:
        task.cancel()
        await task
    await self._shutdown()   # 最终清理
```

---

## 关键组件：`_read_loop()` 和 `_write_loop()`

```python
# _read_loop：从 stdin 读取并分发
async def _read_loop(self) -> None:
    while True:
        raw_line = await self._reader.readline()
        if not raw_line:
            break  # stdin 关闭，退出
        line = raw_line.decode("utf-8", errors="replace").strip()
        # 解析 JSON-RPC，分发给 Soul 或本地处理器

# _write_loop：从队列读取并写入 stdout
async def _write_loop(self) -> None:
    while True:
        msg = await self._write_queue.get()
        self._writer.write(msg.model_dump_json().encode("utf-8") + b"\n")
        await self._writer.drain()
```

---

## 消息流向

```Plain
IDE / 外部 UI
    │  ↑
    │  │  JSON-RPC over stdio
    ↓  │
┌──────────────────────────────┐
│         WireServer           │
│                              │
│  stdin → _read_loop()        │
│               ↓              │
│          分发给 Soul          │
│               ↓              │
│  stdout ← _write_loop()      │
│               ↑              │
│         Soul 推送事件         │
└──────────────────────────────┘
```

---

## 实际消息示例

**客户端发送提示词**：

```json
{"jsonrpc":"2.0","id":"1","method":"run","params":{"prompt":"写一个 Python 函数"}}
```

**服务器推送事件流**：

```json
{"type":"turnBegin","payload":{"userInput":"写一个 Python 函数"}}
{"type":"textPart","payload":{"text":"好的，我来写一个..."}}
{"type":"toolCall","payload":{"toolName":"shell","params":{...}}}
{"type":"turnEnd","payload":{}}
```

---

## 完整交互流程

```Plain
IDE 启动 kimi --wire-stdio
  ↓
WireServer 启动，_read_loop / _write_loop 并发运行
  ↓
IDE 发送 run 请求
  ↓
Soul 执行任务，持续推送事件到 _write_queue
  ↓
_write_loop 将事件写入 stdout，IDE 实时显示进度
  ↓
Soul 遇到需要批准的工具调用 → 发送 ApprovalRequest
  ↓
IDE 弹出对话框，用户确认 → 发送 ApprovalResponse
  ↓
Soul 继续执行，最终发送 turnEnd
  ↓
IDE 关闭或发送下一个请求 → WireServer 优雅关闭
```

---

## 为什么需要 Wire 模式

Wire 模式相比其他模式的优势：实时双向通信（客户端和服务器可以异步交互）、事件流（服务器主动推送进度）、JSON-RPC 标准（易于集成）、支持工具调用审批（某些操作需要用户确认）。这使它成为 Web UI、IDE 插件、第三方工具集成 Kimi CLI 的首选方式。

---

## 一句总结

`**run_wire_stdio()**`** 将 Kimi CLI 变成一个 JSON-RPC 服务器：三个并发任务分别负责读取客户端请求、推送 Soul 事件、监听中止信号，通过 stdio 管道实现与外部 UI 的实时双向通信**。

---

# `_env()` 异步上下文管理器详解

## 什么是异步上下文管理器

`@contextlib.asynccontextmanager` 装饰器将一个生成器函数转换成上下文管理器：`yield` 之前的代码在 `__aenter__` 中执行，`yield` 之后（`finally`）的代码在 `__aexit__` 中执行。

---

## 逐行讲解

```python
@contextlib.asynccontextmanager
async def _env(self) -> AsyncGenerator[None]:
    original_cwd = KaosPath.cwd()
    await kaos.chdir(self._runtime.session.work_dir)
    try:
        warnings.filterwarnings("ignore", category=DeprecationWarning)
        async with self._runtime.oauth.refreshing(self._runtime):
            yield
    finally:
        await kaos.chdir(original_cwd)
```

### 第1行：保存原工作目录

```python
original_cwd = KaosPath.cwd()
```

`KaosPath.cwd()` 获取当前工作目录，返回一个 `KaosPath` 对象（来自 `kaos` 库，支持本地和远程路径），记录进入 `_env()` 之前的目录以便后续恢复。

### 第2行：切换到 Session 的工作目录

```python
await kaos.chdir(self._runtime.session.work_dir)
```

`session.work_dir` 是 Agent 应该在其中执行任务的项目目录，例如 `/Users/thosor/Desktop/kimi-cli`。切换后，所有相对路径操作都相对于这个目录。

### 第3行：忽略弃用警告

```python
warnings.filterwarnings("ignore", category=DeprecationWarning)
```

`dateparser` 库可能发出 `DeprecationWarning`，这行过滤掉这些警告，避免污染日志或 stderr。

### 第4-5行：OAuth 刷新上下文

```python
async with self._runtime.oauth.refreshing(self._runtime):
    yield
```

这是最关键的部分。`refreshing()` 的实现：

```python
@asynccontextmanager
async def refreshing(self, runtime: Runtime) -> AsyncIterator[None]:
    stop_event = asyncio.Event()

    async def _runner() -> None:
        try:
            while True:
                try:
                    await asyncio.wait_for(
                        stop_event.wait(),
                        timeout=REFRESH_INTERVAL_SECONDS,  # 如 3600 秒
                    )
                    return  # stop_event 被设置，退出
                except TimeoutError:
                    pass  # 超时 → 继续循环，执行刷新
                try:
                    await self.ensure_fresh(runtime)  # 刷新 token
                except Exception as exc:
                    logger.warning("Failed to refresh OAuth token: {error}", error=exc)
        except asyncio.CancelledError:
            pass

    await self.ensure_fresh(runtime)      # 立即刷新一次
    refresh_task = asyncio.create_task(_runner())  # 启动后台刷新任务
    try:
        yield                              # ← 用户代码在这里执行
    finally:
        stop_event.set()
        refresh_task.cancel()
        with suppress(asyncio.CancelledError):
            await refresh_task
```

**时间线**：

```Plain
T=0     进入 refreshing()
        ├─ 立即调用 ensure_fresh() → 刷新 token
        └─ 启动后台任务 _runner()

T=0~结束 用户代码执行
        └─ 后台并发运行：
           ├─ 等待 3600s 超时
           ├─ T=3600：调用 ensure_fresh() 刷新
           └─ 继续等待...

T=结束   用户代码完成
        ├─ 设置 stop_event
        ├─ 取消 _runner()
        └─ 等待任务结束
```

### finally 块：恢复原工作目录

```python
finally:
    await kaos.chdir(original_cwd)
```

无论正常完成、抛出异常还是收到中断信号，`finally` 块都会执行，确保工作目录被正确恢复，不污染其他代码。

---

## 完整执行流程

```Plain
async with self._env():

1. 保存 original_cwd = "/Users/thosor"
2. CWD → "/Users/thosor/Desktop/kimi-cli"
3. 忽略 DeprecationWarning
4. 立即刷新 OAuth token
5. 启动后台刷新任务（每 3600s 刷新）
6. yield → 用户代码执行
   ├─ Agent 在 kimi-cli 目录中工作
   ├─ 所有相对路径都基于此目录
   └─ token 自动刷新，长时间运行不过期
7. finally：停止刷新任务，CWD → "/Users/thosor"
```

---

## 为什么需要这个上下文管理器

| 功能 | 作用 |
| --- | --- |
| 工作目录管理 | 确保 Agent 在正确的项目目录中执行，相对路径操作正确 |
| OAuth token 刷新 | 长时间运行的 Agent 自动刷新 token，避免过期失效 |
| 异常安全 | 即使发生异常，也能恢复到原始工作目录 |
| 隔离性 | 每次调用独立管理资源，不影响其他并发任务 |
| 日志洁净 | 过滤无关的弃用警告 |

---

## 一句总结

`**_env()**`** 是一个资源管理上下文：进入时切换工作目录并启动 OAuth 后台刷新，退出时（无论正常或异常）恢复目录并停止刷新任务，为 Agent 的整个运行周期提供正确的执行环境**。

---

# KAOS 详解：Kimi Agent Operating System

## 是什么

**KAOS**（Kimi Agent Operating System）是文件系统和命令执行的**抽象层**，让 Kimi CLI 通过统一接口与操作系统交互，而不直接调用 `os` / `pathlib` / `subprocess`。

```
Kimi Code CLI
    ↓
KAOS 协议（统一接口）
    ↓
┌──────────────┐    ┌──────────────┐
│  LocalKaos   │    │  RemoteKaos  │
│（本地文件系统）│    │（SSH 远程系统）│
└──────────────┘    └──────────────┘
```

---

## 为什么需要 KAOS

直接用 Python 标准库只能操作本地：

```python
# ❌ 不灵活：只能本地
os.chdir('/some/path')
subprocess.run(['ls'])
```

用 KAOS 则可以运行时切换后端：

```python
# ✅ 灵活：支持本地和远程
await kaos.chdir(some_path)
process = await kaos.exec('ls')

# 切换后端，无需改代码
kaos.set_current_kaos(LocalKaos())
kaos.set_current_kaos(RemoteKaos(ssh_config))
```

---

## 核心组件

### 1. KaosPath —— 抽象路径对象

```python
p = KaosPath('/home/user/project')

p.name     # 'project'
p.parent   # KaosPath('/home/user')
p / 'src'  # KaosPath('/home/user/project/src')

KaosPath.cwd()   # 当前工作目录
KaosPath.home()  # 用户家目录
```

统一的路径 API，支持本地和远程，与 `pathlib.Path` 风格类似。

---

### 2. Kaos Protocol —— 抽象操作接口

```python
class Kaos(Protocol):
    name: str

    # 路径操作
    def getcwd(self) -> KaosPath
    async def chdir(self, path: StrOrKaosPath) -> None
    def gethome(self) -> KaosPath

    # 文件操作
    async def readtext(self, path, *, encoding='utf-8') -> str
    async def writetext(self, path, data, mode='w') -> int
    async def readbytes(self, path, n=None) -> bytes
    async def writebytes(self, path, data) -> int

    # 目录操作
    def iterdir(self, path) -> AsyncGenerator[KaosPath]
    def glob(self, path, pattern) -> AsyncGenerator[KaosPath]
    async def mkdir(self, path, parents=False, exist_ok=False) -> None

    # 命令执行
    async def exec(self, *args: str, env=None) -> KaosProcess

    # 其他
    async def stat(self, path) -> StatResult
```

---

### 3. LocalKaos —— 本地实现

```python
class LocalKaos:
    name = "local"

    class Process:
        """包装 asyncio.subprocess.Process"""
        stdin: AsyncWritable
        stdout: AsyncReadable
        stderr: AsyncReadable
        pid: int
        async def wait(self) -> int
        async def kill(self) -> None

    async def readtext(self, path, ...):
        async with aiofiles.open(path) as f:
            return await f.read()

    async def exec(self, *args, env=None):
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        return self.Process(proc)
```

底层用 `aiofiles` 做异步文件 I/O，用 `asyncio.create_subprocess_exec` 做异步进程管理。

---

### 4. 运行时切换机制

```python
# KAOS 用 contextvars 管理当前实现
def get_current_kaos() -> Kaos:
    return current_kaos.get()

def set_current_kaos(k: Kaos) -> Token:
    return current_kaos.set(k)

# 所有模块级函数都委托给当前实例
async def chdir(path):
    return await get_current_kaos().chdir(path)

async def readtext(path, **kwargs):
    return await get_current_kaos().readtext(path, **kwargs)
```

`contextvars` 保证了每个异步任务可以有独立的 KAOS 实例，互不干扰。

---

## 实际使用示例

### 本地模式（默认）

```python
kaos.set_current_kaos(LocalKaos())

cwd = kaos.getcwd()                  # /Users/thosor
await kaos.chdir('/tmp')
text = await kaos.readtext('file.txt')
proc = await kaos.exec('ls', '-la')
```

### 远程 SSH 模式

```python
kaos.set_current_kaos(RemoteKaos(host='server.com', user='admin'))

# 以下代码完全不变，但操作的是远程服务器
cwd = kaos.getcwd()                  # /root（服务器上）
text = await kaos.readtext('file.txt')  # 读远程文件
proc = await kaos.exec('ls', '-la')     # 执行远程命令
```

---

## 在 `_env()` 中的使用

```python
async def _env(self) -> AsyncGenerator[None]:
    original_cwd = KaosPath.cwd()                      # KAOS 获取当前目录
    await kaos.chdir(self._runtime.session.work_dir)   # KAOS 切换目录
    try:
        ...
        yield
    finally:
        await kaos.chdir(original_cwd)                 # KAOS 恢复目录
```

无论 Agent 运行在本地还是远程，这段代码完全不变。

---

## 核心价值

| 特性 | 意义 |
| --- | --- |
| 抽象 | Agent 不用关心文件在本地还是远程 |
| 灵活 | 支持多个后端（本地、SSH 等），运行时切换 |
| 可测试 | 可注入 mock KAOS 进行单元测试 |
| 异步 | 所有 I/O 都非阻塞，不卡 event loop |
| 一致性 | 统一 API，无论本地还是远程 |

---

## 一句总结

**KAOS 是 Kimi CLI 的操作系统抽象层：通过统一接口封装文件读写、路径操作和命令执行，底层可以是本地文件系统或 SSH 远程系统，运行时切换无需改代码**。
