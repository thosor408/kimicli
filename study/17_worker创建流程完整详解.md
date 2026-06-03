# worker 创建流程完整详解

现在所有关键信息都有了，来完整讲解 worker 的创建流程。

---

## 全流程概览

```Plain
父进程（FastAPI web server）
    │
    │  SessionProcess.start()
    │  asyncio.create_subprocess_exec(python -m kimi_cli.web.runner.worker <uuid>)
    │
    ▼
子进程（worker）启动，执行 main()
    │
    ├── 1. set_process_title("kimi-code-worker")
    ├── 2. 解析命令行参数：UUID
    ├── 3. enable_logging()
    └── 4. asyncio.run(run_worker(session_id))
                │
                ├── 5. load_session_by_id(session_id)     ← 从磁盘加载 session
                ├── 6. 读取 MCP 配置文件
                ├── 7. KimiCLI.create(session, ...)        ← 创建 AI 主体
                │           │
                │           ├── 加载 config
                │           ├── 创建 LLM 客户端
                │           ├── Runtime.create(...)
                │           ├── load_agent(agent_file)
                │           ├── Context.restore()          ← 恢复历史对话
                │           └── 构造 KimiSoul
                │
                └── 8. kimi_cli.run_wire_stdio()           ← 启动 Wire 服务
                            │
                            └── WireServer(soul).serve()
                                    │
                                    ├── 连接 stdin/stdout 作为 Wire 管道
                                    ├── _read_loop()       ← 读父进程发来的 JSON-RPC
                                    └── _write_loop()      ← 往 stdout 写 JSON-RPC

```

---

## 第一阶段：`main()` — 进程入口

```Python
def main() -> None:
    set_process_title("kimi-code-worker")   # 1

    session_id = UUID(sys.argv[1])          # 2：从命令行取 UUID

    enable_logging(debug=False)             # 3：日志初始化

    asyncio.run(run_worker(session_id))     # 4：启动异步主函数

```

`**set_process_title("kimi-code-worker")**` — 修改进程名字，这样 `ps aux` 里看到的不是 `python`，而是 `kimi-code-worker`，方便识别和调试。

`**asyncio.run(...)**` — 为这个子进程创建一个全新的事件循环，跑 `run_worker`。子进程有自己独立的事件循环，与父进程完全隔离。

---

## 第二阶段：`run_worker()` — 初始化 KimiCLI

### 步骤 5：加载 session

```Python
joint_session = load_session_by_id(session_id)
session = joint_session.kimi_cli_session

```

从磁盘扫描 `~/.kimi/` 找到这个 session 的目录，加载 `KimiCLISession` 对象（包含工作目录、session 目录路径等）。

### 步骤 6：读取 MCP 配置

```Python
default_mcp_file = get_global_mcp_config_file()   # ~/.kimi/mcp.json
mcp_configs = [json.loads(raw)]                    # 解析 JSON

```

MCP（Model Context Protocol）是第三方工具扩展机制。如果用户配置了 MCP 工具（比如 GitHub、数据库连接器），这里加载进来。解析失败就跳过，不影响主流程。

### 步骤 7：`KimiCLI.create()` — 核心初始化

这是最重的一步，做了 5 件事：

```Python
# ① 加载配置文件 ~/.kimi/config.toml
config = load_config(config)

# ② 创建 LLM 客户端（连接 kimi/openai/anthropic 等）
llm = create_llm(provider, model, thinking=thinking, ...)

# ③ 创建 Runtime（包含配置、OAuth、文件系统访问等运行时环境）
runtime = await Runtime.create(config, oauth, llm, session, yolo, skills_dir)

# ④ 加载 Agent 规范（YAML 文件：工具列表、系统 prompt 模板等）
agent = await load_agent(agent_file, runtime, mcp_configs=mcp_configs)

# ⑤ 恢复历史对话上下文
context = Context(session.context_file)   # context.jsonl 的路径
await context.restore()                   # 读取历史消息，反序列化到内存

# ⑥ 组装 KimiSoul（AI 主体，驱动 LLM 推理和工具调用的主循环）
soul = KimiSoul(agent, context=context)

```

`**context.restore()**` 是关键：它读取 `~/.kimi/sessions/<uuid>/context.jsonl`，把这个 session 之前所有的对话历史加载回内存，让 LLM 能感知历史对话，实现多轮对话。

---

## 第三阶段：`run_wire_stdio()` — 启动 Wire 服务

```Python
async def run_wire_stdio(self) -> None:
    from kimi_cli.wire.server import WireServer
    async with self._env():
        server = WireServer(self._soul)
        await server.serve()

```

`**WireServer**` 把 `KimiSoul` 包装成一个 JSON-RPC 服务，通过 **stdin/stdout** 通信：

```Python
async def serve(self) -> None:
    self._reader, self._writer = await acp.stdio_streams(...)  # 接管 stdin/stdout
    self._write_task = asyncio.create_task(self._write_loop()) # 输出协程
    read_task = asyncio.create_task(self._read_loop())         # 输入协程
    await asyncio.wait({read_task, stop_task}, ...)

```

两个永久循环：

| 循环 | 方向 | 做什么 |
| --- | --- | --- |
| `_read_loop` | stdin ← 父进程 | 读父进程发来的 JSON-RPC 消息（prompt/cancel/steer） |
| `_write_loop` | stdout → 父进程 | 把 soul 产生的 Wire 事件写到 stdout |

```Python
# _write_loop 核心
msg = await self._write_queue.get()
self._writer.write(msg.model_dump_json().encode("utf-8") + b"\n")
await self._writer.drain()

```

`KimiSoul` 处理过程中产生的所有事件（ThinkPart、TextPart、ToolCallEvent...）都往 `_write_queue` 里放，`_write_loop` 负责把队列里的消息逐条写到 stdout，父进程的 `_read_loop` 读到后广播给 WebSocket。

---

## 用一张图串联父子进程

```Plain
父进程（FastAPI）                          子进程（kimi-code-worker）
─────────────────                         ──────────────────────────
SessionProcess                             WireServer
  │                                           │
  │  stdin.write(JSONRPCPromptMessage)         │
  ├─────────────────────────────────────→  _read_loop()
  │                                           │  解析 prompt
  │                                           │  → KimiSoul.run(user_input)
  │                                           │      │
  │                                           │      ├── 调 LLM → ThinkPart/TextPart
  │                                           │      ├── 执行工具 → ToolCallEvent
  │                                           │      └── 完成 → TurnEnd
  │                                           │  每个事件 → _write_queue.put(event)
  │                                           │
  │  _read_loop()                          _write_loop()
  ├←─────────────────────────────────────  stdout.write(event + "\n")
  │  读到每行 → _broadcast(line)           _writer.drain()
  │  → 所有 WebSocket 收到实时消息

```

**子进程对「我的输入输出是 pipe 还是终端」一无所知**，它只是正常地读 stdin、往 stdout 写，Wire 协议层把这两个流包装成了 JSON-RPC 通信。

---

## 如何调试 worker 子进程

这里有个难点需要先说清楚：**wire worker 是子进程**，PyCharm 的 debug 默认只附加到父进程，子进程里的断点不会触发。有三种方案，按难度排序。

---

## 方案一：直接运行 worker.py（最简单）

不通过 web server，直接把 worker 当独立进程跑，用 PyCharm 断点调试。

### 前提：先有一个 session

```bash
# 启动 kimi web，在浏览器里随便创建一个 session，记下它的 UUID
# 或者查看已有的 session：
cat ~/.kimi/kimi.json
```

### PyCharm 配置

`Run → Edit Configurations → + → Python`

```
Script path:   src/kimi_cli/web/runner/worker.py
Parameters:    1f337ee0-5aad-431d-bce6-ac5ebfab7612   ← 你的 session UUID
Working dir:   /Users/thosor/Desktop/kimi-cli
Python:        .venv/bin/python
```

或者等价地用 Module 方式：

```
Module name:   kimi_cli.web.runner.worker
Parameters:    1f337ee0-5aad-431d-bce6-ac5ebfab7612
```

### 在哪里打断点

```python
# worker.py
async def run_worker(session_id: UUID) -> None:
    joint_session = load_session_by_id(session_id)  # ← 断点1：session 加载
    session = joint_session.kimi_cli_session

    kimi_cli = await KimiCLI.create(session, ...)   # ← 断点2：KimiCLI 初始化

    await kimi_cli.run_wire_stdio()                 # ← 断点3：Wire 服务启动
```

```python
# wire/server.py
async def serve(self) -> None:
    self._reader, self._writer = await acp.stdio_streams(...)  # ← 断点4
    self._write_task = asyncio.create_task(self._write_loop())
    read_task = asyncio.create_task(self._read_loop())         # ← 断点5
```

### 注意

`run_wire_stdio` 启动后会阻塞在 `await asyncio.wait(...)` 等待 stdin 输入。你可以在断点停下来看初始化过程，但要继续就需要往 stdin 发 JSON-RPC 消息——直接跑的话 stdin 是终端，你得手动粘贴 JSON。
