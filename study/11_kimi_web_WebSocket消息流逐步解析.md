# kimi web WebSocket 消息流逐步解析

本文对照一次完整的脚本运行输出，逐步解释 `session_stream` 每个阶段发生了什么。

---

## STEP 1 — 创建 Session

```
POST /api/sessions/  →  session_id = 04fd4fe2...

```

脚本调用 `httpx.AsyncClient` 发了一个 HTTP POST，服务端在 `~/.kimi/sessions/` 目录下创建了一个空的 session 文件夹（`context.jsonl` 等），返回 session 的元数据。此时 **worker 子进程还没有启动**，session 只是一个目录。

---

## STEP 2 — 建立 WebSocket 连接

```
ws://127.0.0.1:5494/api/sessions/04fd4fe2.../stream

```

`websockets.connect(...)` 发起 WebSocket 握手（HTTP Upgrade）。对应 `sessions.py` 里的 `session_stream` 函数开始执行。

---

## STEP 3 — 等服务端初始化

这一步最重要，服务端做了几件事：

### ① `history_complete` ← 服务端发

```
<< history_complete (id=2cfb572a...)

```

服务端检查 `wire.jsonl` 是否存在（新 session 没有历史），直接发 `history_complete`。这是一个**同步信号**，告诉客户端："历史回放（如有）已结束，你可以继续了"。

对应代码：

```Python
        if not await send_history_complete(websocket):
            logger.debug("WebSocket disconnected during history replay")
            return

```

（`sessions.py:1122`）

### ② `session_status state=idle` ← 服务端发

```
<< session_status state=idle  worker_id=941352f4...

```

服务端调用 `session_process.start()` 启动了 worker 子进程（`kimi --wire`），子进程初始化完成后，`process.py` 里的 `_read_loop` 读到了 worker 的就绪信号，把 `session_status` 广播给所有已连接的 WebSocket。

`idle` = worker 进程活着、已初始化、**等待 prompt**。

---

## STEP 4 — initialize 握手

```
>> method=initialize  id=67305fd4...

```

客户端发 `initialize`，告诉服务端自己是谁、支持什么能力。这是 Wire 协议的握手。

注意：**initialize 的响应出现在了 STEP 6**，不是紧接着 STEP 4。原因是 `initialize` 消息要穿越两层：

```
WebSocket → SessionProcess.send_message() → worker stdin → wire/server.py → 处理 → stdout → SessionProcess._read_loop → WebSocket 广播

```

这是一个完整的异步旅程，所以响应稍有延迟。在等 initialize 响应之前，脚本先发了 prompt（STEP 5），服务端先处理了别的消息（`session_status state=busy`），initialize 的响应夹在 STEP 6 里出现了。

---

## STEP 5 — 发送 Prompt

```
>> method=prompt  id=4e328a08...  user_input="你好，请用一句话介绍一下你自己"

```

脚本发 `prompt` 消息，通过 `session_process.send_message()` 写入 worker 的 stdin。

---

## STEP 6 — 流式响应（最核心的部分）

这是一次完整的 AI 对话 Turn，按事件顺序解释：

### ① `session_status state=busy`

```
<< session_status state=busy

```

worker 收到 prompt，开始处理，状态从 `idle` 变 `busy`。这个状态变更是 worker 主动通过 Wire 通知的，`SessionProcess._read_loop` 读到后广播给所有 WebSocket。

### ② initialize 的响应（迟到了）

```
<< method=? id=67305fd4...
   {"result": {"protocol_version": "1.3", "server": {"name": "Kimi Code CLI", "version": "1.17.0"}, "slash_commands": [...]}}

```

这是 STEP 4 发的 `initialize` 的**响应**，由于是异步的，它在 STEP 6 才到。`method=?` 是脚本的打印逻辑对 JSON-RPC response（没有 method 字段）的显示方式。响应里包含了服务端信息和支持的 slash commands 列表。

### ③ `TurnBegin` → `StepBegin`

```
<< event:TurnBegin {'user_input': [{'type': 'text', 'text': '你好...'}]}
<< event:StepBegin n=1

```

Agent 开始一个新的 Turn，Step 编号从 1 开始。`TurnBegin` 把用户原始输入回传过来，`StepBegin` 表示第一步 LLM 调用开始了。

### ④ `ContentPart type=think` — 思考过程（流式）

```
<< event:ContentPart {'type': 'think', 'think': '用户'}
<< event:ContentPart {'type': 'think', 'think': '用'}
...

```

这是 LLM 的 **thinking（推理链）**，逐字流式输出。每个 `ContentPart` 都是一个 token 或几个 token 的小片段。把所有 `think` 字段拼起来就是完整的思考过程：

> "用户用中文问我，要求用一句话介绍自己。这是一个简单的问候/介绍问题，不需要使用任何工具。我应该用中文回复。我是 Kimi Code CLI，Kimi 智能助手家族的命令行版本，擅长编写代码..."

### ⑤ `ContentPart type=text` — 实际回复（流式）

```
<< event:ContentPart {'type': 'text', 'text': '你好'}
<< event:ContentPart {'type': 'text', 'text': '！'}
...

```

LLM 的正式回复，同样逐字流式。把所有 `text` 拼起来就是：

> "你好！我是 **Kimi Code CLI**，Kimi 智能助手家族的命令行版本，擅长编写代码、处理文件、分析数据和执行各种系统任务。"

### ⑥ `StatusUpdate`

```
<< event:StatusUpdate tokens=6886 usage=0.026...

```

本次 Step 完成后，报告 context 使用情况：当前已用 **6886 tokens**，占最大 context 的 **2.6%**。

### ⑦ `TurnEnd`

```
<< event:TurnEnd

```

整个 Turn 结束，session 状态会回到 `idle`，可以接受下一条 prompt。

---

## 完整消息流总结

```
客户端                              服务端 (sessions.py)         Worker (kimi --wire)
  │                                      │                              │
  ├──── WebSocket 连接 ──────────────────►│                              │
  │                                      │── wire.jsonl 有历史? ───────► │
  │◄─── history_complete ────────────────┤    (新session: 没有)         │
  │                                      │── session_process.start() ──►│ (启动子进程)
  │◄─── session_status(idle) ────────────┤◄── Wire: 就绪信号 ───────────┤
  │                                      │                              │
  ├──── initialize ──────────────────────►│── send to worker stdin ─────►│
  ├──── prompt ──────────────────────────►│── send to worker stdin ─────►│
  │◄─── session_status(busy) ────────────┤◄── Wire: busy 状态 ──────────┤
  │◄─── initialize response ─────────────┤◄── Wire: init 响应 ──────────┤
  │◄─── event:TurnBegin ─────────────────┤◄── Wire: TurnBegin ──────────┤
  │◄─── event:StepBegin ─────────────────┤◄── Wire: StepBegin ──────────┤
  │◄─── event:ContentPart(think)×N ──────┤◄── Wire: 思考流 ─────────────┤
  │◄─── event:ContentPart(text)×N ───────┤◄── Wire: 文本流 ─────────────┤
  │◄─── event:StatusUpdate ──────────────┤◄── Wire: token 用量 ─────────┤
  │◄─── event:TurnEnd ───────────────────┤◄── Wire: TurnEnd ────────────┤

```
