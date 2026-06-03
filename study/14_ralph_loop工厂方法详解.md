# ralph_loop 工厂方法详解

先看 FlowNode 和 FlowEdge 的定义：

现在全清楚了，逐行讲：

---

## 整体：这个函数在做什么

`ralph_loop` 是一个**工厂方法**（`@staticmethod`），不需要 `FlowRunner` 实例就能调用。它的作用是：**把用户的 prompt 包装成一个固定结构的流程图，然后返回一个能跑这个图的 **`**FlowRunner**`。

---

## 第一步：数据准备

```python
prompt_content = list(user_message.content)
prompt_text = Message(role="user", content=prompt_content).extract_text(" ").strip()
```

- `user_message.content` 是 `list[ContentPart]`，可能包含文字、图片等混合内容
- `prompt_content` 复制一份，防止后续修改影响原始消息
- `prompt_text` 提取纯文本版本，因为 R2 节点的 label 必须是字符串（要拼到提示词里）

```python
total_runs = max_ralph_iterations + 1
if max_ralph_iterations < 0:
    total_runs = 1000000000000000  # effectively infinite
```

- `max_ralph_iterations=3` → `total_runs=4`（R1执行1次 + R2最多循环3次）
- `max_ralph_iterations=-1` → `total_runs` 设成天文数字，实际无限

---

## 第二步：构造流程图的节点和边

Flow 是一个**有向图**，由 `nodes`（节点）和 `outgoing`（出边）构成。节点有四种 kind：

| kind | 含义 |
| --- | --- |
| `"begin"` | 入口，不执行任何 LLM 调用，直接跳到第一条边 |
| `"end"` | 终点，流程结束 |
| `"task"` | 执行一次 LLM turn，然后跳到唯一的出边 |
| `"decision"` | 执行一次 LLM turn，根据 LLM 回复里的 `<choice>...</choice>` 决定走哪条边 |

```python
nodes = {
    "BEGIN": FlowNode(id="BEGIN", label="BEGIN", kind="begin"),
    "END":   FlowNode(id="END",   label="END",   kind="end"),
}
outgoing = {"BEGIN": [], "END": []}
```

先建好固定的入口和出口。

```python
nodes["R1"] = FlowNode(id="R1", label=prompt_content, kind="task")
```

R1 是 **task 节点**，label 就是用户原始消息（含图片等富内容），LLM 拿到这个 prompt 正常执行任务。

```python
nodes["R2"] = FlowNode(
    id="R2",
    label=(
        f"{prompt_text}. (You are running in an automated loop where the same "
        "prompt is fed repeatedly. Only choose STOP when the task is fully complete. "
        "...)"
    ),
    kind="decision",
)
```

R2 是 **decision 节点**，label 是修改版的 prompt，多了一段说明：

> "你在自动循环里，同一个 prompt 会反复喂给你。只有任务完全完成才选 STOP，不确定就选 CONTINUE。"

---

## 第三步：连接边

```python
outgoing["BEGIN"].append(FlowEdge(src="BEGIN", dst="R1", label=None))
outgoing["R1"].append(FlowEdge(src="R1", dst="R2", label=None))
outgoing["R2"].append(FlowEdge(src="R2", dst="R2", label="CONTINUE"))
outgoing["R2"].append(FlowEdge(src="R2", dst="END", label="STOP"))
```

画成图就是：

```Plain
BEGIN ──→ R1(task) ──→ R2(decision)
                            │
                  CONTINUE ↙↖ STOP
                           R2   END
```

- `BEGIN → R1`：无标签，begin 节点直接跳过去
- `R1 → R2`：无标签，task 节点执行完直接跳（只有一条出边）
- `R2 → R2`：标签 `"CONTINUE"`，**自环**，LLM 回复 CONTINUE 就再跑一次
- `R2 → END`：标签 `"STOP"`，LLM 回复 STOP 就结束

---

## 第四步：为什么 `max_moves = total_runs`

```python
flow = Flow(nodes=nodes, outgoing=outgoing, begin_id="BEGIN", end_id="END")
max_moves = total_runs
return FlowRunner(flow, max_moves=max_moves)
```

`FlowRunner.run()` 里有计数：

```python
if moves >= self._max_moves:
    raise MaxStepsReached(total_steps)
moves += 1
```

每次执行一个非 begin/end 节点就 `moves += 1`。整个流程最多会执行：

- R1 执行 1 次
- R2 执行最多 `max_ralph_iterations` 次

所以 `max_moves = total_runs = max_ralph_iterations + 1` 恰好是上限。

---

## 完整执行路径示例（`max_ralph_iterations=2`）

```Plain
moves=0: BEGIN → 直接跳 R1（begin节点不计数）
moves=0: R1 执行，LLM 正常跑任务 → moves=1，跳 R2
moves=1: R2 执行，LLM 说 CONTINUE → moves=2，跳 R2（自环）
moves=2: R2 执行，LLM 说 STOP → moves=3（但已到 END，不触发限制）→ 结束
                          或
moves=2: R2 执行，LLM 说 CONTINUE → moves=3 >= max_moves=3 → MaxStepsReached
```

## `FlowRunner.run()` 主循环逐块拆解

`ralph_loop` 构造好流程图并返回 `FlowRunner` 之后，真正跑起来的是 `FlowRunner.run()`。它是一个图遍历循环，逐块拆解如下。

---

### 第一块：防御性检查

```python
if args.strip():
    command = f"/{FLOW_COMMAND_PREFIX}{self._name}" if self._name else "/flow"
    logger.warning("Agent flow {command} ignores args: {args}", command=command, args=args)
    return
```

Flow 不接受额外参数。如果用户写了 `/flow:my-flow some args`，这里直接警告并返回，不执行任何东西。Ralph 模式调用时传的是 `""` 所以不触发这里。

---

### 第二块：初始化状态

```python
current_id = self._flow.begin_id   # 从 "BEGIN" 节点出发
moves = 0                           # 已执行的节点数（不含 begin/end）
total_steps = 0                     # LLM 累计调用的 tool 步数
```

三个变量各管一件事：`current_id` 是当前在图中的位置；`moves` 防止超过 `max_moves` 上限（Ralph 模式里等于 `total_runs`）；`total_steps` 累计 tool 调用步数，超出时抛 `MaxStepsReached`。

---

### 第三块：主循环

```python
while True:
    node = self._flow.nodes[current_id]
    edges = self._flow.outgoing.get(current_id, [])
```

每轮先把当前节点和它的出边取出来，然后按节点类型进入不同分支。

**分支一：到达终点**

```python
if node.kind == "end":
    logger.info("Agent flow reached END node {node_id}", node_id=current_id)
    return
```

正常结束，函数返回。对应 Ralph 模式里 LLM 选了 `STOP`。

**分支二：入口节点**

```python
if node.kind == "begin":
    if not edges:
        logger.error(...)
        return
    current_id = edges[0].dst
    continue
```

`begin` 节点本身不执行任何 LLM 调用，只是一个出发点，直接跳到第一条出边指向的节点。注意用的是 `continue` 而不是进入下面的逻辑，因此 `moves` **不递增**。

**分支三：task 或 decision 节点（核心）**

```python
if moves >= self._max_moves:
    raise MaxStepsReached(total_steps)
```

先检查上限再执行。如果已经跑了 `max_moves` 次还没结束，抛异常强制停止。

```python
next_id, steps_used = await self._execute_flow_node(soul, node, edges)
total_steps += steps_used
```

调用 `_execute_flow_node`，它会把节点的 `label` 作为 prompt 发给 LLM 跑一个 turn；如果是 `decision` 节点，解析 LLM 回复里的 `<choice>...</choice>` 决定走哪条边；返回 `(next_id, steps_used)`：下一个节点的 id + 这次 turn 用了多少步。

```python
if next_id is None:
    return
moves += 1
current_id = next_id
```

`next_id` 为 `None` 说明出了问题（比如工具被拒绝、LLM 没给出合法 choice），提前终止。正常情况计数 +1，移动到下一个节点，继续循环。

---

### 完整执行顺序（Ralph 模式 `max_ralph_iterations=2`）

```Plain
current_id="BEGIN", moves=0
  → kind=begin → current_id="R1", continue（moves不变）

current_id="R1", moves=0
  → moves(0) < max_moves(3)，执行 R1
  → LLM 跑任务，steps_used=5
  → next_id="R2", moves=1, current_id="R2"

current_id="R2", moves=1
  → moves(1) < max_moves(3)，执行 R2
  → LLM 说 CONTINUE，next_id="R2"
  → moves=2, current_id="R2"

current_id="R2", moves=2
  → moves(2) < max_moves(3)，执行 R2
  → LLM 说 STOP，next_id="END"
  → moves=3, current_id="END"

current_id="END"
  → kind=end → return  ✅ 正常结束

如果第三次 LLM 还说 CONTINUE：
  → next_id="R2", moves=3, current_id="R2"
  → moves(3) >= max_moves(3) → raise MaxStepsReached  ❌ 超限
```

---

### 一句话总结

这个函数就是一个**图的遍历循环**：沿着节点和边走，`begin`/`end` 节点只控制流向，`task`/`decision` 节点才真正调用 LLM，`moves` 计数确保不会无限跑下去。

## `_execute_flow_node()` 逐块拆解

`FlowRunner.run()` 遇到 `task`/`decision` 节点时，委托给 `_execute_flow_node()` 完成实际的 LLM 调用。它负责执行一个节点、解析 LLM 的回复，并返回下一步该去哪里。

---

### 函数签名和职责

```python
async def _execute_flow_node(
    self,
    soul: KimiSoul,
    node: FlowNode,
    edges: list[FlowEdge],
) -> tuple[str | None, int]:
```

传入当前节点和它的出边，执行这个节点对应的 LLM 调用，返回 `(下一个节点的id, 消耗的步数)`。如果出错返回 `(None, steps_used)`。

---

### 第一块：防御——没有出边

```python
if not edges:
    logger.error(...)
    return None, 0
```

正常的流程图每个非 end 节点都应该有出边。没有出边说明流程图配置有问题，直接返回 `None` 让上层停止。

---

### 第二块：构建 prompt 并初始化

```python
base_prompt = self._build_flow_prompt(node, edges)
prompt = base_prompt
steps_used = 0
```

`_build_flow_prompt` 根据节点类型生成不同的 prompt。`task` 节点直接返回 `node.label`（用户原始消息）；`decision` 节点在 label 后面追加可选分支说明：

```Plain
{label}

Available branches:
- CONTINUE
- STOP

Reply with a choice using <choice>...</choice>.
```

`base_prompt` 保存原始版本，后面重试时需要在它基础上追加提示。

---

### 第三块：内层 `while True` 重试循环

这个循环的目的是：如果 LLM 没有给出合法的 choice，就提醒它重试，直到给出合法答案为止。

每轮先执行一次 LLM turn：

```python
result = await self._flow_turn(soul, prompt)
steps_used += result.step_count
```

`_flow_turn` 调用 `soul._turn()`，让 LLM 执行一个完整的 turn（可能包含多次工具调用）。`step_count` 是这次 turn 里执行了多少步。

然后检查工具是否被用户拒绝：

```python
if result.stop_reason == "tool_rejected":
    logger.error("Agent flow stopped after tool rejection.")
    return None, steps_used
```

用户在工具调用审批时选了"拒绝"，整个流程停止。

**分支一：task 节点，直接返回**

```python
if node.kind != "decision":
    return edges[0].dst, steps_used
```

`task` 节点只有一条出边，不需要 LLM 做选择，执行完就直接跳到唯一的出边目标，不进入下面的 choice 解析逻辑。

**分支二：decision 节点，解析 **`**<choice>**`

```python
choice = (
    parse_choice(result.final_message.extract_text(" "))
    if result.final_message
    else None
)
```

从 LLM 最后一条消息里提取 `<choice>...</choice>` 标签的内容。比如 LLM 回复 `"我认为任务已经完成。<choice>STOP</choice>"`，提取出 `"STOP"`。

```python
next_id = self._match_flow_edge(edges, choice)
if next_id is not None:
    return next_id, steps_used
```

在出边里找标签等于 `choice` 的那条边，返回它的目标节点 id。找到了就正常返回。

**choice 无效时：追加提示重试**

```python
options = ", ".join(edge.label or "" for edge in edges)
logger.warning("Agent flow invalid choice. Got: {choice}. Available: {options}.", ...)
prompt = (
    f"{base_prompt}\n\n"
    "Your last response did not include a valid choice. "
    "Reply with one of the choices using <choice>...</choice>."
)
```

LLM 没给 `<choice>` 标签，或者给的值不在可选项里（比如给了 `MAYBE`），此时记一条 warning 日志，重组 prompt（原始 prompt + "你上次没给合法选项，请重来"），`continue` 回到 `while True` 顶部再跑一次。

---

### 整体执行流示意

```Plain
调用 _execute_flow_node(soul, R2_node, [CONTINUE边, STOP边])
  ↓
base_prompt = "任务描述...\nAvailable: CONTINUE, STOP\nReply with <choice>..."
  ↓
第1次 _flow_turn → LLM 回复 "我还需要继续工作"（没有 <choice> 标签）
  → choice = None
  → next_id = None（没匹配到）
  → 重组 prompt，追加 "你上次没给合法 choice"
  ↓
第2次 _flow_turn → LLM 回复 "继续。<choice>CONTINUE</choice>"
  → choice = "CONTINUE"
  → next_id = "R2"（匹配到 CONTINUE 边）
  → return ("R2", total_steps_used)
```

---

### 一句话总结

`_execute_flow_node` 执行一个流程节点：`task` 节点跑完直接返回唯一出口；`decision` 节点跑完后解析 LLM 的 `<choice>` 来决定走哪条边，如果 LLM 没给合法答案就追加提示重试，直到给出为止。

## `_build_flow_prompt()` 逐块拆解

`_execute_flow_node()` 在每次调用 LLM 之前，先调 `_build_flow_prompt` 把节点的 label 和出边信息组装成真正发给 LLM 的 prompt。

---

### 函数职责

把一个流程节点的 label + 出边信息**拼成发给 LLM 的 prompt**。返回类型是 `str | list[ContentPart]`，因为 `task` 节点可能包含图片等富内容，`decision` 节点只能是纯文本（要拼字符串）。

---

### 第一块：非 decision 节点直接返回

```python
if node.kind != "decision":
    return node.label
```

`task` 节点不需要 LLM 做选择，直接把 label 原样返回就行。label 可以是 `str` 或 `list[ContentPart]`（含图片的富内容），因此返回类型是 `str | list[ContentPart]`。

---

### 第二块：decision 节点——提取纯文本

```python
if not isinstance(node.label, str):
    label_text = Message(role="user", content=node.label).extract_text(" ")
else:
    label_text = node.label
```

`decision` 节点需要拼字符串，但 label 可能是 `list[ContentPart]`（富内容）。这里用 `extract_text(" ")` 把富内容里的文字部分提取出来，各部分用空格连接，得到纯 `str`。Ralph 模式里 R2 的 label 本身就是 `str`，走 `else` 分支，直接用。

---

### 第三块：收集所有出边的标签

```python
choices = [edge.label for edge in edges if edge.label]
```

过滤掉 label 为 `None` 的边（`task` 节点的出边没有标签），只保留有名字的选项。对于 Ralph 模式，R2 的两条出边标签分别是 `"CONTINUE"` 和 `"STOP"`，所以 `choices = ["CONTINUE", "STOP"]`。

---

### 第四块：拼接最终 prompt

```python
lines = [
    label_text,
    "",
    "Available branches:",
    *(f"- {choice}" for choice in choices),
    "",
    "Reply with a choice using <choice>...</choice>.",
]
return "\n".join(lines)
```

`*(f"- {choice}" for choice in choices)` 是**解包**语法，把生成器展开插入列表，等价于逐条写入 `"- CONTINUE"`、`"- STOP"`。最终 `"\n".join(lines)` 拼成的 prompt 形如：

```Plain
帮我跑测试并修复所有失败的用例. (You are running in an automated loop...)

Available branches:
- CONTINUE
- STOP

Reply with a choice using <choice>...</choice>.
```

LLM 看到这个 prompt，执行完任务后必须在回复里加一个 `<choice>CONTINUE</choice>` 或 `<choice>STOP</choice>`，`_execute_flow_node` 里的 `parse_choice` 才能解析出走哪条边。

---

### 一句话总结

`task` 节点直接返回原始 label；`decision` 节点在 label 后面追加"可选分支列表 + 用 `<choice>` 标签回答"的说明，强制 LLM 给出结构化的选择。

## `_turn()` 逐块讲解

`_flow_turn` 内部调用的就是 `soul._turn()`，也是普通对话模式下每次用户输入时的入口。它把用户消息写入上下文，然后启动 agent 主循环。

---

### 第一块：LLM 存在性检查

```python
if self._runtime.llm is None:
    raise LLMNotSet()
```

`KimiCLI.create` 可能因为配置问题没有成功初始化 LLM（比如没有 API key），这里提前检查，避免后续空指针。

---

### 第二块：能力检查

```python
if missing_caps := check_message(user_message, self._runtime.llm.capabilities):
    raise LLMNotSupported(self._runtime.llm, list(missing_caps))
```

`**:=**`** 海象运算符**（Python 3.8）把赋值和判断合并，等价于：

```python
missing_caps = check_message(user_message, self._runtime.llm.capabilities)
if missing_caps:
    raise LLMNotSupported(...)
```

`check_message` 的逻辑是扫描消息里的内容类型，判断模型是否支持：

```python
def check_message(message, model_capabilities) -> set[ModelCapability]:
    capabilities_needed = set()
    for part in message.content:
        if isinstance(part, ImageURLPart):
            capabilities_needed.add("image_in")
        elif isinstance(part, VideoURLPart):
            capabilities_needed.add("video_in")
        elif isinstance(part, ThinkPart):
            capabilities_needed.add("thinking")
    return capabilities_needed - model_capabilities  # 需要但没有的能力
```

返回的是**差集**：需要的能力 - 模型已有的能力 = 缺少的能力。集合非空则抛 `LLMNotSupported`，告诉用户当前模型不支持这种输入（比如发了图片但模型是纯文本模型）。

---

### 第三块：创建 checkpoint

```python
await self._checkpoint()  # this creates the checkpoint 0 on first run
```

checkpoint 是**上下文的快照**，保存的是"这一轮开始之前的状态"，供后续 compact、错误回滚时使用。注释说"第一次调用时创建 checkpoint 0"，后续每轮调用依次递增。

```python
async def _checkpoint(self):
    await self._context.checkpoint(self._checkpoint_with_user_message)
```

在 `append_message` 之前创建 checkpoint，是为了保存"这一轮输入之前"的干净状态——如果这一轮执行到一半出错，可以回滚到这个存档点。

---

### 第四块：把用户消息追加到上下文

```python
await self._context.append_message(user_message)
logger.debug("Appended user message to context")
```

`context` 维护当前会话的完整消息历史（`list[Message]`），这一步把用户这次的输入追加进去。之后 LLM 调用时会把整个 `context.history` 都传给 LLM，LLM 才能"记住"对话历史。

---

### 第五块：进入 agent 主循环

```python
return await self._agent_loop()
```

`_agent_loop` 是一个 `while True` 循环，每轮执行：检查是否需要 compact（上下文太长）、调用 LLM 拿响应（`_step`）、执行工具调用、把结果追加回上下文，再问 LLM，直到 LLM 不再调用工具或达到步数上限。返回 `TurnOutcome`，包含停止原因和最终消息。

---

### 整体流程图

```Plain
_turn(user_message)
    ↓
① LLM 有没有设置？          → 没有 → raise LLMNotSet
    ↓
② 消息需要什么能力？         → 模型不支持 → raise LLMNotSupported
    ↓                          (例如发了图片但模型是纯文本模型)
③ checkpoint()               → 保存当前上下文快照（本轮开始前的状态）
    ↓
④ context.append(user_msg)   → 用户消息写入历史
    ↓
⑤ _agent_loop()              → LLM 反复调用工具，直到完成
    ↓
   TurnOutcome(stop_reason, final_message, step_count)
```

---

### 一句话总结

`_turn` 是每一轮对话的入口：做完前置检查（LLM 是否存在、模型是否支持消息类型）、保存快照、写入历史，最后把控制权交给 `_agent_loop` 让 LLM 真正跑起来。

## `_agent_loop()` 逐块拆解

`_turn()` 最后一步就是 `return await self._agent_loop()`。这是让 LLM 真正执行任务的地方，一个 `while True` 循环，每轮和 LLM 交互一次，直到 LLM 不再调用工具为止。

---

### 第一块：断言 LLM 已设置

```python
assert self._runtime.llm is not None
```

`_turn` 里已经检查过了，这里再断言一次是**防御性编程**。`assert` 在 Python 里主要给类型检查器看——经过这行之后，pyright / ty 就知道后面 `self._runtime.llm` 一定不是 `None`，不会再报类型警告。如果真的到这里还是 `None`，就是代码逻辑 bug，直接 crash 比悄悄出错好。

---

### 第二块：清空过时的 steer 消息

```python
while not self._steer_queue.empty():
    self._steer_queue.get_nowait()
```

`_steer_queue` 是一个异步队列，用来在 LLM 正在执行 turn 的时候，**从外部注入实时指令**（比如用户在 agent 跑到一半时补充说"顺便帮我也改一下那个函数"）。

每次新的 `_agent_loop` 开始时，上一轮 turn 可能遗留了没来得及消费的旧 steer。如果不清空，这些上一轮的指令会混入新一轮，干扰 LLM。这里用 `get_nowait` 而非 `await get()` 是因为只需要**非阻塞地清空**，不需要等新消息进来。`while not empty()` 已保证不会遇到空队列抛异常的情况。

---

### 第三块：等待 MCP 工具加载完成

```python
if isinstance(self._agent.toolset, KimiToolset):
    loading = self._agent.toolset.has_pending_mcp_tools()
    if loading:
        wire_send(MCPLoadingBegin())
    try:
        await self._agent.toolset.wait_for_mcp_tools()
    finally:
        if loading:
            wire_send(MCPLoadingEnd())
```

**背景**：MCP 工具加载是后台异步进行的（`in_background=True`）。`KimiCLI.create` 一返回，MCP 服务器可能还没连上，工具还没加载进来，但 agent 已经可以响应用户输入了。

逐行解释：`isinstance` 检查确保只有 `KimiToolset` 才走这段逻辑（子 agent 用的简化版 toolset 跳过）；`has_pending_mcp_tools()` 检查后台任务是否还在跑，在 `wire_send` 前保存这个值，因为 `wait_for_mcp_tools` 结束后状态会变；若确实还在加载则通知前端显示加载指示器；`await wait_for_mcp_tools()` 阻塞等待后台任务完成；`try/finally` 保证不管加载成功、失败还是被取消，`MCPLoadingEnd` 都会发出去，前端加载 UI 一定能关闭，不会一直转圈。

**为什么在 **`**_agent_loop**`** 里等而不在 **`**create**`** 时等**：这是典型的懒加载策略——`create` 立刻返回让用户感觉启动很快，后台同时连接 MCP，真正需要工具时才等待，把等待时间"藏"在第一次实际使用里，用户体验远好于启动时同步阻塞：

```Plain
① KimiCLI.create() 立刻返回        ← 用户感觉启动很快
② 用户开始输入                      ← 同时后台在连 MCP
③ _agent_loop 开始，等 MCP 加载完  ← 等待只发生在真正需要工具的时候
④ MCP 加载完毕，LLM 开始执行
```

## `_agent_loop()` 主体：`while True` 步进循环

前三块准备工作完成后，进入真正的步进主循环。

---

### 整体结构

`_agent_loop` 的每次循环叫一个 **step**。每个 step 就是"问一次 LLM，执行它返回的工具调用"。循环直到 LLM 不再调用工具为止。

---

### 第一部分：审批管道 `_pipe_approval_to_wire`

```python
async def _pipe_approval_to_wire():
    while True:
        request = await self._approval.fetch_request()
        wire_request = ApprovalRequest(...)
        wire_send(wire_request)
        resp = await wire_request.wait()
        self._approval.resolve_request(request.id, resp)
        wire_send(ApprovalResponse(request_id=request.id, response=resp))
```

当 agent 要执行危险操作（比如 Shell 命令）时，需要用户确认。审批机制有两层：Soul 层工具调用 `approval.request()` 把请求放进队列并阻塞等待；Wire 层把审批请求发给前端 UI，用户点击后结果通过 Wire 发回，解除阻塞。`_pipe_approval_to_wire` 的作用就是把 Soul 内部的审批请求**中继**到 Wire，再把 Wire 的回应**中继**回 Soul：

```Plain
工具调用
  ↓
approval.request()          ← 把 Request 放进队列，await Future（阻塞）
  ↓
_pipe_approval_to_wire()    ← 独立 task，从队列取出 Request
  ↓
wire_send(ApprovalRequest)  ← 发到前端 Wire
  ↓
wire_request.wait()         ← 等前端用户响应
  ↓
approval.resolve_request()  ← 设置 Future 结果（True/False）
  ↓
工具调用的 await Future 返回 ← 工具继续执行或放弃
```

---

### 第二部分：step 计数、上限与审批 task

```python
step_no = 0
while True:
    step_no += 1
    if step_no > self._loop_control.max_steps_per_turn:
        raise MaxStepsReached(self._loop_control.max_steps_per_turn)
    wire_send(StepBegin(n=step_no))
    approval_task = asyncio.create_task(_pipe_approval_to_wire())
```

`max_steps_per_turn` 默认 100，防止无限循环烧 token。每步开始前通知前端当前步数，同时为这个 step 创建独立的审批管道 task，在后台并发运行。

---

### 第三部分：try 块——执行一个 step

```python
try:
    if should_auto_compact(...):
        await self.compact_context()
    await self._checkpoint()
    self._denwa_renji.set_n_checkpoints(self._context.n_checkpoints)
    step_outcome = await self._step()
except BackToTheFuture as e:
    back_to_the_future = e
except Exception:
    wire_send(StepInterrupted())
    raise
finally:
    approval_task.cancel()
    with suppress(asyncio.CancelledError):
        try:
            await approval_task
        except Exception:
            logger.exception("Approval piping task failed")
```

先检查是否需要 compact（上下文太长自动压缩），创建 checkpoint，然后调 `self._step()` 真正执行 LLM 调用和工具调用。

**异常处理**：`BackToTheFuture` 是 DMail 功能用的特殊异常（见下），保存后继续处理；其他所有异常记录后直接向上抛，跳出整个循环。

**finally 清理**：无论 step 成功失败，都取消审批 task，`suppress(CancelledError)` 静默取消异常，防止审批 task 泄漏。

---

### 第四部分：处理 step 结果

**正常结果**：

```python
if step_outcome is not None:
    has_steers = await self._consume_pending_steers()
    if step_outcome.stop_reason == "no_tool_calls" and has_steers:
        continue
    final_message = (
        step_outcome.assistant_message
        if step_outcome.stop_reason == "no_tool_calls"
        else None
    )
    return TurnOutcome(
        stop_reason=step_outcome.stop_reason,
        final_message=final_message,
        step_count=step_no,
    )
```

LLM 停止调用工具时，先检查有没有 steer 消息（用户中途注入的指令）：有则 `continue` 强制再跑一步让 LLM 处理该指令；没有则正常结束返回 `TurnOutcome`。`final_message` 只在 `no_tool_calls` 时有值，工具被拒绝时没有最终消息。

**BackToTheFuture（DMail 回溯）**：

```python
if back_to_the_future is not None:
    await self._context.revert_to(back_to_the_future.checkpoint_id)
    await self._checkpoint()
    await self._context.append_message(back_to_the_future.messages)
```

DMail 工具允许 agent 把消息"发送到过去的某个 checkpoint"并从那里重新执行：先把上下文回滚到指定 checkpoint，创建新的起点 checkpoint，注入 DMail 带来的新消息，然后 `while True` 继续从回滚后的状态跑下一步。

---

### 完整状态机图

```Plain
进入 _agent_loop
  ↓ 清空旧 steer / 等 MCP 加载
  ↓ step_no = 0

┌──────────────────── while True ────────────────────┐
│  step_no += 1                                      │
│  > max_steps? → raise MaxStepsReached              │
│  wire_send(StepBegin)                              │
│  启动 approval_task                                │
│                                                    │
│  try:                                              │
│    需要 compact? → compact                         │
│    checkpoint()                                    │
│    step_outcome = await _step()  ← LLM + 工具     │
│  except BackToTheFuture → back_to_the_future = e  │
│  except 其他 → wire_send(StepInterrupted) → raise │
│  finally → cancel approval_task                   │
│                                                    │
│  if step_outcome:                                  │
│    有 steer? → continue（再跑一步）                │
│    → return TurnOutcome  ✅ 退出循环               │
│                                                    │
│  if back_to_the_future:                            │
│    回滚上下文，注入 DMail 消息 → continue          │
│                                                    │
│  consume_pending_steers()                          │
└────────────────────────────────────────────────────┘
```

## `should_auto_compact()` 触发条件详解

`_agent_loop` 每步开始时都会调用 `should_auto_compact` 判断是否需要压缩上下文，这是保证 agent 能长期运行的关键机制。

---

### 为什么需要压缩上下文

LLM 有一个硬性的 **context window 上限**（比如 128k token）。超过了就没法发请求。更糟的是，即使没超过上限，接近满的上下文会让 LLM 变慢、变贵，而且 LLM 对远处的历史消息注意力下降，效果也变差。所以需要**提前**把旧的消息压缩成摘要，腾出空间继续对话。

---

### 两个触发条件，哪个先到算哪个

```python
return (
    token_count >= max_context_size * trigger_ratio          # 条件一：比例触发
    or token_count + reserved_context_size >= max_context_size  # 条件二：预留触发
)
```

默认参数：`trigger_ratio=0.85`，`reserved_context_size=50000`，`max_context_size` 视模型而定（比如 128000）。

**条件一：比例触发（85%）**

上下文用到 85% 时触发（128000 × 0.85 = 108800 token），这是一个早期预警，还有 15% 的余量，可以从容地压缩——压缩本身也需要调用 LLM 消耗 token。

**条件二：预留空间触发**

保证 LLM 回复时至少有 50000 token 的空间（128000 - 50000 = 78000 token 时触发）。LLM 生成回复也消耗 token，如果只剩 5000 token 才压缩，LLM 可能生成到一半就被截断。

**哪个先触发，取决于模型大小**：

- `max_context_size=128000` 时：条件二在 78000 触发，条件一在 108800 触发，**条件二先触发**
- `max_context_size=32000` 时：条件二 32000 - 50000 = -18000，永远满足，退化为每步都压缩，**条件一先触发**（`32000 × 0.85 = 27200`）

两个条件互为补充：大上下文模型由条件二保留回复空间，小上下文模型由条件一按比例触发，确保不管模型大小，都能在既不太早又不太晚的时机压缩。

---

### 压缩的效果（SimpleCompaction）

```Plain
原始历史：[msg1, msg2, msg3, msg4, msg5, msg6]
                                    ↑
                          保留最后2条 user/assistant 消息

to_compact  = [msg1, msg2, msg3, msg4]   ← 发给 LLM 生成摘要
to_preserve = [msg5, msg6]               ← 原样保留

压缩后的新上下文：
[
  "Previous context has been compacted. Here is the compaction output:\n{摘要}",
  msg5,
  msg6
]
```

保留最近 2 条（`max_preserved_messages=2`）消息原样不动——确保 LLM 对最新上下文有精确记忆；更早的消息拼成大 prompt，让 LLM 写成结构化 XML 摘要（`<current_focus>` / `<completed_tasks>` / `<code_state>` 等标签），只调用**一次 LLM** 完成压缩。

---

### 一句话总结

**两个条件任一满足就压缩**：要么已用了 85%（比例触发），要么剩余空间不够 LLM 安全回复（预留触发）。`_agent_loop` 在每步开始时先检查这个条件，确保 agent 即使跑了几百步也不会因为上下文溢出而崩溃。

## `_step()` 完整讲解

`_agent_loop` 每轮循环调用的核心是 `await self._step()`。它执行**一次 LLM 调用 + 所有工具执行**，返回 `StepOutcome`（需要停止循环）、`None`（工具执行完继续循环），或抛 `BackToTheFuture`（需要回滚上下文）。

---

### 第一块：定义单次 LLM 调用

```python
async def _run_step_once() -> StepResult:
    return await kosong.step(
        chat_provider,
        self._agent.system_prompt,
        self._agent.toolset,
        self._context.history,
        on_message_part=wire_send,
        on_tool_result=wire_send,
    )
```

`kosong.step` 把 `system_prompt + 工具列表 + 历史消息` 发给 LLM，**流式**接收回复（每个 token 通过 `on_message_part` 实时转发到 Wire，前端能看到打字效果），LLM 发出工具调用时立刻并发启动工具执行（`asyncio.create_task`），不等所有 token 返回完。返回的 `StepResult` 包含完整回复消息、工具调用列表、token 消耗统计，以及一个 `tool_results()` 方法用于等待所有工具完成。

---

### 第二块：重试包装

```python
@tenacity.retry(
    retry=retry_if_exception(self._is_retryable_error),
    wait=wait_exponential_jitter(initial=0.3, max=5, jitter=0.5),
    stop=stop_after_attempt(self._loop_control.max_retries_per_step),
    reraise=True,
)
async def _kosong_step_with_retry() -> StepResult:
    return await self._run_with_connection_recovery("step", _run_step_once, ...)
```

tenacity 重试策略：只对可重试错误重试（429/500/502/503/网络超时/空响应）；指数退避 + 随机抖动（initial=0.3s，max=5s），避免所有 retry 同时打到服务器；默认最多 3 次后 `reraise=True` 抛出原异常。`_run_with_connection_recovery` 在 retry 之前先尝试重连 chat provider（比如 WebSocket 断了先重建连接），只有重连也失败才进入 tenacity 重试逻辑。

---

### 第三块：token 统计

```python
result = await _kosong_step_with_retry()
if result.usage is not None:
    await self._context.update_token_count(result.usage.input)
wire_send(StatusUpdate(token_usage=result.usage, ...))
```

LLM 返回的 `usage.input` 是本次调用**实际消耗的输入 token 数**，比估算更准确，用它更新 `context.token_count`，让下次 `should_auto_compact` 的判断更精确。同时把最新的 token 统计和上下文使用率通过 `wire_send` 发给前端，更新状态栏显示。

---

### 第四块：等待所有工具执行完

```python
results = await result.tool_results()
```

工具在 LLM 流式输出时就已**并发启动**，这里 `await` 等所有工具任务都完成，收集所有 `ToolResult`。

---

### 第五块：写入上下文

```python
await asyncio.shield(self._grow_context(result, results))
```

`_grow_context` 把 LLM 的回复消息和所有工具结果追加到 `context.history`。`asyncio.shield` 防止外部的 `CancelledError` 打断这个操作——即使用户按了 Ctrl+C，上下文写入也要完成，避免上下文状态不一致。

---

### 第六块：工具拒绝 / DMail / 正常结束

```python
# 有工具被拒绝
rejected = any(isinstance(r.return_value, ToolRejectedError) for r in results)
if rejected:
    return StepOutcome(stop_reason="tool_rejected", assistant_message=result.message)

# 有 DMail（穿越回过去）
if dmail := self._denwa_renji.fetch_pending_dmail():
    raise BackToTheFuture(dmail.checkpoint_id, [...])

# 有工具调用 → 继续循环
if result.tool_calls:
    return None

# 无工具调用 → LLM 给出最终回答，停止循环
return StepOutcome(stop_reason="no_tool_calls", assistant_message=result.message)
```

**DMail** 是一个特殊工具，允许 agent 给"过去的自己"发消息——把消息注入到某个历史 checkpoint，从那个点重新执行，相当于"穿越回过去"。检测到待处理的 DMail，就抛 `BackToTheFuture` 异常，`_agent_loop` 的 `except BackToTheFuture` 捕获并执行上下文回滚。

---

### 整体时序图

```Plain
_step()
  ↓
① kosong.step() ──流式──→ wire_send(TextPart) × N   （前端看到打字效果）
   同时  ─工具调用→ Task(tool1), Task(tool2)         （并发执行）
  ↓
② wire_send(StatusUpdate)                           （更新 token 统计）
  ↓
③ await result.tool_results()                       （等所有工具跑完）
   ──完成──→ wire_send(ToolResult) × N              （工具结果发前端）
  ↓
④ asyncio.shield(_grow_context)                     （写入上下文，不可取消）
  ↓
⑤ 有拒绝?      → StepOutcome("tool_rejected")
   有 DMail?   → raise BackToTheFuture
   有工具调用?  → None（继续循环）
   无工具调用?  → StepOutcome("no_tool_calls")
```

## `kosong.step()` 完整讲解

`_step` 内部调用的是 kosong 库的 `step` 函数，这是整个调用链的最底层——**直接和 LLM 交互**，同时并发执行工具调用。

---

### 整体职责

`step` 做一件事：调用一次 LLM，同时并发执行它发出的工具调用，返回 `StepResult`（包含 LLM 回复 + 工具结果的 Future）。注意它**不等工具完成就返回**，工具结果通过 `StepResult.tool_results()` 异步获取。

---

### 第一块：两个局部变量

```python
tool_calls: list[ToolCall] = []
tool_result_futures: dict[str, ToolResultFuture] = {}
```

`tool_calls` 收集本次 LLM 调用发出的所有工具调用；`tool_result_futures` 是 `tool_call.id → Future` 的映射，存每个工具的执行结果。`ToolResultFuture = Future[ToolResult]`，就是 Python 标准的 `asyncio.Future`，代表一个"尚未完成但将来会有结果"的值。

---

### 第二块：工具结果完成时的回调

```python
def future_done_callback(future: ToolResultFuture):
    if on_tool_result:
        try:
            result = future.result()
            on_tool_result(result)
        except asyncio.CancelledError:
            return
```

同步回调函数，注册到 Future 上。工具执行完毕时自动触发，立刻通过 `on_tool_result` 发出结果。在 kimi-cli 里 `on_tool_result=wire_send`，所以工具一完成，结果就实时发到 Wire（前端），不用等所有工具都跑完。

---

### 第三块：LLM 发出工具调用时的处理

```python
async def on_tool_call(tool_call: ToolCall):
    tool_calls.append(tool_call)
    result = toolset.handle(tool_call)
```

`toolset.handle(tool_call)` 返回 `ToolResultFuture | ToolResult` 两种情况：同步工具（已有结果）直接包装成已完成的 Future，回调立刻触发；异步工具（还在跑，比如 Shell 命令）本身就是一个 `asyncio.Task`，注册回调等它完成。**关键：这里不 **`**await**`，工具在后台并发执行，`on_tool_call` 注册完就返回，LLM 的流式输出继续处理。如果 LLM 同时发出 3 个工具调用，3 个工具同时在跑。

---

### 第四块：调用 `generate` 流式接收 LLM 输出

```python
result = await generate(
    chat_provider,
    system_prompt,
    toolset.tools,
    history,
    on_message_part=on_message_part,  # 每个流式 token 触发
    on_tool_call=on_tool_call,         # 每个完整工具调用触发
)
```

`generate` 内部流式接收 LLM 输出：每个 token/part 调用 `on_message_part`（wire_send，前端看到打字效果）；收到完整的 ToolCall 时调用 `on_tool_call`（立刻并发启动工具执行）。**工具执行和 LLM 输出是重叠的**：LLM 还在输出后面的 token，前面的工具可能已经跑完了。

---

### 第五块：异常时清理

```python
except (ChatProviderError, asyncio.CancelledError):
    for future in tool_result_futures.values():
        future.remove_done_callback(future_done_callback)
        future.cancel()
    await asyncio.gather(*tool_result_futures.values(), return_exceptions=True)
    raise
```

LLM 调用失败或被取消时：先移除回调（避免回调触发时 wire 状态已经混乱），取消所有正在运行的工具 Task，然后 `await asyncio.gather(..., return_exceptions=True)` 等所有工具任务真正结束，最后重新抛出原始异常。不直接 `raise` 是因为那些后台工具 Task 还在跑，可能修改文件系统或发网络请求，必须等它们干净结束再退出。

---

### 第六块：返回 StepResult

```python
return StepResult(
    result.id,
    result.message,
    result.usage,
    tool_calls,
    tool_result_futures,   # 工具 Future，可能还没完成
)
```

**不等工具完成就返回**，调用方（`_step`）需要显式 `await result.tool_results()` 才能拿到所有工具结果。这给了调用方灵活性：可以先处理 LLM 消息（更新 token 统计等），再等工具结果。

---

### 完整时序图

```Plain
kosong.step() 被调用
  ↓
generate() 开始流式请求 LLM
  │
  ├─ token1 → on_message_part → wire_send(TextPart)
  ├─ token2 → on_message_part → wire_send(TextPart)
  ├─ ToolCall(shell) → on_tool_call
  │     └─ toolset.handle() → asyncio.Task(shell执行)  ← 后台并发启动
  │          shell 完成 → future_done_callback → wire_send(ToolResult)
  ├─ ToolCall(read_file) → on_tool_call
  │     └─ toolset.handle() → asyncio.Task(读文件)     ← 后台并发启动
  │          读文件完成 → future_done_callback → wire_send(ToolResult)
  └─ LLM 流式结束
  ↓
generate() 返回 GenerateResult
  ↓
kosong.step() 返回 StepResult（工具 Future 可能还未完成）
  ↓
_step() 中 await result.tool_results()   ← 等所有工具跑完
```

---

### 一句话总结

`kosong.step` 是 LLM 调用的最底层：流式接收 LLM 输出的同时并发启动所有工具，每个工具完成就实时推结果到 Wire，不等工具完成就返回 `StepResult`，把"等待工具"的决定权交给调用方。

## `generate()` 完整讲解

`kosong.step` 调用的是 `generate`，这是整个系统**真正对接 LLM API 的地方**。它把 LLM 吐出的碎片化流式数据"组装"成完整的消息对象，同时在工具调用参数收齐时立刻触发执行。

---

### 整体职责

接收 LLM 的流式输出，把碎片化的 chunks 拼成完整的 `Message`，工具调用参数收齐时立刻回调 `on_tool_call` 触发并发执行。

---

### 第一块：初始化状态

```python
message = Message(role="assistant", content=[])
pending_part: StreamedMessagePart | None = None
```

`message` 是最终要构建的完整消息，一开始为空；`pending_part` 是**待定区**，暂存一个还没收完整的 part。需要待定区是因为 LLM 流式输出是碎片化的——比如一个工具调用的参数会分多个 chunk 传来，必须等参数全部收完才能启动工具执行。

---

### 第二块：流式 chunks 的四种类型

```python
stream = await chat_provider.generate(system_prompt, tools, history)
async for part in stream:
```

每个 chunk 是一个 `StreamedMessagePart`，有四种类型：

| 类型 | 含义 |
| --- | --- |
| `TextPart` | 文字片段，比如 `"你好"` / `"，我"` / `"来帮你"` |
| `ThinkPart` | thinking 模式的推理过程片段 |
| `ToolCall` | 工具调用头部，含 `name` / `id`，但 `arguments=None` |
| `ToolCallPart` | 工具调用的参数片段，含 `arguments_part` 字符串 |

---

### 第三块：回调 `on_message_part`

```python
if on_message_part:
    await callback(on_message_part, part.model_copy(deep=True))
```

每个原始 chunk 立刻通过 `on_message_part`（`wire_send`）发出去，前端实时看到。`model_copy(deep=True)` 做深拷贝，因为后面 `merge_in_place` 会**原地修改** part，不拷贝的话外部拿到的是被修改过的对象。

`callback` 辅助函数同时支持同步和异步回调：

```python
async def callback(fn, *args, **kwargs):
    ret = fn(*args, **kwargs)
    if inspect.isawaitable(ret):
        return await ret
    return ret
```

---

### 第四块：merge 逻辑（核心）

**为什么需要 merge**：工具调用的参数分多个 chunk 传来，必须拼完整才能执行。`merge_in_place` 把同类型的后续 chunk 原地合并到当前 pending_part 里（`ToolCallPart` 合并到 `ToolCall`，`TextPart` 合并到 `TextPart`），返回 `True` 成功 / `False` 类型不同无法合并。

```python
if pending_part is None:
    pending_part = part
elif not pending_part.merge_in_place(part):
    # 合并失败：新 part 和待定区类型不同，待定区已完整
    _message_append(message, pending_part)
    if isinstance(pending_part, ToolCall) and on_tool_call:
        await callback(on_tool_call, pending_part)  # 工具调用完整，立刻触发执行
    pending_part = part
```

用一个完整例子走一遍：

```
收到 chunk1: ToolCall(id="abc", arguments=None)
  → pending=None → pending=ToolCall(args=None)

收到 chunk2: ToolCallPart(arguments_part='{"cmd": "ls"')
  → merge → True → pending.arguments = '{"cmd": "ls"'

收到 chunk3: ToolCallPart(arguments_part=' -la"}')
  → merge → True → pending.arguments = '{"cmd": "ls" -la"}'

收到 chunk4: TextPart(text="好的")
  → merge → False（类型不同）
  → 推出完整 ToolCall → on_tool_call(ToolCall) ← 启动工具执行
  → pending = TextPart("好的")
```

---

### 第五块：流结束后的收尾

```python
if pending_part is not None:
    _message_append(message, pending_part)
    if isinstance(pending_part, ToolCall) and on_tool_call:
        await callback(on_tool_call, pending_part)
```

流结束时待定区里可能还有最后一个 part——因为 merge 失败才推出，流结束时没有新 chunk 触发"合并失败"。这里手动把最后一个 part 推入消息，如果是工具调用也触发回调。

---

### 第六块：空响应检查

```python
if not message.content and not message.tool_calls:
    raise APIEmptyResponseError("The API returned an empty response.")
```

LLM 返回空消息，抛异常，外层 tenacity 会重试。

---

### 完整时序示例

```
stream = chat_provider.generate(...)

chunk: TextPart("我来")        → pending=TextPart("我来")
chunk: TextPart("帮你")        → merge → pending=TextPart("我来帮你")
chunk: ToolCall(name="shell")  → 合并失败 → 推出TextPart → pending=ToolCall
chunk: ToolCallPart('{"cmd"')  → merge → pending.args='{"cmd"'
chunk: ToolCallPart(':"ls"}')  → merge → pending.args='{"cmd":"ls"}'

流结束:
  → 推出ToolCall → on_tool_call(完整ToolCall) → 启动 shell 执行

最终 message = {
    role: "assistant",
    content: [TextPart("我来帮你")],
    tool_calls: [ToolCall(name="shell", args='{"cmd":"ls"}')]
}
```

---

### 一句话总结

`generate` 是流式 LLM 输出的**组装器**：用 pending_part 待定区 + `merge_in_place` 合并策略，把碎片化的 chunks 拼成完整的消息结构，工具调用参数收齐时立刻回调触发并发执行，实现流式输出与工具执行的无缝重叠。

## `chat_provider.generate` 与 stream 的实现：完整链路

### 谁把 chunk 转成各种 part 类型

`**_convert_stream_response**` 负责这件事，它是 `KimiStreamedMessage` 的内部方法，**每个 ChatProvider 自己实现这个转换逻辑**。`generate` 函数完全不知道背后是 Kimi/OpenAI/Anthropic，它只关心 `async for part in stream` 拿到的是什么类型。

---

### 第一层：HTTP 原始 chunk（Kimi API 返回）

Kimi API 是 SSE（Server-Sent Events）流式返回，每个 HTTP chunk 大概长这样：

```json
// chunk1: 思考内容
{"choices": [{"delta": {"reasoning_content": "让我思考一下"}}]}

// chunk2: 文字内容
{"choices": [{"delta": {"content": "好的，我来"}}]}

// chunk3: 工具调用头部（有 name，没有完整 arguments）
{"choices": [{"delta": {"tool_calls": [{"id": "abc", "function": {"name": "shell", "arguments": null}}]}}]}

// chunk4: 工具调用参数片段1
{"choices": [{"delta": {"tool_calls": [{"function": {"arguments": "{\"cmd\":"}}]}}]}

// chunk5: 工具调用参数片段2
{"choices": [{"delta": {"tool_calls": [{"function": {"arguments": "\"ls -la\"}"}}]}}]}

// 最后一个 chunk：包含 usage
{"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 30}}
```

这是 OpenAI 格式，Kimi API 兼容 OpenAI，用 `openai` Python 库来解析。

---

### 第二层：`_convert_stream_response`——把 chunk 转成 part

```python
async for chunk in response:           # response 是 openai 库的 AsyncStream
    delta = chunk.choices[0].delta

    # reasoning_content → ThinkPart
    if reasoning_content := getattr(delta, "reasoning_content", None):
        yield ThinkPart(think=reasoning_content)

    # content → TextPart
    if delta.content:
        yield TextPart(text=delta.content)

    # tool_calls → ToolCall 或 ToolCallPart
    for tool_call in delta.tool_calls or []:
        if tool_call.function.name:        # 有 name = 工具调用头部
            yield ToolCall(id=..., function=...)
        elif tool_call.function.arguments: # 只有 arguments = 参数片段
            yield ToolCallPart(arguments_part=tool_call.function.arguments)
```

**区分 **`**ToolCall**`** 和 **`**ToolCallPart**`** 的逻辑**就在这里：chunk 里 `function.name` 不为空，说明这是工具调用的**开头**，yield `ToolCall`（带 name、id，arguments 可能是 null）；chunk 里只有 `function.arguments`，说明这是参数的**续篇**，yield `ToolCallPart`。

---

### 第三层：`KimiStreamedMessage.__aiter__`

```python
class KimiStreamedMessage:
    def __aiter__(self) -> AsyncIterator[StreamedMessagePart]:
        return self

    async def __anext__(self) -> StreamedMessagePart:
        return await self._iter.__anext__()  # _iter 就是 _convert_stream_response 的生成器
```

这是一个**标准的异步迭代器协议**。`__aiter__` 返回自身，`__anext__` 从内部生成器取下一个 part。`async for part in stream` 就是反复调用 `stream.__anext__()`，每次拿到一个已经转换好的 `StreamedMessagePart`。

---

### 第四层：`generate` 函数接收

```python
stream = await chat_provider.generate(...)   # 拿到 KimiStreamedMessage 实例
async for part in stream:                    # 触发 __aiter__ / __anext__
    # part 已经是 TextPart / ThinkPart / ToolCall / ToolCallPart 之一
    ...
```

`generate` 函数完全不知道 part 是怎么来的，它只知道协议：`stream` 是一个实现了 `__aiter__` 的 `StreamedMessage`，每次迭代给一个 `StreamedMessagePart`。

---

### 完整数据流

```
Kimi HTTP API（SSE 流）
  ↓  openai Python 库解析成 ChatCompletionChunk 对象
_convert_stream_response
  ↓  根据 chunk 内容决定 yield 什么类型
  ├─ reasoning_content → yield ThinkPart
  ├─ content           → yield TextPart
  ├─ tool_call + name  → yield ToolCall（工具调用头部）
  └─ tool_call + args  → yield ToolCallPart（参数续篇）
KimiStreamedMessage（异步迭代器）
  ↓  __anext__ 每次取一个 part
generate() 的 async for loop
  ↓  on_message_part(part) 立刻发到 Wire（前端实时显示）
  ↓  merge_in_place 把碎片拼成完整 part
  ↓  ToolCall 完整时 on_tool_call(tool_call) 启动工具执行
```

---

### 为什么这样设计（接口隔离）

`ChatProvider` 是一个 **Protocol（接口）**：

```python
type StreamedMessagePart = ContentPart | ToolCall | ToolCallPart

class ChatProvider(Protocol):
    async def generate(...) -> StreamedMessage: ...
```

Kimi、OpenAI、Anthropic、Google Gemini 各自实现 `ChatProvider`，在自己的 `_convert_stream_response` 里处理各自 API 的怪异之处（比如 Anthropic 的 thinking block 格式完全不同）。`generate` 函数完全不需要改，就能支持所有厂商。这是**策略模式**。

---

### 一句话总结

整条链路是一个标准的**分层转换管道**：HTTP SSE 原始 chunk → `_convert_stream_response` 按业务语义转成 part 类型 → `KimiStreamedMessage` 异步迭代器协议暴露给上层 → `generate` 函数纯粹消费 part，不关心来源。每一层只做一件事，ChatProvider 的可替换性由 Protocol 保证。

## `chat_provider.generate` 请求构建逐块拆解

### 第一块：构建消息列表

```python
messages: list[ChatCompletionMessageParam] = []
if system_prompt:
    messages.append({"role": "system", "content": system_prompt})
messages.extend(_convert_message(message) for message in history)
```

Kimi API（OpenAI 格式）要求消息是一个列表，结构是：

```
[
  {"role": "system", "content": "你是..."},   ← 系统提示（可选）
  {"role": "user",   "content": "帮我..."},   ← 历史消息1
  {"role": "assistant", "content": "好的"},   ← 历史消息2
  ...
]
```

`_convert_message` 做了一件特殊处理——把 `ThinkPart`（思考内容）从 content 里提取出来，放到 `reasoning_content` 字段：

```python
def _convert_message(message: Message) -> ChatCompletionMessageParam:
    reasoning_content = ""
    content = []
    for part in message.content:
        if isinstance(part, ThinkPart):
            reasoning_content += part.think   # 思考内容单独提取
        else:
            content.append(part)
    message.content = content
    dumped = message.model_dump(exclude_none=True)
    if reasoning_content:
        dumped["reasoning_content"] = reasoning_content   # Kimi 特有字段
    return dumped
```

因为 Kimi API 把 `reasoning_content`（思考过程）和 `content`（正文）放在不同字段，而 kosong 内部把它们都存在 `Message.content` 里，所以这里需要转换。

---

### 第二块：构建生成参数

```python
generation_kwargs: dict[str, Any] = {
    "max_tokens": 32000,   # 默认值
}
generation_kwargs.update(self._generation_kwargs)   # 用户自定义覆盖默认值
```

`_generation_kwargs` 是构造 `Kimi` 实例时或 `with_generation_kwargs()` 时设置的，可以覆盖 `temperature`、`top_p`、`max_tokens` 等。字典 `update` 保证**用户设置优先**：先设默认值，再被用户设置覆盖。

---

### 第三块：调用 OpenAI SDK 发请求

```python
response = await self.client.chat.completions.create(
    model=self.model,
    messages=messages,
    tools=(_convert_tool(tool) for tool in tools),    # 生成器，懒转换
    stream=self.stream,
    stream_options={"include_usage": True} if self.stream else omit,
    **generation_kwargs,
)
```

`**tools**`** 参数**：把 kosong 内部的 `Tool` 对象转成 OpenAI 格式：

```python
# kosong Tool
Tool(name="shell", description="Run shell command", parameters={...})

# 转换后 OpenAI 格式
{
    "type": "function",
    "function": {
        "name": "shell",
        "description": "Run shell command",
        "parameters": {...}
    }
}
```

`**stream=self.stream**`：`True` 时流式返回，每个 token 一个 chunk，前端能看到打字效果；`False` 时等全部生成完再返回，用于不需要实时显示的场景（如 compaction）。

`**stream_options={"include_usage": True} if self.stream else omit**`：流式模式下 OpenAI API 默认不在流里返回 token 用量，加这个参数才会在最后一个 chunk 带上 usage 统计。非流式模式 response 里自带 usage，不需要。`omit` 是 openai 库的特殊值，表示"不传这个参数"（区别于 `None`，`None` 会被序列化成 `null` 发出去）。

---

### 第四块：包装成 KimiStreamedMessage 返回

```python
return KimiStreamedMessage(response)
```

不管是流式还是非流式，都统一包装成 `KimiStreamedMessage`：

```python
class KimiStreamedMessage:
    def __init__(self, response):
        if isinstance(response, ChatCompletion):
            self._iter = self._convert_non_stream_response(response)  # 非流式
        else:
            self._iter = self._convert_stream_response(response)      # 流式
```

对上层（`generate` 函数）来说，完全不需要区分流式和非流式，统一 `async for part in stream` 就行，细节被封装在 `KimiStreamedMessage` 里。

---

### 第五块：异常转换

```python
except (OpenAIError, httpx.HTTPError) as e:
    raise convert_error(e) from e
```

把 openai/httpx 库的异常转成 kosong 自己的异常体系（`APIConnectionError`、`APITimeoutError`、`APIStatusError`...），这样上层代码不需要依赖 openai 库的具体异常类型，只需要处理 kosong 的统一异常，实现了**厂商隔离**。

---

### 整体数据流

```
kosong 内部格式
  Message(role, content=[TextPart, ThinkPart, ...])
  Tool(name, description, parameters)
        ↓ _convert_message / _convert_tool
OpenAI API 格式
  {"role": "user", "content": "...", "reasoning_content": "..."}
  {"type": "function", "function": {"name": "...", ...}}
        ↓ openai SDK
HTTP 请求 → Kimi 服务器
        ↓ openai SDK 解析响应
ChatCompletion 或 AsyncStream[ChatCompletionChunk]
        ↓ KimiStreamedMessage 包装
统一的 async for part in stream 接口
```

## `_convert_stream_response` 逐块拆解

这是整条链路里最底层的"翻译官"，把 Kimi API 的原始 SSE chunk 翻译成 kosong 的类型。

---

### 函数类型：async generator function

```python
async def _convert_stream_response(
    self,
    response: AsyncIterator[ChatCompletionChunk],
) -> AsyncIterator[StreamedMessagePart]:
```

它是一个 **async generator function**（异步生成器函数）。判断依据：函数体里有 `yield`。带 `async` + `yield` 的函数，调用后不会立刻执行，而是返回一个**异步生成器对象**，每次 `await __anext__()` 才执行到下一个 `yield`。

所以 `KimiStreamedMessage.__init__` 里：

```python
self._iter = self._convert_stream_response(response)
```

这里**没有 **`**await**`，只是拿到了生成器对象，函数体一行都没执行。真正的执行发生在 `async for part in stream` 消费它的时候。

---

### 第一块：更新 id 和 usage

```python
async for chunk in response:
    if chunk.id:
        self._id = chunk.id
    if usage := extract_usage_from_chunk(chunk):
        self._usage = usage
```

每个 chunk 都可能带 `id`（一般第一个 chunk 有），不断用最新值覆盖 `self._id`。`usage` 只在**最后一个 chunk** 里有（因为要等生成完才知道用了多少 token），所以一直到最后才被赋值。这就是为什么 `on_message_part` 全部触发完之后，`stream.usage` 才可用。

---

### 第二块：跳过没有内容的 chunk

```python
if not chunk.choices:
    continue

delta = chunk.choices[0].delta
```

Kimi API 有时发 `choices: []` 的 chunk（比如纯 usage chunk），跳过它，避免后面 `chunk.choices[0]` 报索引越界。`delta` 是**增量**，只包含这个 chunk 新增的内容，不是完整消息。

---

### 第三块：思考内容 → ThinkPart

```python
if reasoning_content := getattr(delta, "reasoning_content", None):
    assert isinstance(reasoning_content, str)
    yield ThinkPart(think=reasoning_content)
```

`reasoning_content` 是 **Kimi 特有字段**，OpenAI 原版没有，所以用 `getattr` 安全取值而不是 `delta.reasoning_content`（后者在非 Kimi 环境会抛 AttributeError）。thinking 模式下，LLM 先流式输出思考过程，再输出正文，这些思考片段每个 chunk 一点，都被转成 `ThinkPart`。

---

### 第四块：文字内容 → TextPart

```python
if delta.content:
    yield TextPart(text=delta.content)
```

最简单的情况，LLM 输出的文字片段，比如 `"好"`, `"的"`, `"，我"`, `"来帮你"` 分四个 chunk 来。

---

### 第五块：工具调用 → ToolCall 或 ToolCallPart

这是最复杂的部分，因为工具调用也是**流式分片**传来的。

```python
for tool_call in delta.tool_calls or []:
```

一个 chunk 里可能有多个工具调用（LLM 同时发起并行调用），所以是列表。

**分支一：有 **`**function.name**`** → 工具调用头部**

```python
if tool_call.function.name:
    yield ToolCall(
        id=tool_call.id or str(uuid.uuid4()),
        function=ToolCall.FunctionBody(
            name=tool_call.function.name,
            arguments=tool_call.function.arguments,  # 可能是 None
        ),
    )
```

这是工具调用的**第一个 chunk**，包含工具名和 id，参数可能还没来（`arguments=None` 或 `arguments=""`）。Kimi API 保证：有 name 的 chunk 就是开头，后续只会有参数片段。`tool_call.id or str(uuid.uuid4())`：如果 API 没有返回 id（极少数情况），自己生成一个 UUID 确保唯一性。

**分支二：只有 **`**function.arguments**`** → 参数片段**

```python
elif tool_call.function.arguments:
    yield ToolCallPart(
        arguments_part=tool_call.function.arguments,
    )
```

后续 chunk 只有参数的一部分，没有 name 和 id。比如：

```
chunk3: {"tool_calls": [{"function": {"arguments": "{\"cmd\":"}}]}
chunk4: {"tool_calls": [{"function": {"arguments": "\"ls -la\"}"}}]}
```

这些片段被转成 `ToolCallPart`，上层 `generate` 的 `merge_in_place` 会把它们拼到对应的 `ToolCall.arguments` 里。

**分支三：两者都没有 → 跳过**

```python
else:
    pass  # skip empty tool calls
```

有时 API 会发一个空的 tool_call delta，忽略它。

---

### 第六块：异常转换

```python
except (OpenAIError, httpx.HTTPError) as e:
    raise convert_error(e) from e
```

`except` 在 `async for chunk in response` 的**外层**，这意味着流式过程中任何网络错误（连接断、超时）都会被捕获，转成 kosong 统一的异常类型再抛出。`raise ... from e` 保留原始异常作为 `__cause__`，调试时可以看到完整的异常链。

---

### 真实 chunk 序列示例

用户说"帮我跑 `ls -la`"，LLM 回复"好的" + 工具调用 shell：

```
chunk1: id="msg_abc", choices=[delta={reasoning_content="分析一下需求..."}]
  → yield ThinkPart(think="分析一下需求...")

chunk2: choices=[delta={content="好的"}]
  → yield TextPart(text="好的")

chunk3: choices=[delta={tool_calls=[{id="call_1", function={name="shell", arguments=None}}]}]
  → yield ToolCall(id="call_1", name="shell", arguments=None)

chunk4: choices=[delta={tool_calls=[{function={arguments="{\"cmd\":"}}]}]
  → yield ToolCallPart(arguments_part="{\"cmd\":")

chunk5: choices=[delta={tool_calls=[{function={arguments="\"ls -la\"}"}}]}]
  → yield ToolCallPart(arguments_part="\"ls -la\"}")

chunk6: choices=[], usage={prompt_tokens:50, completion_tokens:20}
  → self._usage 被设置，没有 yield
```

上层 `generate` 收到这 5 个 yield 的 part，通过 `merge_in_place` 最终组装成：

```python
Message(
    role="assistant",
    content=[ThinkPart("分析一下需求..."), TextPart("好的")],
    tool_calls=[ToolCall(id="call_1", name="shell", arguments='{"cmd": "ls -la"}')]
)
```

## `KimiToolset.handle` 完整讲解

`handle` 是 `KimiToolset` 的**工具分发入口**，收到 LLM 发来的工具调用请求，找到对应工具，**立刻启动执行**，返回结果（同步）或 Future（异步）。

---

### 第一块：设置 ContextVar

```python
current_tool_call = ContextVar[ToolCall | None]("current_tool_call", default=None)

token = current_tool_call.set(tool_call)
try:
    ...
finally:
    current_tool_call.reset(token)
```

**ContextVar 是什么**：Python 3.7 引入的**上下文变量**，专门为 asyncio 设计。和普通全局变量的区别是：**每个 asyncio Task 有自己独立的值**，互不干扰。类比：类似线程里的 `threading.local()`，但用于协程/Task。

**为什么要设置它**：工具的 `__call__` 里需要知道"当前是哪个工具调用在执行"（比如 `Approval.request` 里要拿 `tool_call_id`）：

```python
# approval.py
async def request(self, sender, action, description):
    tool_call = get_current_tool_call_or_none()  # ← 从 ContextVar 取
    request = Request(
        tool_call_id=tool_call.id,   # ← 需要这个
        ...
    )
```

**但是工具是在异步 Task 里执行的**，不是在 `handle` 的调用栈里。如果用普通全局变量，多个工具并发执行时会互相覆盖。ContextVar 保证每个 Task 看到的是**自己对应的 tool_call**。

`**set**`** 和 **`**reset**`** 的作用**：`token = current_tool_call.set(tool_call)` 设置值并返回 token（旧值快照），`current_tool_call.reset(token)` 用 token 还原而不是 `set(None)`，这样嵌套调用时不会破坏外层的值。`finally` 保证异常时也能还原。

有一个细节：ContextVar 在 `asyncio.create_task` 时会**复制**当前上下文给新 Task，所以新 Task 一开始就带着 `current_tool_call=tool_call`，不需要在 Task 里再设一次。`finally` 里的 reset 是给 `handle` 本身的调用栈用的，Task 里的 ContextVar 是独立副本，不受影响。

---

### 第二块：工具查找

```python
if tool_call.function.name not in self._tool_dict:
    return ToolResult(
        tool_call_id=tool_call.id,
        return_value=ToolNotFoundError(tool_call.function.name),
    )

tool = self._tool_dict[tool_call.function.name]
```

按工具名查字典。找不到直接返回 `ToolNotFoundError`（同步返回，不需要异步），LLM 会收到一个错误 tool result，然后可以自行处理（比如说"没有这个工具"）。

---

### 第三块：解析参数

```python
try:
    arguments: JsonType = json.loads(tool_call.function.arguments or "{}")
except json.JSONDecodeError as e:
    return ToolResult(tool_call_id=tool_call.id, return_value=ToolParseError(str(e)))
```

`tool_call.function.arguments` 是 JSON 字符串（LLM 生成的），这里反序列化成 Python 字典。`or "{}"` 处理 `arguments` 为 `None` 或空字符串的情况（LLM 有时对无参数工具不传 arguments）。解析失败返回 `ToolParseError`，同样作为工具错误结果返回给 LLM。

---

### 第四块：异步执行工具

```python
async def _call():
    try:
        ret = await tool.call(arguments)
        return ToolResult(tool_call_id=tool_call.id, return_value=ret)
    except Exception as e:
        return ToolResult(
            tool_call_id=tool_call.id, return_value=ToolRuntimeError(str(e))
        )

return asyncio.create_task(_call())
```

**为什么用 **`**asyncio.create_task**`：`create_task` 把 `_call()` 包装成一个**独立的 asyncio Task，立刻调度执行**，然后把这个 Task（即 Future）返回给调用方。调用方（`kosong.step` 里的 `on_tool_call`）拿到 Future 存起来，**不等结果**，继续处理 LLM 的后续流式输出。等 LLM 流式输出完了，再统一 `await result.tool_results()` 等所有 Future 完成。这就实现了**工具执行和 LLM 流式输出并发**。

`**_call**`** 里为什么 **`**try/except**`：工具的 `__call__` 可能抛任何异常（比如 Shell 命令执行失败、文件不存在）。这里把所有运行时异常都捕获，包装成 `ToolRuntimeError` 作为工具结果返回给 LLM，而不是让异常传播到外层打断整个 agent loop。

---

### 返回类型 `HandleResult`

```python
type HandleResult = ToolResultFuture | ToolResult
```

同步错误路径（工具找不到、参数解析失败）直接返回 `ToolResult`；正常执行路径返回 `asyncio.Task`（即 `ToolResultFuture`）。调用方 `kosong.step` 里的 `on_tool_call` 检查返回类型：

```python
result = toolset.handle(tool_call)
if isinstance(result, ToolResult):    # 同步错误，直接包装成完成的 Future
    future = ToolResultFuture()
    future.set_result(result)
else:                                  # 异步 Task，等它跑完
    result.add_done_callback(future_done_callback)
    tool_result_futures[tool_call.id] = result
```

---

### 完整执行时序

```
LLM 发出 ToolCall(name="shell", arguments='{"cmd":"ls"}')
  ↓
kosong.step 里的 on_tool_call(tool_call) 被调用
  ↓
handle(tool_call)
  ① current_tool_call.set(tool_call)   ← ContextVar 设置
  ② self._tool_dict["shell"]           ← 找到 Shell 工具
  ③ json.loads('{"cmd":"ls"}')         ← 解析参数
  ④ asyncio.create_task(_call())       ← 启动异步 Task
  ⑤ current_tool_call.reset(token)    ← 还原 ContextVar（handle 本身）
  ↓
返回 Task（Future）给 kosong.step
  ↓
kosong.step 继续处理 LLM 后续流式输出（不等工具完成）
  ↓ （并发）
Task 执行：await tool.call({"cmd": "ls"})
  内部：Shell 工具 request approval
    → get_current_tool_call_or_none()  ← 从 Task 的 ContextVar 副本里取到 tool_call
    → approval.request(tool_call_id=tool_call.id, ...)
  Shell 命令执行完毕
  → ToolResult(tool_call_id="...", return_value=ToolOk(output="file1\nfile2"))
  Future 被 resolve
  → future_done_callback 触发 → wire_send(ToolResult)  ← 前端显示工具结果
```

## 深度解析：`await on_tool_call` 为什么不等工具跑完

这里有个微妙的地方，先看 `callback` 和 `on_tool_call` 的实现：

```python
# utils/aio.py
async def callback(fn, *args, **kwargs):
    ret = fn(*args, **kwargs)
    if inspect.isawaitable(ret):
        return await ret   # ← 如果是协程就 await
    return ret             # ← 如果是普通函数就直接返回
```

```python
# kosong/__init__.py 里的 on_tool_call
async def on_tool_call(tool_call: ToolCall):
    tool_calls.append(tool_call)
    result = toolset.handle(tool_call)   # ← 关键在这里
    ...
```

---

### 关键在 `toolset.handle` 做了什么

```python
def handle(self, tool_call):
    ...
    return asyncio.create_task(_call())   # ← 同步返回 Task，立刻调度
```

`handle` 是**同步函数**，它做的是：解析参数（同步），然后 `asyncio.create_task(_call())` 把工具执行丢进事件循环、**立刻返回 Task**，不等结果。

所以 `await callback(on_tool_call, pending_part)` 虽然 await 了，但 `on_tool_call` 内部只做了：`tool_calls.append(tool_call)`（记录）、`toolset.handle(tool_call)`（返回 Task，工具在后台跑）、把 Task 存到 `tool_result_futures`——**没有等工具执行完**，`on_tool_call` 很快就 return 了，`await callback` 也随之返回。

---

### 为什么 `await on_tool_call` 不等工具跑完

```
await callback(on_tool_call, pending_part)
  ↓
await on_tool_call(pending_part)
  ↓
  tool_calls.append(...)             ← 同步，快
  result = toolset.handle(tool_call) ← 同步，返回 Task（工具开始在后台跑）
  tool_result_futures[id] = result   ← 同步，存起来
  return                             ← 立刻返回！
  ↓
await 结束，generate 继续 async for 取下一个 chunk
```

工具的实际执行（Shell 命令、文件读写）在 `asyncio.create_task(_call())` 创建的 Task 里，**和 **`**generate**`** 的主循环并发运行**。

---

### 时序图

```
generate 主循环          工具 Task（后台）
     │
     ├─ 收到 ToolCall chunk
     ├─ await on_tool_call()
     │     └─ create_task(_call())  ──→  Task 调度进事件循环
     ├─ on_tool_call 返回
     │                                   │ (等待 CPU 时间片)
     ├─ 继续 async for 取下一个 chunk    │
     ├─ 收到 TextPart                    │
     ├─ yield TextPart                   │
     │                                   ↓
     │                              await approval.request()
     │                              （等用户审批，让出 CPU）
     ├─ 收到更多 chunk...                │
     ├─ generate 完成，返回 result       │
     │                                   │（用户点 approve）
     │                              命令执行完毕
     │                              Future.set_result(ToolResult)
     ↓
await result.tool_results()    ←── 等所有 Future 都 resolve
```

---

### 一句话总结

`await callback(on_tool_call, ...)` 的 `await` 只是在等 `on_tool_call` 这个**协程函数本身执行完**（注册 Task），而不是等工具执行完。工具的实际执行被 `asyncio.create_task` 甩到后台并发跑，结果要到 `await result.tool_results()` 才统一收取。这是 asyncio 里"Fire and forget + 后续收集"的经典模式。

## 深度解析：`asyncio.gather(*tool_result_futures.values(), return_exceptions=True)`

---

### `*tool_result_futures.values()` 是什么语法

`tool_result_futures` 是一个字典：

```python
tool_result_futures: dict[str, ToolResultFuture] = {
    "call_1": Task(...),
    "call_2": Task(...),
    "call_3": Task(...),
}
```

`.values()` 取出所有 Future/Task，得到 `dict_values([Task1, Task2, Task3])`。`*` 是**解包运算符**，把可迭代对象展开成独立的位置参数：

```python
asyncio.gather(*[Task1, Task2, Task3])
# 等价于：
asyncio.gather(Task1, Task2, Task3)
```

如果不用 `*`，直接传列表会报错，因为 `gather` 期望的是多个独立参数，不是一个列表参数。

---

### `asyncio.gather` 是什么

`asyncio.gather` 同时等待多个协程/Task 完成，**并发执行**：

```python
# 三个 Task 同时在跑，gather 等所有都结束
results = await asyncio.gather(Task1, Task2, Task3)
# results = [Task1的结果, Task2的结果, Task3的结果]（顺序和参数一致）
```

顺序 `await` 和 `gather` 的时间差别很明显：顺序 `await` 总时间是 T1 + T2 + T3，而 `gather` 并发执行，总时间只是 max(T1, T2, T3)。

---

### `return_exceptions=True` 是什么

默认（`False`）：任何一个 Task 抛异常，`gather` 立刻抛出，其他 Task 仍在后台跑但结果被忽略。

`True`：所有 Task 都等完，异常**不抛出**，而是作为结果放进返回列表：

```python
results = await asyncio.gather(
    Task1,   # 正常完成，结果 = "ok"
    Task2,   # 抛 ValueError
    Task3,   # 正常完成，结果 = 42
    return_exceptions=True,
)
# results = ["ok", ValueError(...), 42]
# 不抛异常，调用方自己检查哪些是异常
```

---

### 这里为什么要这样做

看上下文：

```python
except (ChatProviderError, asyncio.CancelledError):
    # LLM 调用出错了，需要清理正在运行的工具 Task
    for future in tool_result_futures.values():
        future.remove_done_callback(future_done_callback)
        future.cancel()   # ← 取消所有工具 Task
    await asyncio.gather(*tool_result_futures.values(), return_exceptions=True)
    raise
```

取消 Task 后需要 `await` 等它们真正结束——Task 被取消不是立刻消失，需要一次事件循环才能清理干净。用 `return_exceptions=True` 是因为：被取消的 Task 会抛 `CancelledError`，如果不加这个参数，第一个 `CancelledError` 会从 `gather` 里冒出来，而此时我们正在 `except` 块里处理另一个异常，会形成异常链混乱。加了之后，所有 `CancelledError` 都被静默收进结果列表，我们不关心这些结果直接丢弃，然后继续 `raise` 原始异常。

**这里的 gather 不是为了拿结果，纯粹是为了等这些 Task 干净地结束，避免留下后台泄漏的任务。**

## `StepResult.tool_results()` 详解

### 数据结构回顾

```python
ToolResult           # 一次工具调用的最终结果（tool_call_id + return_value）
ToolResultFuture     # = Future[ToolResult]，asyncio.Future 的类型别名
_tool_result_futures # = dict[str, ToolResultFuture]，key 是 tool_call.id
```

`Future` 是 `asyncio.Future`，它是一个**容器**：工具在后台 Task 里跑，跑完了往 Future 里 `set_result()`；调用方 `await future` 就能拿到结果。

---

### ① 快速退出

```python
async def tool_results(self) -> list[ToolResult]:
    if not self._tool_result_futures:
        return []
```

如果这一步 LLM 没有发出任何工具调用（`_tool_result_futures` 为空字典），直接返回空列表，不进入任何 `await`。

---

### ② 按顺序 await 每个 Future

```python
try:
    results: list[ToolResult] = []
    for tool_call in self.tool_calls:
        future = self._tool_result_futures[tool_call.id]
        result = await future
        results.append(result)
    return results
```

关键点是**以 **`**tool_calls**`** 的顺序**遍历，而不是以 `_tool_result_futures.values()` 的字典顺序。这保证最终 `results` 列表与 LLM 发出工具调用的顺序一致，方便后续按位置对应回工具调用。

`await future` 的语义：Future 已完成（工具跑得快）则立即返回；Future 还没完成则挂起当前协程让出事件循环，等工具完成后再被唤醒。多个工具之间虽然是串行 `await`，但工具本身是**并发执行**的——它们在 `step()` 的 `on_tool_call` 回调里已经各自被 `create_task` 丢进事件循环了，现在只是依次"收割"结果。

---

### ③ finally 块：无论成功还是失败都清理

```python
finally:
    for future in self._tool_result_futures.values():
        future.cancel()
    await asyncio.gather(*self._tool_result_futures.values(), return_exceptions=True)
```

这是整个函数最精妙的地方，分两步。

**第一步 **`**future.cancel()**`：`finally` 在三种场景下都执行——正常完成、某个工具 Future 抛异常跳出循环、外部取消当前协程。对于正常完成，所有 Future 已 done，`cancel()` 是 no-op，无副作用。对于异常或取消，`for` 循环里还有未被 `await` 的 Future（后面那些工具还在跑），`cancel()` 向对应 Task 发送取消信号。

**第二步 **`**await asyncio.gather(..., return_exceptions=True)**`：仅仅 `cancel()` 不够，还必须 `await` 它们才能让 Task 真正结束。`return_exceptions=True` 让 gather 不因 Future 的异常或取消而自身抛出，把所有结果（含异常对象）收进列表后直接丢弃。效果是**"收尸"**：确保事件循环里没有任何游离的未被 await 的 Task，避免 Python 报 `Task was destroyed but it is pending!` 警告，也避免资源泄漏。

---

### 整体时序图

```
step() 调用期间（generate 在 stream 数据）：
  ┌── LLM stream ─────────────────────────────────┐
  │  on_tool_call("tool_A") → create_task(run_A)  │
  │  on_tool_call("tool_B") → create_task(run_B)  │
  │  ... 继续 stream 其他内容 ...                  │
  └────────────────────────────────────────────────┘
        ↓ generate 完成
  返回 StepResult（_tool_result_futures = {A: fut_A, B: fut_B}）

tool_results() 调用后：
  await fut_A   ← 等 tool_A 完成
  await fut_B   ← 等 tool_B 完成（tool_A 和 tool_B 是并发运行的）
  finally: cancel 所有 + gather 等待清理
```

---

### 为什么是 `finally` 而不是 `return` 后清理

因为 `return results` 执行后 `finally` 依然会跑。这里对所有 Future 调用 `cancel()` 看似多余（正常路径下都已完成），但这是一个**防御性设计**：

> 无论发生什么，只要离开 `tool_results()` 这个函数，所有后台 Task 就必须被清理掉。

这保证调用方不需要担心遗留任务，`StepResult` 对象在使用完后可以安全地被垃圾回收。

## `asyncio.shield` 详解

### 问题背景

```python
# wait for all tool results (may be interrupted)
results = await result.tool_results()

# shield the context manipulation from interruption
await asyncio.shield(self._grow_context(result, results))
```

注释已经说明了：`result.tool_results()` 可以被中断，`self._grow_context(...)` 必须保护、不允许被中断。为什么两者待遇不同？因为 `_grow_context` 在做写数据库操作：

```python
async def _grow_context(self, result: StepResult, tool_results: list[ToolResult]):
    await self._context.append_message(result.message)      # ① 把 LLM 回复写进历史
    if result.usage is not None:
        await self._context.update_token_count(result.usage.total)
    await self._context.append_message(tool_messages)        # ② 把工具结果写进历史
```

这是把这一轮 LLM 的回复和工具结果永久写入对话历史。如果这里被取消，上下文就会进入**半写入状态**：LLM 发了工具调用，但历史里没有工具结果；或者工具结果写了一半。下一轮 LLM 看到残缺的历史会产生混乱。

---

### `asyncio.shield` 的工作原理

`asyncio.shield(coro)` 的核心语义：外部取消只取消"包装壳"，不取消内部协程。

```
调用方 (CancelledError)
        │
        ▼
  await asyncio.shield(inner_coro)
        │
        │  ← 取消信号在这里被"挡住"
        │
  inner_coro 继续独立运行，直到完成
```

具体行为：`shield(inner_coro)` 内部把 `inner_coro` 包装成一个独立的 Task（调用 `asyncio.ensure_future`）；外部协程收到 `CancelledError` 时，shield 取消**外层等待**，让外部协程立刻抛出 `CancelledError`；但内部那个 Task **继续在后台跑，不受影响**，直到它自己完成。

对比不用 shield 的情况：

```python
# 不用 shield ← 外部取消时，_grow_context 立即中止
await self._grow_context(result, results)

# 用 shield ← 外部取消时，调用方立即得到 CancelledError
#              但 _grow_context 继续在后台完整执行到结束
await asyncio.shield(self._grow_context(result, results))
```

---

### 什么时候会有"外部取消"

在 kimi-cli 里，取消来自用户的 Ctrl+C / 中断信号。用户在工具执行期间随时可能按下 Ctrl+C，事件循环会向当前 `await` 的协程发送 `CancelledError`。

```
用户按 Ctrl+C
      │
      ▼
await result.tool_results()  ← 正在等工具跑完
      │ CancelledError 传来
      ▼
[tool_results 内部 finally 块清理 futures]
      │ 继续向上冒泡
      ▼
await asyncio.shield(self._grow_context(...))
      │  ← shield 拦截！
      │  外层立刻返回 CancelledError
      │  但 _grow_context 的 Task 还在事件循环里继续跑
      ▼
CancelledError 继续向 _step 的调用方传播
```

同时在后台：

```
_grow_context Task（独立运行）
  ├── append_message(result.message)   ✓
  ├── update_token_count(...)          ✓
  └── append_message(tool_messages)    ✓
  → 完整写入，对话历史保持一致
```

---

### shield 的注意事项

shield 不是"防止内部被取消"的万能药，有一个重要边界：如果 shield 自身所在的协程被取消后外层任务结束了，**内部 Task 成了孤儿**——它还在跑，但没有人在等它。Python 会在 GC 时打印 `Task was destroyed but it is pending!`。

但在这里这不是问题，因为 `_grow_context` 是一个**非常短暂的操作**（几次内存写入 + 可能的磁盘 IO），它很快就会完成，不会真正变成长期孤儿。这是 `shield` 的典型正确用法：**保护短暂的、必须原子完成的收尾操作**。

---

### 一句话总结

```python
await asyncio.shield(self._grow_context(result, results))
```

"即使用户现在取消，也要让 `_grow_context` 跑完，确保对话历史写入一致；但取消信号不要被吞掉，继续往上传播。"

|  | `await coro` | `await shield(coro)` |
| --- | --- | --- |
| 外部取消时 | coro 立即中止 | coro 继续在后台独立完成 |
| 调用方感知 | CancelledError | CancelledError（相同） |
| 数据一致性 | ❌ 可能写一半 | ✅ 保证完整写入 |

## Agent 取消机制全链路讲解

整个取消机制分为 4 层，从用户按键到 agent 优雅退出，每一层都有明确职责。

---

### 第一层：信号注册（UI 层）

用户按下 Ctrl+C，OS 发送 `SIGINT` 信号。但 kimi-cli 没有用 Python 默认的 `KeyboardInterrupt` 机制（那会直接杀死任何 `await` 点），而是**接管**了这个信号：

```python
def install_sigint_handler(
    loop: asyncio.AbstractEventLoop, handler: Callable[[], None]
) -> Callable[[], None]:
    try:
        loop.add_signal_handler(signal.SIGINT, handler)
        def remove() -> None:
            with contextlib.suppress(RuntimeError):
                loop.remove_signal_handler(signal.SIGINT)
        return remove
    except RuntimeError:
        # Windows fallback
        previous = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, lambda signum, frame: handler())
        ...
```

`loop.add_signal_handler` 是 asyncio 的**线程安全**信号注册方式，handler 会在事件循环的下一轮被调用，不会粗暴地在任意位置抛出异常。返回一个 `remove()` 函数用于还原信号处理器——agent 退出后必须恢复，否则下次 Ctrl+C 没有响应。

Shell UI 调用时：

```python
cancel_event = asyncio.Event()

def _handler():
    cancel_event.set()

loop = asyncio.get_running_loop()
remove_sigint = install_sigint_handler(loop, _handler)
```

SIGINT → `_handler()` → `cancel_event.set()`，这是信号传递的第一个转化点：把 OS 信号变成了一个 `asyncio.Event`。

---

### 第二层：取消传播（`run_soul`）

`run_soul` 是 Soul 和 UI 的连接枢纽，管理三个并发 Task：

```python
ui_task          = asyncio.create_task(ui_loop_fn(wire))
soul_task        = asyncio.create_task(soul.run(user_input))
cancel_event_task = asyncio.create_task(cancel_event.wait())

await asyncio.wait(
    [soul_task, cancel_event_task],
    return_when=asyncio.FIRST_COMPLETED,   # 谁先完成就继续
)
```

`asyncio.wait` + `FIRST_COMPLETED` 是核心：不管是 agent 自然结束还是用户取消，都能立即响应。之后的处理：

```python
if cancel_event.is_set():
    soul_task.cancel()
    try:
        await soul_task
    except asyncio.CancelledError:
        raise RunCancelled from None   # 包装成业务异常
else:
    cancel_event_task.cancel()
    soul_task.result()  # 重新抛出 soul_task 的异常
```

`**CancelledError**`** → **`**RunCancelled**`** 的转换很重要**：`CancelledError` 继承自 `BaseException`，会穿透 `except Exception`；`RunCancelled` 是普通业务异常，让上层 UI 可以用 `except RunCancelled` 精确捕获并展示"Interrupted by user"。

`finally` 块无论如何都会执行：

```python
finally:
    wire.shutdown()          # 关闭消息通道，UI 循环自然退出
    await wire.join()        # 等待 WireRecorder 把最后的消息写完
    await asyncio.wait_for(ui_task, timeout=0.5)  # 等 UI 退出
    _current_wire.reset(wire_token)               # 清理 ContextVar
```

---

### 第三层：`CancelledError` 在 agent 内部的传播

`soul_task.cancel()` 会向 `soul.run()` 内部当前 `await` 的位置注入 `CancelledError`。它在 `_step` 里有三个可能的命中点：

```
_step()
  │
  ├── await _kosong_step_with_retry()    ← ① LLM streaming 期间被取消
  │       └── await kosong.step(...)
  │               └── await generate(...)
  │                       └── async for part in stream:  ← CancelledError 注入
  │                               [kosong.step 的 except 块清理 futures]
  │
  ├── await result.tool_results()        ← ② 等工具结果时被取消
  │       [tool_results 的 finally 块取消所有未完成 future]
  │
  └── await asyncio.shield(_grow_context(...))  ← ③ 写历史时被取消
              [shield 允许外层立即返回 CancelledError]
              [但 _grow_context 继续在后台完整执行]
```

`CancelledError` 继承自 `BaseException` 而不是 `Exception`，所以**不会被 **`**except Exception**`** 捕获**，它会直接跳到 `finally` 块——`finally` 里取消 `approval_task`（停止审批请求的转发），然后 `CancelledError` 继续向上传播。

---

### 第四层：`_grow_context` 的特殊保护

这是整个取消链路中唯一"拦截"取消的地方。取消到达 `asyncio.shield(_grow_context(...))` 时：

```
CancelledError
       │
       ▼
asyncio.shield(...)
       │  ← 拦截：外层立刻得到 CancelledError
       │    但内部 Task 独立运行直到完成
       ▼
_grow_context Task（后台继续）:
  ① append_message(result.message)    ✓ LLM 回复写入历史
  ② update_token_count(...)           ✓ token 统计更新
  ③ append_message(tool_messages)     ✓ 工具结果写入历史
  → 历史保持一致，不会残缺
```

如果不用 `shield`，用户取消时历史可能只写了 LLM 回复，没有工具结果——下次继续对话时 LLM 会看到一个没有工具返回的工具调用，产生混乱。

---

### 完整取消时序图

```
用户按 Ctrl+C
      │
      ▼  (OS 发送 SIGINT)
install_sigint_handler 的 handler()
      │
      ▼
cancel_event.set()
      │
      ▼
run_soul 中的 asyncio.wait 醒来
      │
      ▼
soul_task.cancel()   ← 向 soul 内部注入 CancelledError
      │
      ▼
CancelledError 注入到当前 await 点（LLM stream / 工具等待）
      │
      ├─ [若在 tool_results()] → finally 块取消所有未完成 futures
      │                        → gather 等待清理 → CancelledError 向上传
      │
      ├─ [若在 shield()] → 外层立刻返回 CancelledError
      │                  → _grow_context 在后台独立完成（写入历史）
      │                  → CancelledError 向上传
      │
      ▼
_agent_loop 的 finally 块
      │
      ▼
approval_task.cancel() + await（清理审批 Task）
      │
      ▼
CancelledError 继续上传到 soul.run()
      │
      ▼
run_soul 捕获 CancelledError → raise RunCancelled
      │
      ▼
run_soul 的 finally 块：
  wire.shutdown()        ← 关闭消息通道，UI 循环自然退出
  await wire.join()      ← 等待 WireRecorder 把最后的消息写完
  await ui_task          ← 等 UI 退出（最多 0.5 秒）
  _current_wire.reset()  ← 清理 ContextVar
      │
      ▼
Shell.run_soul_command 捕获 RunCancelled
  console.print("[red]Interrupted by user[/red]")
  remove_sigint()  ← 必须：恢复默认 SIGINT 处理器
      │
      ▼
Shell 主循环继续，等待下一个用户输入
```

---

### 设计亮点总结

| 层次 | 机制 | 目的 |
| --- | --- | --- |
| 信号层 | `loop.add_signal_handler` | 线程安全地接管 SIGINT，不在随机位置抛 KeyboardInterrupt |
| 传播层 | `asyncio.Event` + `cancel_event_task` | 把 OS 信号转为 asyncio 可观察的事件 |
| 任务层 | `soul_task.cancel()` | 精准取消 soul，不影响 UI task |
| 保护层 | `asyncio.shield(_grow_context)` | 对话历史的写入是原子操作，不允许半途中断 |
| 清理层 | 各个 `finally` 块 | 逐层清理：futures → approval_task → wire → ContextVar |
| 异常转换 | `CancelledError` → `RunCancelled` | 让业务层可以精确处理"用户取消"语义，而非内部取消机制 |

## 为什么 `CancelledError` 只能在 `await` 处命中？

### 根本原因：Python 协程是协作式调度

asyncio 使用的是**协作式多任务（cooperative multitasking）**，而不是**抢占式（preemptive）**。

|  | 抢占式（线程） | 协作式（asyncio） |
| --- | --- | --- |
| 切换时机 | OS 随时强制切换 | 只在 `await` 处主动让出 |
| 中断位置 | 任意指令之间 | 只在 `await` 点 |
| 例子 | 线程的 `Thread.interrupt()` | `Task.cancel()` |

Python 协程的执行模型是：**一段代码从一个 **`**await**`** 点跑到下一个 **`**await**`** 点，这中间是不可被打断的原子执行**。

---

### 事件循环的工作原理

```
事件循环 = 一个大的 while True 循环，单线程执行

每一轮（iteration）:
  1. 检查有没有 IO 事件就绪
  2. 检查有没有定时器到期
  3. 取出一个就绪的 Task，运行它
  4. Task 一直跑，直到遇到 await（主动挂起），才把控制权还给事件循环
  5. 事件循环继续下一轮
```

关键：**第 4 步里，Task 持有 GIL，事件循环完全不能介入**。只有 Task 自己 `await` 了，事件循环才能干别的事（包括传递取消信号）。

---

### `Task.cancel()` 的实际机制

调用 `soul_task.cancel()` 时，并不是立刻向任何地方抛异常。它做的事是：

```python
# asyncio/tasks.py 内部（简化）
def cancel(self, msg=None):
    if self._fut_waiter:           # Task 当前正在等待某个 Future
        self._fut_waiter.cancel()  # 取消那个 Future
    else:
        self._must_cancel = True   # 标记：下次恢复时注入 CancelledError
```

然后在 Task 的内部驱动循环里，每次 Task 从 `await` 点被唤醒时，通过 `coro.throw(CancelledError)` 在协程**当前挂起的位置**（也就是上次 `await` 的地方）抛出异常，让协程从那里开始处理。

---

### 用代码直观感受

```python
async def my_coro():
    print("A")                     # ← 不可被中断
    x = 1 + 1                      # ← 不可被中断
    result = await something()     # ← 唯一可被取消的地方
    print("B")                     # ← 如果上面被取消，这里不会执行
    y = x * 2                      # ← 不可被中断
    await asyncio.sleep(1)         # ← 另一个可被取消的地方
    print("C")
```

取消只能发生在 `await something()` 或 `await asyncio.sleep(1)` 处，绝不会发生在 `x = 1 + 1` 或 `print("A")` 处。

---

### 为什么这样设计是优点

**数据一致性更容易保证**：因为只有 `await` 处才会被打断，两个 `await` 之间的代码块是原子的：

```python
# 这两行之间绝不会被取消，list 不会处于半更新状态
self._list.append(item_a)
self._list.append(item_b)
await some_io()   # ← 只有这里才可能被取消
```

如果是抢占式（线程），你需要用锁保护每一个临界区。

`**asyncio.shield**`** 才能成立**：正因为知道取消只在 `await` 处注入，shield 才能精确地"在这个 `await` 处拦截取消，但不影响内部协程继续跑"。如果是抢占式，shield 根本无从实现。

**这就是 **`**_grow_context**`** 能被 shield 保护的原因**：`_grow_context` 内部的三个 `await` 点可以正常执行完，因为取消信号被 shield 拦在了外层，没有传进去。

---

### 和线程的对比

```
线程（抢占式）:
  thread.interrupt()
  → OS 可以在任意两条机器指令之间切换
  → 你永远不知道会在哪里被打断
  → 需要大量锁来保护共享状态

asyncio（协作式）:
  task.cancel()
  → 只能在 await 点注入 CancelledError
  → 非 await 的纯计算代码是安全的
  → 只需要在跨 await 的操作上考虑取消安全
```

---

### 一句话总结

因为 asyncio 是协作式的，协程只有在主动 `await`（让出控制权）的时候，事件循环才有机会向它注入 `CancelledError`。纯 Python 计算代码（没有 `await`）在执行期间，事件循环完全没有机会介入，所以取消信号只能等到下一个 `await` 才能生效。这是协作式调度的本质特性，不是巧合，也不是限制，是设计选择。

---

## `await` 一个 `async def` 函数，到底发生了什么？

### 先区分两个概念：协程对象 vs Task

Python 里有三个相关但不同的概念：

| 概念 | 创建方式 | 是否占用独立调度槽 |
| --- | --- | --- |
| **协程对象（coroutine object）** | 调用 `async def` 函数 | 否，嵌入调用方 |
| **Task** | `asyncio.create_task(coro)` | 是，独立调度 |
| **Future** | `asyncio.Future()` | 是，等待外部结果 |

---

### `await async_func()` 的真实行为

```python
result = await _kosong_step_with_retry()
```

这里发生的事：

1. `_kosong_step_with_retry()` 调用 → 创建一个**协程对象**（coroutine object）
2. `await` 这个协程对象 → 把它**内联到当前协程的调用栈里**直接执行
3. **没有新的 Task，没有新的调度槽**，就是函数调用

类比成同步代码：

```python
# async 版本
result = await _kosong_step_with_retry()

# 等价于同步的
result = _kosong_step_with_retry_sync()
```

本质上是一样的——只是这个函数内部可以再 `await` 别的东西。

---

### 用 CPython 内部视角看

```python
async def outer():
    result = await inner()   # ← 这里

async def inner():
    await asyncio.sleep(1)
    return 42
```

执行时的调用栈（不是两个独立 Task，是同一个 Task 的栈帧链）：

```
Task（唯一的调度单元）
  └── outer() 栈帧
        └── inner() 栈帧        ← await 让 inner 入栈
              └── asyncio.sleep(1) ← 真正挂起的地方
```

`await inner()` 并不挂起 outer，它只是把控制权交给 inner 继续走。只有当 inner 内部碰到真正的 IO 挂起（`asyncio.sleep`、socket 读写等）时，整个链才一起挂起，让出事件循环。

---

### 什么时候才会新建 Task？

只有显式调用时才会新建独立 Task：

```python
# ✅ 新建 Task：独立调度，并发运行
task = asyncio.create_task(some_coro())

# ✅ 新建 Task（等价）
task = asyncio.ensure_future(some_coro())

# ❌ 不新建 Task：内联执行，串行
result = await some_coro()
```

---

### 回到 `_kosong_step_with_retry` 的例子

```python
async def _kosong_step_with_retry() -> StepResult:
    return await self._run_with_connection_recovery(
        "step",
        _run_step_once,
        chat_provider=chat_provider,
    )

result = await _kosong_step_with_retry()
```

调用链全部是内联的，共享同一个 Task：

```
soul_task（唯一 Task）
  └── _step()
        └── _kosong_step_with_retry()        ← await，入栈
              └── _run_with_connection_recovery()  ← await，入栈
                    └── _run_step_once()           ← await，入栈
                          └── kosong.step(...)     ← await，入栈
                                └── generate(...)  ← await，入栈
                                      └── async for part in stream  ← 真正挂起 IO
```

整条链都在同一个 Task 里。这就是为什么：

- `soul_task.cancel()` 能取消深层的 `generate` 里的 `async for` —— 因为它们同属一个 Task
- 取消信号沿调用栈**从下往上**传播 `CancelledError`，每一层都可以用 `try/except` 捕获或让它继续冒泡

---

### 一句话总结

> `**await async_func()**`** 不创建新 Task，协程对象直接内联到当前 Task 的调用栈里执行，就像普通函数调用一样。只有 **`**asyncio.create_task()**`** 才会创建新的独立 Task，使两个协程真正并发调度。**

---

## `Task.cancel()` 的作用边界

### 结论先行

```
soul_task.cancel()
  ✅ 能取消：soul_task 调用栈上的所有内联协程（await chain）
  ❌ 不能取消：由 create_task() 创建的其他 Task
```

---

### 为什么取消不了其他 Task？

`Task.cancel()` 的实现本质是：

```python
# asyncio/tasks.py（CPython 简化）
def cancel(self):
    waiter = self._fut_waiter   # 当前 Task 正在等待的 Future/Task
    if waiter:
        waiter.cancel()         # 只取消它正在 await 的那一个东西
```

如果 soul_task 正在 `await approval_task`，那 `soul_task.cancel()` 会取消 `approval_task`。
但如果 soul_task **没有 await** approval_task（它们是独立并发的），那 approval_task 完全不受影响。

---

### 项目里的实例：`approval_task`

来看 `_agent_loop` 里最典型的例子：

```python
async def _agent_loop(self) -> TurnOutcome:
    # ...
    while True:
        # ...
        approval_task = asyncio.create_task(_pipe_approval_to_wire())
        try:
            # ...
            step_outcome = await self._step()   # soul_task 在这里挂起
        except Exception:
            wire_send(StepInterrupted())
            raise
        finally:
            approval_task.cancel()   # ← 必须手动取消！
            with suppress(asyncio.CancelledError):
                try:
                    await approval_task
                except Exception:
                    logger.exception("Approval piping task failed")
```

`approval_task` 和 soul_task **是两个独立的 Task，并发运行**：

```
soul_task                       approval_task
   │                                │
   │ await self._step()             │ while True:
   │   (在这里挂起等 IO)             │     request = await fetch_request()
   │                                │     wire_send(request)
   │   <-- 用户取消 -->              │     resp = await wire_request.wait()
   │                                │     ...（还在跑）
   │ CancelledError ↑               │
   │ finally:                       │
   │   approval_task.cancel() ──────┤← 手动发送取消信号
   │   await approval_task  ────────┤← 等它真正停下来
```

**如果不手动 **`**cancel()**`：soul_task 结束后，`approval_task` 会成为**孤儿 Task**，继续在后台死循环，永远不会停下。

---

### 项目里的实例：工具执行 Task

再看 `kosong/step` 里的工具执行：

```python
async def on_tool_call(tool_call: ToolCall):
    tool_calls.append(tool_call)
    result = toolset.handle(tool_call)   # ← handle 内部 create_task

    if isinstance(result, ToolResult):
        future = ToolResultFuture()
        future.set_result(result)
        tool_result_futures[tool_call.id] = future
    else:
        result.add_done_callback(future_done_callback)
        tool_result_futures[tool_call.id] = result   # ← 是个独立 Task
```

工具的执行 Task 是独立的，soul_task 取消后它们还在跑。所以 `tool_results()` 的 finally 块必须手动清理：

```python
        finally:
            # one exception should cancel all the futures to avoid hanging tasks
            for future in self._tool_result_futures.values():
                future.cancel()    # ← 逐个手动取消
            await asyncio.gather(*self._tool_result_futures.values(), return_exceptions=True)
```

同理，`step()` 函数在捕获到 `CancelledError` 时也做同样的清理：

```python
    except (ChatProviderError, asyncio.CancelledError):
        # cancel all the futures to avoid hanging tasks
        for future in tool_result_futures.values():
            future.remove_done_callback(future_done_callback)
            future.cancel()
        await asyncio.gather(*tool_result_futures.values(), return_exceptions=True)
        raise
```

---

### 项目里的实例：`_grow_context` 的 shield

这是反向的例子——soul_task 已经在传播 `CancelledError`，但我们**不想**让某个操作被取消：

```python
        await asyncio.shield(self._grow_context(result, results))
```

`asyncio.shield` 的内部实现：它把 `_grow_context` 包进一个**新的独立 Task**：

```python
# asyncio/tasks.py（简化）
def shield(arg):
    inner = ensure_future(arg)   # 创建独立 Task
    outer = Future()

    def _inner_done(inner):
        if outer.cancelled():    # 外层已取消，但 inner 完成了，正常处理
            ...
        else:
            outer.set_result(inner.result())

    def _outer_done(outer):
        if not inner.done():
            inner.remove_done_callback(_inner_done)
            # 注意：这里故意不取消 inner！

    inner.add_done_callback(_inner_done)
    outer.add_done_callback(_outer_done)
    return outer
```

**正因为 inner 是独立 Task**，外部的 `CancelledError` 不能穿透进去。soul_task 被取消，只取消了 `outer`（一个 Future 壳），`inner`（真正执行 `_grow_context` 的 Task）继续跑。

---

### 完整的 Task 树和取消关系

```
事件循环
  │
  ├── soul_task
  │     └── [await chain 调用栈]
  │           └── _agent_loop
  │                 └── _step
  │                       └── kosong.step
  │                             └── generate (stream IO 挂起点)
  │
  ├── approval_task                  ← 独立，需 approval_task.cancel()
  │     └── _pipe_approval_to_wire
  │
  ├── tool_task_A                    ← 独立，需 future.cancel()
  │     └── run shell command A
  │
  ├── tool_task_B                    ← 独立，需 future.cancel()
  │     └── run web search B
  │
  └── _grow_context_task             ← 独立（shield 创建），故意不取消
        └── _grow_context
```

`soul_task.cancel()` 只影响第一棵树（调用栈）。其他 Task 各自独立，必须用各自的机制来管理。

---

### 三种"别的机制"总结

项目里用到的全部三种：

```
① 手动 cancel + await
   approval_task.cancel()
   await approval_task
   → 用于：必须停止的后台循环（approval piping）

② Future.cancel() + gather 清理
   for f in futures: f.cancel()
   await asyncio.gather(*futures, return_exceptions=True)
   → 用于：工具执行 Task（取消后等待清理）

③ asyncio.shield（反向：阻止取消传入）
   await asyncio.shield(self._grow_context(...))
   → 用于：必须完整执行的收尾操作（历史写入）
```

---

### 一句话总结

> `**Task.cancel()**`** 只沿着 **`**await**`** 调用链传播，无法跨越 **`**create_task()**`** 的边界。独立 Task 必须用手动 **`**cancel()**`** + **`**await**`** 的方式来清理；而 **`**asyncio.shield**`** 正是利用这一边界，把需要保护的操作隔离在独立 Task 里，使取消信号无法穿透进去。**

---

## `future.cancel()` 是同步调用

```python
finally:
    for future in self._tool_result_futures.values():
        future.cancel()    # ← 同步，立即返回，不 await
    # for 循环结束后，所有 Task 都收到了取消信号
    await asyncio.gather(...)   # ← 这里才是真正等待
```

`future.cancel()` 做的事非常轻量：

```python
# asyncio/futures.py（CPython 简化）
def cancel(self):
    if self.done():
        return False          # 已完成，什么都不做
    self._state = _CANCELLED  # 或者标记 _must_cancel
    self.__schedule_callbacks()  # 通知事件循环"这个 Future 需要处理"
    return True               # 立即返回
```

它只是**登记一个意图**，并不等 Task 真正停下来。

---

### 完整时序

```
finally 块开始
  │
  ├── future_A.cancel()  → 给 Task_A 发"取消"信号，立即返回
  ├── future_B.cancel()  → 给 Task_B 发"取消"信号，立即返回
  ├── future_C.cancel()  → 给 Task_C 发"取消"信号，立即返回
  │   （for 循环结束，此时三个 Task 只是"被通知了"，还没真正停）
  │
  └── await asyncio.gather(A, B, C, return_exceptions=True)
        │
        │ 当前协程在这里挂起，把控制权交给事件循环
        │
        │ 事件循环开始处理取消：
        │   Task_A 在自己的下一个 await 点收到 CancelledError → 结束
        │   Task_B 在自己的下一个 await 点收到 CancelledError → 结束
        │   Task_C 在自己的下一个 await 点收到 CancelledError → 结束
        │
        │ 三个都 done 了，gather 完成
        │
        当前协程恢复
```

---

### 为什么要这样设计（而不是逐个 await cancel）？

对比另一种写法：

```python
# 低效写法：串行等待
for future in futures:
    future.cancel()
    await future   # ← 等 A 停了，再发 B 的取消，再等 B 停了...
```

```python
# 项目的写法：并行等待
for future in futures:
    future.cancel()   # 先把所有取消信号全发出去
await asyncio.gather(*futures)  # 再一起等所有人停
```

项目的写法让所有 Task **同时**开始响应取消，而不是排队串行处理。假设每个 Task 需要 100ms 才能停下：

- 串行：3 个 Task × 100ms = 300ms
- 并行：max(100ms, 100ms, 100ms) = 100ms

---

### 一句话总结

> `**future.cancel()**`** 是同步的，只是投递一个取消信号就立刻返回，Task 实际停下来是异步的。所以先用 for 循环把所有信号一口气全发出去，再用一个 **`**await gather**`** 统一等待所有 Task 真正结束——这样所有 Task 是并发停止的，而不是串行。**

---

## `_grow_context` 详解

### 这个函数的定位

它是一步 LLM 对话后的**"账本记录员"**——把这一轮发生的所有事情（LLM 说了什么、工具返回了什么）永久写入对话历史，为下一轮对话做好准备。

函数接收两个参数：

- `result: StepResult` → kosong 的 step 结果，包含 LLM 回复的 message
- `tool_results: list[ToolResult]` → 所有工具执行完毕后的结果列表

---

### 第一段：把工具结果转换成 Message

```python
tool_messages = [tool_result_to_message(tr) for tr in tool_results]
```

`ToolResult`（来自 kosong）长这样：

```
ToolResult
  ├── tool_call_id: str       ← 对应 LLM 发出的哪个 tool_call
  └── return_value: ToolReturnValue
        ├── is_error: bool    ← 成功还是失败
        ├── output: str | list[ContentPart]  ← 工具的实际输出（给 LLM 看）
        ├── message: str      ← 附加说明（给 LLM 看）
        └── display: list[DisplayBlock]      ← 给用户看的展示内容（不进 context）
```

`tool_result_to_message` 把它转成标准的 `Message(role="tool", ...)` 格式，LLM 协议要求工具结果必须以 `role="tool"` 的消息形式回传。转换逻辑是：

```
is_error=False:
  content = [system(message)] + output_parts
  如果都为空 → [system("Tool output is empty.")]

is_error=True:
  content = [system("ERROR: {message}")] + output_parts
  如果是 ToolRuntimeError → 还追加 "This is an unexpected error..."
```

注意 `display` 字段完全不进入 Message——它只用于 UI 展示，跟 LLM 无关。

---

### 第二段：能力检查（guard）

```python
for tm in tool_messages:
    if missing_caps := check_message(tm, self._runtime.llm.capabilities):
        raise LLMNotSupported(self._runtime.llm, list(missing_caps))
```

工具可能返回图片、视频等多模态内容，但不是所有 LLM 都支持。`check_message` 扫描消息的 content parts：

```python
# soul/message.py
def check_message(message, model_capabilities):
    capabilities_needed = set()
    for part in message.content:
        if isinstance(part, ImageURLPart):   → 需要 "image_in"
        elif isinstance(part, VideoURLPart): → 需要 "video_in"
        elif isinstance(part, ThinkPart):    → 需要 "thinking"
    return capabilities_needed - model_capabilities  # 缺少的能力
```

如果工具返回了图片，但当前 LLM 不支持图片输入，这里直接 `raise LLMNotSupported`，防止把不支持的内容送给 LLM 导致 API 报错。

这是一个**提前失败（fail-fast）**的设计——在写入 context 之前就检查，不做无用功。

---

### 第三段：三次写入 context

```python
await self._context.append_message(result.message)        # ① LLM 回复
if result.usage is not None:
    await self._context.update_token_count(result.usage.total)  # ② token 统计
await self._context.append_message(tool_messages)         # ③ 工具结果
```

每次写入都做两件事（看 `Context.append_message`）：

```python
async def append_message(self, message):
    messages = [message] if isinstance(message, Message) else message
    self._history.extend(messages)          # 1. 写内存（list）
    async with aiofiles.open(..., "a") as f:
        for msg in messages:
            await f.write(msg.model_dump_json(...) + "\n")  # 2. 写磁盘（JSONL）
```

**内存 + 磁盘双写**，保证进程重启后能从文件恢复。

`update_token_count` 也类似：

```python
async def update_token_count(self, token_count: int):
    self._token_count = token_count   # 内存
    async with aiofiles.open(..., "a") as f:
        await f.write(json.dumps({"role": "_usage", "token_count": token_count}) + "\n")  # 磁盘
```

写入的顺序非常重要，必须严格按照 **LLM 协议的消息顺序**：

```
历史里的最后几条（写入前）:
  ... user message
  ... (各种历史)

写入后:
  ... user message
  ... (各种历史)
  assistant message  ← ① result.message（含 tool_calls）
  tool message A     ← ③ tool_messages[0]（对应 tool_call A 的结果）
  tool message B     ← ③ tool_messages[1]（对应 tool_call B 的结果）
```

如果顺序乱了，LLM 会报错（OpenAI 等 API 严格要求 tool 消息必须紧跟在包含对应 tool_call 的 assistant 消息后面）。

---

### 第四段：token 统计的时机选择

```python
# token count of tool results are not available yet
```

注释很耐人寻味。

`result.usage.total` 是 LLM 返回的总 token 数（输入 + 输出），**但这个数字来自 LLM 的上一次回复**，还不包含工具结果的 token。工具结果要等到**下一次 LLM 调用时才会被计入输入 token**。

所以 token 统计在 `append_message(result.message)` 之后、`append_message(tool_messages)` 之前更新：

```
context.token_count 的含义：
  "到目前为止，LLM 最后一次报告的 total token 数"
  （工具结果的 token 数还不知道，等下一轮 LLM 调用后才会更新）
```

这是合理的近似——用来判断是否需要触发上下文压缩，不需要精确到每一条消息。

---

### 数据流总览

```
StepResult                         tool_results
  └── message (assistant)            └── [ToolResult_A, ToolResult_B]
        ├── content: [TextPart...]         ├── tool_call_id: "call_A"
        └── tool_calls: [...]              │   return_value: ToolOk(output="...")
                                           └── tool_call_id: "call_B"
                                               return_value: ToolError(message="...")
                          ↓
                  tool_result_to_message()
                          ↓
                  tool_messages: [Message(role="tool", ...), ...]
                          ↓
                  check_message() 能力验证
                          ↓
            context.append_message(result.message)    → 内存 + 磁盘
            context.update_token_count(total)         → 内存 + 磁盘
            context.append_message(tool_messages)     → 内存 + 磁盘
```

这也是为什么这个函数必须用 `asyncio.shield` 保护——三次写入必须全部完成，任何一次中断都会导致历史状态不完整，下一轮 LLM 会看到残缺的对话结构。

---

## StatusUpdate 与 token 计数更新

### 这段代码在干什么

```python
status_update = StatusUpdate(token_usage=result.usage, message_id=result.id)
if result.usage is not None:
    # mark the token count for the context before the step
    await self._context.update_token_count(result.usage.input)
    snap = self.status
    status_update.context_usage = snap.context_usage
    status_update.context_tokens = snap.context_tokens
    status_update.max_context_tokens = snap.max_context_tokens
wire_send(status_update)
```

这段代码做了两件独立的事，只是被组合在一起：

1. **更新 context 的 token 计数**（内部状态）
2. **向 UI 发送状态快照**（外部通知）

---

### 第一件事：更新 token 计数

```python
await self._context.update_token_count(result.usage.input)
```

注意这里用的是 `result.usage.input`（输入 token），而不是 `result.usage.total`（总 token）。

`TokenUsage` 的结构：

```
TokenUsage
  ├── input_other          ← 普通输入 token
  ├── input_cache_read     ← 从缓存读取的输入 token
  ├── input_cache_creation ← 用于创建缓存的输入 token
  ├── output               ← 输出 token
  ├── .input  = input_other + cache_read + cache_creation  ← 总输入
  └── .total  = .input + .output                           ← 总计
```

**为什么这里只用 **`**.input**`**，而 **`**_grow_context**`** 里用的是 **`**.total**`**？**

这两次 `update_token_count` 记录的是**不同时刻的快照**：

```
时间轴：

[step 开始]
  context 里有：user_msg + 历史...
  LLM 调用，消耗 input tokens = 历史长度

[LLM 返回 result]
         ↑ 此刻
  result.usage.input = LLM 看到的上下文大小（不含本轮 LLM 回复）
         │
         └─→ update_token_count(result.usage.input)
             "记录：LLM 这次调用消耗了多少输入 token"
             用于判断是否需要压缩：if context_usage > 85%

[等工具执行完]
[_grow_context 写入 assistant message + tool messages]
         ↑ 此刻
  result.usage.total = input + output，更完整
         │
         └─→ update_token_count(result.usage.total)
             "记录：这一轮完整对话用掉了多少 token"
```

简单说：**第一次是为了让状态栏能立刻显示准确的"当前上下文占用率"**，用 `.input` 是因为此时 output 还没写入 context，用 input 更准确反映当前 context 的大小。

---

### 第二件事：构造并发送 StatusUpdate

```python
snap = self.status    # StatusSnapshot { context_usage, context_tokens, max_context_tokens, ... }
status_update.context_usage = snap.context_usage
status_update.context_tokens = snap.context_tokens
status_update.max_context_tokens = snap.max_context_tokens
wire_send(status_update)
```

`StatusUpdate` 是一个 Wire 消息，UI 收到后更新状态栏。它包含两类信息：

| 字段 | 来源 | 含义 |
| --- | --- | --- |
| `token_usage` | `result.usage` | 本轮 LLM 调用的 token 消耗（input / output 分项） |
| `message_id` | `result.id` | 本轮 LLM 回复的消息 ID |
| `context_usage` | `snap` | 当前上下文占用率（百分比） |
| `context_tokens` | `snap` | 当前上下文 token 数 |
| `max_context_tokens` | `snap` | 模型最大上下文窗口 |

`StatusUpdate` 的 `None` 字段表示"无变化"——如果 LLM 没有返回 usage（`result.usage is None`），UI 就只拿到 message_id，其他字段保持上次的值不变。

---

### 为什么是这个时机发送？

```
_step() 的时间线：

  ①  result = await _kosong_step_with_retry()   ← LLM stream 完成
  ②  update_token_count(result.usage.input)      ← 更新内存计数
  ③  wire_send(status_update)                    ← ✅ 此处发送
  ④  results = await result.tool_results()       ← 等工具执行完
  ⑤  asyncio.shield(_grow_context(...))          ← 写入历史
```

选在 ③ 而不是更晚，是因为：

- **LLM 刚回复完**，用户刚看到 LLM 的回答，这时候最需要更新状态栏——告诉用户"这次调用花了多少 token、上下文还剩多少空间"
- ④ 等工具可能要花很长时间（几秒到几分钟），如果等工具跑完再更新状态，用户会长时间看到过期的数字
- ③ 的数字虽然不是最终值（没包含 output token），但已经足够准确，足以让用户判断上下文健康度

---

### 一句话总结

> **这段代码在 LLM 刚回复完的第一时间，用 **`**input**`** token 数更新内部计数（供压缩判断用），然后立刻把上下文占用率 + 本轮 token 消耗打包成 **`**StatusUpdate**`** 发给 UI 更新状态栏——选择这个时机是为了让用户尽早看到准确的上下文使用情况，而不是等到工具执行完后才更新。**
