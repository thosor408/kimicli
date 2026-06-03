# `session_stream` 完整详解

这个函数是整个 WebUI 的**核心枢纽**。它是一个 WebSocket 端点，管理前端与 kimi CLI 子进程之间的全双工通信。

```
前端浏览器  ←──WebSocket──→  session_stream  ←──stdin/stdout──→  kimi --wire 子进程

```

---

## 函数签名

```Python
@router.websocket("/{session_id}/stream")
async def session_stream(
    session_id: UUID,
    websocket: WebSocket,
    runner: KimiCLIRunner = Depends(get_runner_ws),
) -> None:

```

- `@router.websocket(...)` — 这不是普通 HTTP 路由，是 WebSocket 路由。路径形如 `ws://localhost:8000/api/sessions/<uuid>/stream`
- `session_id` — FastAPI 自动从 URL path 解析 UUID
- `websocket` — Starlette 的 WebSocket 对象（代表这条连接）
- `runner: KimiCLIRunner = Depends(get_runner_ws)` — **依赖注入**：`get_runner_ws` 从 `websocket.app.state.runner` 取出全局的 runner 对象（管理所有子进程的调度器）

---

## 第一阶段：安全检查（连接升级前）

```Python
    expected_token = getattr(websocket.app.state, "session_token", None)
    enforce_origin = getattr(websocket.app.state, "enforce_origin", False)
    allowed_origins = getattr(websocket.app.state, "allowed_origins", [])
    lan_only = getattr(websocket.app.state, "lan_only", False)

    # LAN-only check
    if lan_only:
        client_ip = websocket.client.host if websocket.client else None
        if client_ip and not is_private_ip(client_ip):
            await websocket.close(code=4403, reason="Access denied: LAN only")
            return

    if enforce_origin:
        origin = websocket.headers.get("origin")
        if origin and not is_origin_allowed(origin, allowed_origins):
            await websocket.close(code=4403, reason="Origin not allowed")
            return

    if expected_token:
        token = websocket.query_params.get("token")
        if not verify_token(token, expected_token):
            await websocket.close(code=4401, reason="Auth required")
            return

```

这三道安全门是在 `websocket.accept()` **之前**执行的。

| 检查 | 触发条件 | 关闭码 |
| --- | --- | --- |
| LAN-only | 客户端 IP 不是私有地址（非局域网） | 4403 |
| Origin 校验 | 请求来源不在白名单 | 4403 |
| Token 认证 | URL query string 中的 token 不匹配 | 4401 |

---

## 第二阶段：接受连接 + 查找 Session

```Python
    await websocket.accept()

    # Check if session exists
    session = await asyncio.to_thread(load_session_by_id, session_id)
    if session is None:
        await websocket.close(code=4004, reason="Session not found")
        return

    # Check if session has history
    session_dir = session.kimi_cli_session.dir
    wire_file = session_dir / "wire.jsonl"
    has_history = await asyncio.to_thread(wire_file.exists)

```

- `await websocket.accept()` — 正式完成 HTTP→WebSocket 升级（101 Switching Protocols），之后才能收发消息
- `await asyncio.to_thread(load_session_by_id, ...)` — 磁盘扫描是**同步 IO 操作**，用 `to_thread` 放到线程池，避免阻塞事件循环
- `session_dir / "wire.jsonl"` — `wire.jsonl` 是历史消息日志。存在 → 此 session 有历史记录，需要回放

---

## 第三阶段：获取/创建 SessionProcess

```Python
    session_process = await runner.get_or_create_session(session_id)
    attached = False

```

`runner.get_or_create_session(session_id)` 从全局 `KimiCLIRunner` 中找到或新建一个 `SessionProcess` 对象。

- `SessionProcess` 是这个 session 对应的子进程管理器（封装了 `asyncio.subprocess`、WebSocket 广播、消息队列等）
- `attached = False` 是一个标志位，记录当前 WebSocket 是否已经注册到 `SessionProcess` 的广播列表

---

## 第四阶段：历史回放

```Python
        if has_history:
            # Attach WebSocket in replay mode before history replay
            await session_process.add_websocket_and_begin_replay(websocket)
            attached = True

            # Replay history
            try:
                await replay_history(websocket, session_dir)
            except Exception as e:
                logger.warning(f"Failed to replay history: {e}")

        # Check if WebSocket is still connected before continuing
        if not await send_history_complete(websocket):
            logger.debug("WebSocket disconnected during history replay")
            return

```

这是最精妙的设计之一，解决了**历史消息与实时消息之间的竞争条件**：

**问题**：回放历史时，子进程可能同时在产生新的实时消息。如果直接回放完再注册 WebSocket，实时消息就会丢失。

**解决方案（两步走）**：

1. **先注册进入 replay 模式**（`add_websocket_and_begin_replay`）：把 WebSocket 加入广播列表，但同时开一个 `_replay_buffers[ws] = []`。此后子进程广播的新消息会被**暂存到这个 buffer**，而不是直接发给前端
2. **回放历史**（`replay_history`）：读取 `wire.jsonl`，逐行发送给前端，前端看到的是完整历史
3. 回放完后调用 `end_replay`（下一步），把 buffer 里积累的实时消息补发出去，无缝衔接

`send_history_complete` 发送一个特殊的「历史回放完成」信号，如果发送失败（WebSocket 已断开），直接 return 退出。

---

## 第五阶段：启动子进程环境

```Python
        try:
            # Ensure work_dir exists
            work_dir = Path(str(session.kimi_cli_session.work_dir))
            await asyncio.to_thread(lambda: work_dir.mkdir(parents=True, exist_ok=True))

            if not attached:
                # No history: attach and start worker
                session_process = await runner.get_or_create_session(session_id)
                await session_process.add_websocket_and_begin_replay(websocket)
                attached = True

            # End replay and start worker
            await session_process.end_replay(websocket)
            await session_process.start()
            await session_process.send_status_snapshot(websocket)
        except Exception as e:
            ...
            error_status = SessionStatus(state="error", ...)
            await websocket.send_text(...)
            return

```

按顺序执行：

| 步骤 | 作用 |
| --- | --- |
| `work_dir.mkdir(...)` | 确保工作目录存在（可能是新 session） |
| `add_websocket_and_begin_replay`（如果尚未 attached） | 无历史的 session 也走同样的 replay 通道，保持逻辑一致 |
| `end_replay(websocket)` | **冲洗 buffer**：把在历史回放期间缓存的实时消息批量发出去，确保不丢消息 |
| `start()` | 启动 `kimi --wire <session_id>` 子进程（如果未启动）；已启动则无操作 |
| `send_status_snapshot(websocket)` | 发送当前状态快照（`idle`/`busy`/`error`）给前端 |

如果任何步骤出错，发送一个 `state="error"` 的状态消息给前端，让前端显示错误而不是永久 loading。

---

## 第六阶段：主循环 — 转发用户消息

```Python
        last_session_id_updated = False

        # Forward incoming messages to the subprocess
        while True:
            try:
                message = await websocket.receive_text()
                # Reject new prompts when session is busy
                if session_process.is_busy:
                    try:
                        in_message = JSONRPCInMessageAdapter.validate_json(message)
                    except ValueError:
                        in_message = None
                    if isinstance(in_message, JSONRPCPromptMessage):
                        await websocket.send_text(JSONRPCErrorResponse(...).model_dump_json())
                        continue

                # Update last_session_id on first successful prompt
                if not last_session_id_updated:
                    ...
                    if isinstance(in_message, JSONRPCPromptMessage):
                        await asyncio.to_thread(_update_last_session_id, session)
                        last_session_id_updated = True

                await session_process.send_message(message)
            except WebSocketDisconnect:
                break
            except Exception as e:
                break

```

这是一个**无限循环**，每次 `await websocket.receive_text()` 都会挂起协程，等待前端发来消息：

- **忙碌拒绝**：如果子进程正在处理上一个 prompt（`is_busy`），新的 `JSONRPCPromptMessage` 会被拒绝，返回 `INVALID_STATE` 错误。非 prompt 消息（如取消、文件消息）则正常转发
- **延迟更新 last_session_id**：只在用户真正发出第一个 prompt 时才更新「最近使用的 session」，避免仅仅打开/查看 session 就改变这个值
- `await session_process.send_message(message)` — 把 JSON-RPC 消息写入子进程的 stdin
- `WebSocketDisconnect` — 前端主动断开，break 退出循环

---

## 第七阶段：清理

```Python
    finally:
        if attached and session_process:
            await session_process.remove_websocket(websocket)

```

`finally` 块无论是正常退出还是异常，都会执行：

- `remove_websocket(websocket)` — 从 `SessionProcess` 的广播列表中移除这个 WebSocket，清理 replay buffer
- **子进程不会被杀掉**，它继续运行，等待下一个 WebSocket 连上来（多标签页场景）

---

## 整体数据流图

```
前端连接 ws://…/stream
        │
        ▼
  ┌─ 安全检查 ──────────────────┐
  │ LAN-only / Origin / Token  │──→ 拒绝（关闭码 44xx）
  └────────────────────────────┘
        │ 通过
        ▼
  websocket.accept()           ← 升级到 WebSocket 协议
        │
        ▼
  load_session_by_id()         ← 磁盘扫描，UUID → JointSession
        │
        ▼
  get_or_create_session()      ← 获取/创建 SessionProcess
        │
        ├── has_history? ──→ add_ws(replay mode)
        │                    │
        │                    ▼
        │               replay_history()     ← 把 wire.jsonl 逐行发给前端
        │                    │
        │               send_history_complete()
        │
        ▼
  end_replay()          ← 冲洗 buffer（补发回放期间的实时消息）
  start()               ← 启动 kimi --wire 子进程
  send_status_snapshot() ← 告知前端当前状态
        │
        ▼
  ┌─ 主循环 ──────────────────────────────┐
  │ while True:                           │
  │   message = await receive_text()      │
  │   if busy and is_prompt: reject       │
  │   if first_prompt: update_last_id     │
  │   send_message(message)  ──→  子进程 stdin
  └───────────────────────────────────────┘
        │ WebSocketDisconnect
        ▼
  finally: remove_websocket()   ← 清理广播注册

```

---

## 核心设计思想总结

| 设计决策 | 原因 |
| --- | --- |
| 安全检查在 `accept()` 前 | 拒绝成本低，不需要建立完整连接 |
| `asyncio.to_thread` 包裹磁盘操作 | 磁盘 IO 是同步阻塞，防止卡住事件循环 |
| replay 模式 + buffer | 解决历史回放与实时消息的竞争，保证消息不丢 |
| `finally` 清理 | 无论异常还是正常断开，都能正确释放资源 |
| 子进程不随连接关闭 | 支持多标签页、断线重连场景 |

---

## `KimiCLIRunner` 是什么？

一句话：**它是所有 session 子进程的总管**，本质是一个 `dict[UUID, SessionProcess]`，负责创建、查找、停止子进程。

```Python
class KimiCLIRunner:
    """Manages multiple session processes."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, SessionProcess] = {}
        self._lock = asyncio.Lock()

    def get_session(self, session_id: UUID) -> SessionProcess | None:
        return self._sessions.get(session_id)

    async def get_or_create_session(self, session_id: UUID) -> SessionProcess:
        async with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionProcess(session_id)
            return self._sessions[session_id]
```

它的核心数据结构就是 `_sessions` 这个字典：key = `session_id`（UUID），value = `SessionProcess`（一个子进程的管理器）。

主要方法：

| 方法 | 作用 |
| --- | --- |
| `get_or_create_session(id)` | 有则返回、无则新建 `SessionProcess`，用锁保证并发安全 |
| `get_session(id)` | 纯查询，不创建 |
| `stop()` | 关闭所有子进程（服务器退出时调用） |
| `restart_running_workers(...)` | 批量重启所有运行中的 worker（配置变更后用） |

---

## 它从哪里来？怎么注入的？

**创建位置**：`src/kimi_cli/web/app.py` 的 `lifespan` 函数

```Python
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        runner = KimiCLIRunner()
        app.state.runner = runner   # ← 挂到全局 app.state 上
        runner.start()

        try:
            yield           # ← FastAPI 应用运行期间一直在这里
        finally:
            await runner.stop()  # ← 应用退出时关闭所有子进程
```

`lifespan` 是 FastAPI 的生命周期钩子：服务启动时执行 `yield` 前的代码，创建 runner 并挂到 `app.state.runner`；服务关闭时执行 `yield` 后的代码，调用 `runner.stop()` 优雅关闭。

所以整个应用运行期间，**只有一个 **`**KimiCLIRunner**`** 实例**，它是全局单例，存活在 `app.state.runner` 上。

---

## 依赖注入的完整链路

FastAPI 的 `Depends()` 是一个**依赖注入框架**，每次请求来时自动调用 `Depends(xxx)` 里的函数来生成参数值。

```Python
# sessions.py 里的注入函数
def get_runner_ws(ws: WebSocket) -> KimiCLIRunner:
    return ws.app.state.runner   # ← 从 app.state 取出全局单例

# 路由函数签名
async def session_stream(
    session_id: UUID,
    websocket: WebSocket,
    runner: KimiCLIRunner = Depends(get_runner_ws),  # ← FastAPI 自动调用 get_runner_ws(ws)
) -> None:
```

整个流程：

```
FastAPI 启动 → lifespan() 执行
    ├── runner = KimiCLIRunner()
    └── app.state.runner = runner     ← 挂载到全局 state

前端 WebSocket 连接 /api/sessions/<id>/stream
    └── FastAPI 路由匹配到 session_stream
            └── 调用 get_runner_ws(websocket)
                    └── return websocket.app.state.runner  ← 取出全局单例
                                └── runner 参数注入完成，session_stream 被调用
```

---

## 为什么需要全局单例？

因为多个 WebSocket 连接可能要访问**同一个 session**（比如你同时开了两个标签页）：

```
标签页 A ──→ session_stream(session_id="abc")
标签页 B ──→ session_stream(session_id="abc")

两个请求都调用 runner.get_or_create_session("abc")

runner._sessions["abc"] 是同一个 SessionProcess 对象
        ├── _websockets = {ws_A, ws_B}    ← 两个 WebSocket 都注册了
        └── 子进程只有一个，广播给所有连接的前端
```

如果 `KimiCLIRunner` 不是全局单例，每次请求都创建一个新的，就无法共享同一个子进程，两个标签页会各自启动一个子进程，造成冲突。

---

## KimiCLIRunner 总结

```
app.state.runner（全局唯一 KimiCLIRunner）
        ├── _sessions["uuid-1"] → SessionProcess（管理 session 1 的子进程）
        ├── _sessions["uuid-2"] → SessionProcess（管理 session 2 的子进程）
        └── _sessions["uuid-3"] → SessionProcess（管理 session 3 的子进程）

每个 SessionProcess 内部：
        ├── _process（asyncio 子进程，运行 kimi --wire <session_id>）
        ├── _websockets（连接此 session 的所有 WebSocket，可能多个）
        └── _status（当前状态 idle/busy/error，广播给所有 ws）
```

`get_runner_ws` 就是 FastAPI 依赖注入的"取货函数"，它从 `app.state` 这个全局货架上把 runner 取下来交给路由函数用。

---

# `KimiCLIRunner` 详解

## 定位：它是"进程池的管理员"

整个 Web 服务中，可能同时有多个 session（每个对话窗口是一个 session）。每个 session 背后跑着一个 `kimi --wire` 子进程。`KimiCLIRunner` 就是**统一管理这些子进程的调度中心**。

```
KimiCLIRunner
    │
    ├── _sessions["uuid-1"]  →  SessionProcess  →  kimi --wire <uuid-1> 子进程
    ├── _sessions["uuid-2"]  →  SessionProcess  →  kimi --wire <uuid-2> 子进程
    └── _sessions["uuid-3"]  →  SessionProcess  →  kimi --wire <uuid-3> 子进程
```

`KimiCLIRunner` 只管理 `SessionProcess` 对象（进程的抽象包装），**不直接操作子进程**。

---

## 数据结构

```Python
    def __init__(self) -> None:
        self._sessions: dict[UUID, SessionProcess] = {}
        self._lock = asyncio.Lock()
```

只有两个字段：`_sessions` 是 UUID → SessionProcess 的字典，是整个 runner 的核心存储；`_lock` 是 asyncio 锁，保护 `_sessions` 字典的并发写入安全。

---

## 方法逐一详解

### `start()` — 启动 runner

```Python
    def start(self) -> None:
        """Start the runner (no-op, sessions started on demand)."""
        pass
```

**什么都不做**。这是一个占位方法，保留给未来扩展（比如预热、注册后台任务等）。所有 session 子进程都是**按需懒启动**的，不是提前准备好的。

---

### `stop()` — 关闭所有子进程

```Python
    async def stop(self) -> None:
        tasks: list[asyncio.Task[None]] = []
        for session in self._sessions.values():
            if session.is_running:
                tasks.append(asyncio.create_task(session.stop()))
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=5.0)
            for t in pending:
                t.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await t
```

在服务关闭时（`lifespan` 的 `finally` 块）调用。关键设计是**并发关闭 + 超时强杀**：遍历所有运行中的 session，为每一个创建一个 `asyncio.Task` 并发执行；`asyncio.wait(tasks, timeout=5.0)` 等待所有任务完成，但最多等 5 秒；5 秒内没完成的（`pending`），直接 `cancel()` 强制取消。这样即使某个子进程挂死，也不会让服务器永远卡在关闭阶段。

---

### `get_or_create_session()` — 获取或创建 SessionProcess

```Python
    async def get_or_create_session(self, session_id: UUID) -> SessionProcess:
        async with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionProcess(session_id)
            return self._sessions[session_id]
```

这是**最核心的方法**，每次 WebSocket 连接建立时都会调用它。注意这里创建的 `SessionProcess(session_id)` **只是一个管理对象，不会立刻启动子进程**，子进程在后续 `session_process.start()` 时才真正创建。`async with self._lock` 防止两个 WebSocket 同时连接同一个 session 时，创建出两个 `SessionProcess` 对象（竞态条件）。

---

### `get_session()` — 纯查询

```Python
    def get_session(self, session_id: UUID) -> SessionProcess | None:
        return self._sessions.get(session_id)
```

只读查询，**不加锁、不创建**。用于检查 session 状态（如列表 API 需要判断 `is_running`）。

---

### `detach_websocket()` — 解除 WebSocket 绑定

```Python
    async def detach_websocket(self, ws: WebSocket, session_id: UUID) -> None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                await session.remove_websocket(ws)
```

从外部（比如强制踢下线）解除某个 WebSocket 与 session 的绑定。

---

### `restart_running_workers()` — 批量重启子进程

```Python
    async def restart_running_workers(self, *, reason: str, force: bool) -> RestartWorkersSummary:
        async with self._lock:
            running = [(sid, proc) for sid, proc in self._sessions.items() if proc.is_running]

        restarted: list[UUID] = []
        skipped_busy: list[UUID] = []
        tasks: list[asyncio.Task[None]] = []

        for session_id, proc in running:
            if proc.is_busy and not force:
                skipped_busy.append(session_id)
                continue
            restarted.append(session_id)
            tasks.append(asyncio.create_task(proc.restart_worker(reason=reason)))

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        return RestartWorkersSummary(
            restarted_session_ids=restarted,
            skipped_busy_session_ids=skipped_busy,
        )
```

用于**配置变更后重启所有 worker** 的场景（比如用户修改了 `~/.kimi/config.toml`）。两个参数控制行为：`reason` 记录重启原因，广播给前端（前端会显示"Session restarted due to config update"）；`force` 控制是否强制重启正在忙碌的 session，`force=False` 时跳过正在处理 prompt 的 session，`force=True` 时无论是否在忙全部重启（可能中断正在进行的对话）。

重启过程（`restart_worker`）是**不断开 WebSocket 的热重启**：先停子进程，再重新 `start()`，WebSocket 连接保持不变，前端会收到"Session restarted"通知。返回 `RestartWorkersSummary` 告诉调用方哪些重启了、哪些因为忙而跳过了。

---

## 整体层次关系

```
KimiCLIRunner（全局单例，挂在 app.state.runner）
│   职责：管理 session 的 SessionProcess 集合
│
└── SessionProcess（每个 session 一个，长期存活）
    │   职责：管理单个 session 的子进程 + WebSocket 广播
    │
    ├── _process（asyncio 子进程：kimi --wire <session_id>）
    ├── _websockets（连接此 session 的所有前端 WebSocket）
    ├── _replay_buffers（历史回放期间缓存的实时消息）
    ├── _status（当前状态：stopped/idle/busy/restarting/error）
    └── _in_flight_prompt_ids（正在处理的 prompt ID 集合）
```

---

## `KimiCLIRunner` vs `SessionProcess` 职责对比

| 维度 | KimiCLIRunner | SessionProcess |
| --- | --- | --- |
| 管理粒度 | 所有 session | 单个 session |
| 核心数据 | `dict[UUID, SessionProcess]` | 一个 `asyncio.Process` + WebSocket 集合 |
| 锁的用途 | 保护字典的并发写入 | 保护子进程生命周期 + WebSocket 注册 |
| 生命周期 | 与 FastAPI app 同生同死 | 随 session 连接创建，服务关闭时销毁 |
| 类比 | 线程池 / 进程池 | 单个 Worker 线程 |

---

# `SessionProcess` 完整详解

## 它是什么？

`SessionProcess` 是**单个 session 的全部运行时状态的容器**。它封装了：一个 `kimi --wire` 子进程、连接到这个 session 的所有 WebSocket、历史回放缓冲区、当前状态机（stopped/idle/busy/restarting/error）。

---

## 成员变量 — 初始化时的数据结构

```Python
    def __init__(self, session_id: UUID) -> None:
        self.session_id = session_id
        self._in_flight_prompt_ids: set[str] = set()
        self._status_seq = 0
        self._worker_id: str | None = None
        self._status = SessionStatus(...)   # 初始 state="stopped"
        self._process: asyncio.subprocess.Process | None = None
        self._websockets: set[WebSocket] = set()
        self._websocket_count = 0
        self._replay_buffers: dict[WebSocket, list[str]] = {}
        self._read_task: asyncio.Task[None] | None = None
        self._expecting_exit = False
        self._lock = asyncio.Lock()
        self._ws_lock = asyncio.Lock()
        self._sent_files: set[str] = set()
```

| 字段 | 类型 | 作用 |  |
| --- | --- | --- | --- |
| `session_id` | UUID | 标识符 |  |
| `_process` | `asyncio.subprocess.Process \ | None` | 子进程对象，None 表示未启动 |
| `_in_flight_prompt_ids` | `set[str]` | 正在处理的 prompt 的 id 集合，非空则 `is_busy=True` |  |
| `_worker_id` | `str \ | None` | 每次启动子进程都生成一个新 UUID，用于区分重启前后 |
| `_status` | `SessionStatus` | 当前状态快照，广播给前端 |  |
| `_status_seq` | int | 状态序列号，每次变化自增，用于前端判断消息顺序 |  |
| `_websockets` | `set[WebSocket]` | 所有连接此 session 的 WebSocket |  |
| `_replay_buffers` | `dict[WebSocket, list[str]]` | 历史回放期间的实时消息缓冲区，key 是正在回放的 WebSocket |  |
| `_read_task` | `asyncio.Task \ | None` | 读取子进程 stdout 的后台任务 |
| `_expecting_exit` | bool | 是否主动停止（用于区分意外崩溃 vs 正常退出） |  |
| `_lock` | `asyncio.Lock` | 保护子进程生命周期操作 |  |
| `_ws_lock` | `asyncio.Lock` | 保护 WebSocket 集合操作 |  |
| `_sent_files` | `set[str]` | 已发送给子进程的文件名，避免重复发送 |  |

**为什么有两把锁？** 子进程生命周期（`_lock`）和 WebSocket 集合（`_ws_lock`）是完全独立的两套状态，分开加锁可以提高并发度，避免不必要的等待。

---

## 状态机

```
          ┌─────────┐
          │ stopped │  ← 初始状态，_process = None
          └────┬────┘
               │ start()
               ▼
          ┌─────────┐
          │  idle   │  ← 子进程运行中，等待 prompt
          └────┬────┘
               │ send_message(PromptMessage)
               ▼
          ┌─────────┐
          │  busy   │  ← 正在处理 prompt，_in_flight_prompt_ids 非空
          └────┬────┘
               │ 收到 SuccessResponse / ErrorResponse
               ▼
          ┌─────────┐
          │  idle   │  ← 回到空闲
          └─────────┘

  restart_worker() 过程：
  idle/busy → restarting → stopped → idle

  意外崩溃（stdout EOF 且 _expecting_exit=False）：
  idle/busy → error
```

---

## 第一部分：属性

### `is_alive` / `is_running`

```Python
    @property
    def is_alive(self) -> bool:
        process = self._process
        return process is not None and process.returncode is None

    @property
    def is_running(self) -> bool:
        return self.is_alive
```

`returncode is None` 是 asyncio 子进程的惯用法：进程仍在运行时 `returncode` 是 `None`，退出后才有值（0 成功，非 0 出错）。

### `is_busy`

```Python
    @property
    def is_busy(self) -> bool:
        return len(self._in_flight_prompt_ids) > 0
```

用 set 大小判断而不是 bool 标志，原因是理论上可能有多个 prompt 同时 in-flight（虽然 `session_stream` 层面已经做了拒绝，但这里更健壮）。

---

## 第二部分：状态广播

### `_build_status` + `_emit_status`

```Python
    def _build_status(self, state, reason, detail) -> SessionStatus | None:
        current = self._status
        if (current.state == state and current.reason == reason
                and current.detail == detail and current.worker_id == self._worker_id):
            return None   # 没变化，不广播
        self._status_seq += 1
        status = SessionStatus(session_id=..., state=state, seq=self._status_seq, ...)
        self._status = status
        return status

    async def _emit_status(self, state, *, reason=None, detail=None) -> None:
        status = self._build_status(state, reason, detail)
        if status is None:
            return
        await self._broadcast(new_session_status_message(status).model_dump_json())
```

**去重优化**：只有状态真的发生变化时才广播，避免重复发送相同状态导致前端闪烁。`seq` 自增保证前端可以丢弃乱序到达的旧消息。

---

## 第三部分：子进程生命周期

### `start()` — 启动子进程

```Python
    async def start(self, ...) -> None:
        async with self._lock:
            if self.is_alive:
                if self._read_task is None or self._read_task.done():
                    self._read_task = asyncio.create_task(self._read_loop())
                return

            self._worker_id = str(uuid4())

            worker_cmd = [sys.executable, "-m", "kimi_cli.web.runner.worker", str(self.session_id)]

            self._process = await asyncio.create_subprocess_exec(
                *worker_cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=16 * 1024 * 1024,   # 16MB 缓冲区（处理 base64 图片）
                env=get_clean_env(),
            )

            self._read_task = asyncio.create_task(self._read_loop())
            await self._emit_status("idle", reason="start")
```

核心是 `asyncio.create_subprocess_exec`：`stdin=PIPE` 让父进程可以写消息进去（用户 prompt）；`stdout=PIPE` 让父进程可以读子进程的输出（Wire 消息）；`stderr=PIPE` 捕获错误输出；`limit=16MB` 是 asyncio StreamReader 的内部缓冲区上限，避免大图片截断。子进程启动后立刻创建 `_read_task`，在后台持续读 stdout。

### `stop()` vs `stop_worker()`

| 方法 | 停子进程 | 关 WebSocket |
| --- | --- | --- |
| `stop_worker()` | ✅ | ❌ 保持连接 |
| `stop()` | ✅（调用 stop_worker） | ✅ 也关掉 |

```Python
    async def stop_worker(self, *, reason=None, emit_status=True) -> None:
        async with self._lock:
            self._expecting_exit = True        # 告诉 _read_loop 这是主动退出
            if self._process is not None:
                if self._process.returncode is None:
                    self._process.terminate()  # 先发 SIGTERM
                try:
                    await asyncio.wait_for(self._process.wait(), timeout=10.0)
                except TimeoutError:
                    self._process.kill()       # 10 秒没死，SIGKILL
                    await self._process.wait()
                self._process = None

            if self._read_task is not None:
                self._read_task.cancel()
                self._read_task = None
```

`_expecting_exit = True` 是关键：`_read_loop` 里检测到 stdout EOF 时，如果这个标志是 `True`，就知道是正常关闭，不会上报 `error` 状态。

### `restart_worker()` — 热重启

```Python
    async def restart_worker(self, *, reason=None) -> None:
        started_at = time.perf_counter()
        await self._emit_status("restarting", reason=reason or "restart")
        await self.stop_worker(reason="restart", emit_status=False)
        await self.start(reason=reason or "restart", restart_started_at=started_at)
```

三步走，**WebSocket 全程保持连接**：广播 `restarting` 状态给前端 → 停子进程（不关 WebSocket）→ 重新启动（广播 `idle`，同时发 "Session restarted · Xms" 通知）。

---

## 第四部分：读取子进程输出 — `_read_loop`

```Python
    async def _read_loop(self) -> None:
        while True:
            line = await self._process.stdout.readline()
            if not line:
                if self._process.stdout.at_eof():
                    if self._expecting_exit:
                        break           # 正常关闭，退出
                    # 意外崩溃：读 stderr 上报 error
                    stderr = await self._process.stderr.read()
                    await self._broadcast(JSONRPCErrorResponse(...))
                    await self._emit_status("error", reason="process_exit", detail=...)
                    break
                else:
                    continue

            await self._broadcast(line.decode("utf-8").rstrip("\n"))

            msg = json.loads(line)
            match msg.get("method"):
                case "event":   # → _handle_out_message(JSONRPCEventMessage)
                case "request": # → _handle_out_message(JSONRPCRequestMessage)
                case _:         # → _handle_out_message(SuccessResponse / ErrorResponse)
```

这是一个**无限循环的后台协程**，始终监听子进程的 stdout：每读到一行就立刻 `_broadcast` 给所有 WebSocket（转发速度极快，不做额外处理），同时解析消息类型，维护 `_in_flight_prompt_ids`。

### `_handle_out_message` — 维护 busy 状态

```Python
    async def _handle_out_message(self, message) -> None:
        match message:
            case JSONRPCSuccessResponse():
                was_busy = self.is_busy
                if message.id in self._in_flight_prompt_ids:
                    self._in_flight_prompt_ids.remove(message.id)
                if was_busy and not self.is_busy:
                    await self._emit_status("idle", reason="prompt_complete")
            case JSONRPCErrorResponse():
                # 同上，但 reason="prompt_error"
```

子进程完成一个 prompt 时，会回复一个 `JSONRPCSuccessResponse`，其 `id` 与发出的 prompt 匹配。收到后从 `_in_flight_prompt_ids` 中移除，如果 set 变空了（`was_busy and not is_busy`），说明所有 prompt 都处理完了，切换为 `idle`。

---

## 第五部分：WebSocket 广播系统

### `_broadcast` — 核心广播逻辑

```Python
    async def _broadcast(self, message: str) -> None:
        async with self._ws_lock:
            websockets = list(self._websockets)
            to_send: list[WebSocket] = []
            for ws in websockets:
                buffer = self._replay_buffers.get(ws)
                if buffer is not None:
                    buffer.append(message)   # ← 正在回放历史的 ws，先存 buffer
                else:
                    to_send.append(ws)       # ← 正常的 ws，直接发

        for ws in to_send:
            try:
                if ws.client_state == WebSocketState.CONNECTED:
                    await ws.send_text(message)
                else:
                    disconnected.add(ws)
            except Exception:
                disconnected.add(ws)

        # 清理断开的 ws
        if disconnected:
            async with self._ws_lock:
                self._websockets -= disconnected
```

广播时区分两种 WebSocket：`_replay_buffers` 里存在的处于**回放模式**，消息暂存到 buffer，等回放结束再补发；不在 buffer 里的处于**正常模式**，直接发送。

### `add_websocket_and_begin_replay` + `end_replay`

```Python
    async def add_websocket_and_begin_replay(self, ws) -> None:
        async with self._ws_lock:
            self._websockets.add(ws)
            self._replay_buffers.setdefault(ws, [])  # ← 在 buffer map 里占一个位置

    async def end_replay(self, ws) -> None:
        while True:
            async with self._ws_lock:
                buffer = self._replay_buffers.get(ws)
                if not buffer:
                    self._replay_buffers.pop(ws, None)  # ← 删除 buffer，ws 切换为正常模式
                    return
                chunk = buffer.copy()
                buffer.clear()

            for message in chunk:
                await ws.send_text(message)   # ← 补发积累的实时消息
```

`end_replay` 用 `while True` 循环是因为：发送 buffer 的过程本身会 `await`，此时子进程可能又产生了新消息追加到 buffer，所以要反复冲洗直到 buffer 彻底为空，然后再删除 buffer 条目（切换为实时模式）。

---

## 第六部分：发送消息给子进程

### `send_message` — 写 stdin

```Python
    async def send_message(self, message: str) -> None:
        await self.start()   # ← 如果子进程没启动，自动启动
        in_message = JSONRPCInMessageAdapter.validate_json(message)
        if isinstance(in_message, JSONRPCPromptMessage):
            self._in_flight_prompt_ids.add(in_message.id)   # ← 记录 in-flight
            if not was_busy:
                await self._emit_status("busy", reason="prompt")  # ← 切换 busy

        new_message = await self._handle_in_message(in_message)  # ← 注入上传文件
        if new_message is not None:
            message = new_message

        process.stdin.write((message + "\n").encode("utf-8"))
        await process.stdin.drain()
```

### `_handle_in_message` — 注入上传文件

```Python
    async def _handle_in_message(self, message) -> str | None:
        match message:
            case JSONRPCPromptMessage():
                user_input = []
                async for part in self._encode_uploaded_files():
                    user_input.append(part)          # ← 把上传文件编码后插入
                user_input.append(TextPart(text=message.params.user_input))
                return json.dumps({..., "params": {"user_input": [...]}})
```

当用户发送 prompt 时，如果有未发送的上传文件（图片/文本/视频），会在这里透明地插入到 `user_input` 里。`_sent_files` 记录哪些文件已经发送过，避免重复。

---

## 整体数据流图

```
前端 WebSocket
    │
    │  send_text(JSONRPCPromptMessage)
    ▼
session_stream
    │
    │  session_process.send_message(msg)
    ▼
SessionProcess.send_message()
    ├── _handle_in_message(): 注入上传文件
    ├── _in_flight_prompt_ids.add(id)
    ├── _emit_status("busy")  ──→  _broadcast()  ──→  所有 WebSocket
    └── process.stdin.write(msg)  ──→  子进程 kimi --wire
                                            │
                                            │  处理 prompt，产生 Wire 消息
                                            ▼
SessionProcess._read_loop()          子进程 stdout.readline()
    │
    ├── _broadcast(line)  ──→  所有 WebSocket（实时推送）
    └── _handle_out_message()
            ├── SuccessResponse: _in_flight.remove(id)
            └── 如果 in_flight 变空: _emit_status("idle")  ──→  _broadcast()
```

---

## 一句话总结各方法

| 方法 | 一句话 |
| --- | --- |
| `start()` | 启动子进程，创建 `_read_loop` 后台读取任务 |
| `stop()` | 杀子进程 + 关所有 WebSocket |
| `stop_worker()` | 只杀子进程，WebSocket 保留 |
| `restart_worker()` | 热重启：stop_worker → start，前端无感知 |
| `send_message()` | 把消息写进子进程 stdin，同时维护 busy 状态 |
| `_read_loop()` | 后台永久循环读 stdout，广播给所有 WebSocket |
| `_handle_out_message()` | 从子进程回复中感知 prompt 完成，切换 idle |
| `_handle_in_message()` | 发送前注入上传文件内容 |
| `_broadcast()` | 广播消息，区分回放模式/实时模式 |
| `add_websocket_and_begin_replay()` | 注册 WebSocket，进入缓冲模式 |
| `end_replay()` | 冲洗缓冲区，切换为实时模式 |
| `remove_websocket()` | 下线一个 WebSocket |
| `_close_all_websockets()` | 关闭所有 WebSocket |

---

## `_build_status` + `_emit_status` 详解

这两个方法是一对"搭档"，共同完成**状态变更通知**的职责。

---

### 先理解数据结构

`SessionStatus` 是发给前端的状态快照，每次状态变化都会广播一条：

```Python
class SessionStatus(BaseModel):
    session_id: UUID      # 哪个 session
    state: SessionState   # 当前状态："stopped"|"idle"|"busy"|"restarting"|"error"
    seq: int              # 单调递增序列号
    worker_id: str | None # 当前 worker 实例 ID
    reason: str | None    # 状态变化的原因（如 "prompt", "prompt_complete"）
    detail: str | None    # 调试用的附加信息
    updated_at: datetime  # 时间戳
```

最终发给前端的 JSON 长这样：

```JSON
{
  "jsonrpc": "2.0",
  "method": "session_status",
  "params": {
    "session_id": "uuid-xxx",
    "state": "busy",
    "seq": 5,
    "worker_id": "uuid-yyy",
    "reason": "prompt",
    "detail": null,
    "updated_at": "2026-04-13T10:00:00Z"
  }
}
```

---

### `_build_status` — 构造状态对象（带去重）

```Python
def _build_status(self, state, reason, detail) -> SessionStatus | None:
    current = self._status
    if (
        current.state == state
        and current.reason == reason
        and current.detail == detail
        and current.worker_id == self._worker_id
    ):
        return None   # ← 没有变化，返回 None
    self._status_seq += 1
    status = SessionStatus(
        session_id=self.session_id,
        state=state,
        seq=self._status_seq,
        worker_id=self._worker_id,
        reason=reason,
        detail=detail,
        updated_at=datetime.now(UTC),
    )
    self._status = status   # ← 更新内部快照
    return status
```

**核心逻辑：幂等去重**。比较 4 个字段：`state`、`reason`、`detail`、`worker_id`，如果全部相同，说明状态没有实质变化，直接返回 `None`，不产生新对象。

为什么要这 4 个字段？来看几个场景：

| 场景 | state | reason | worker_id | 结论 |
| --- | --- | --- | --- | --- |
| 连续两次 `idle` 但 reason 相同 | idle | start | uuid-A | 去重，只发一次 |
| 重启后 `idle`，reason 变了 | idle | restart | uuid-B | **不去重**，worker_id 变了，说明是新实例 |
| 同一个 worker 两次 `idle`，reason 一样 | idle | prompt_complete | uuid-A | 去重，只发一次 |
| 崩溃后重启，state 相同但 reason 不同 | idle | restart | uuid-B | **不去重**，需要通知前端 |

`worker_id` 每次 `start()` 都会重新生成一个 UUID。这意味着即使 `state`/`reason`/`detail` 都一样，只要是重启后的新进程，`worker_id` 不同，就会发出新的状态通知，前端能感知到「重启」事件。

`**seq**`** 的作用**：每次真正产生新状态时 `_status_seq += 1`，再赋值给 `seq`。前端收到多条状态消息时，可以根据 `seq` 判断顺序，丢弃比当前已处理 `seq` 更小的消息（处理网络乱序）。

---

### `_emit_status` — 发出状态变更通知

```Python
async def _emit_status(self, state, *, reason=None, detail=None) -> None:
    status = self._build_status(state, reason, detail)
    if status is None:
        return   # ← 没变化，什么都不做
    await self._broadcast(new_session_status_message(status).model_dump_json())
```

三步：调用 `_build_status` 尝试构造新状态（带去重）；如果返回 `None`，直接 return（没有变化，不需要广播）；否则，包装成 JSON-RPC 消息广播给所有连接的 WebSocket。

`new_session_status_message(status)` 把 `SessionStatus` 套上 JSON-RPC 外壳，`.model_dump_json()` 是 Pydantic 的序列化方法，直接输出 JSON 字符串。

---

### 两个方法的分工

| 方法 | 职责 | 是否 async |
| --- | --- | --- |
| `_build_status` | **纯计算**：判断是否变化、构造新对象、更新内部字段 | ❌ 同步 |
| `_emit_status` | **副作用**：调用 _build_status + 广播给 WebSocket | ✅ 异步 |

拆成两个方法的好处：`_build_status` 可以在不广播的场景单独使用（比如 `send_status_snapshot` 直接读 `self._status` 给单个新连接发快照，不需要再构造）。

---

### 实际调用链示意

以用户发送一条 prompt 为例：

```
用户发 prompt
    │
    ▼
send_message()
    ├── _in_flight_prompt_ids.add("id-1")
    └── _emit_status("busy", reason="prompt")
            │
            ├── _build_status("busy", "prompt", None)
            │       ├── 当前是 idle，state 不同 → 不去重
            │       ├── _status_seq = 4 → 5
            │       └── 返回 SessionStatus(state="busy", seq=5, ...)
            │
            └── _broadcast({"method":"session_status","params":{state:"busy",seq:5,...}})
                    └── 发给所有 WebSocket → 前端 loading 转圈

子进程处理完成，回复 SuccessResponse(id="id-1")
    │
    ▼
_handle_out_message()
    ├── _in_flight_prompt_ids.remove("id-1")  → set 变空了
    └── _emit_status("idle", reason="prompt_complete")
            │
            ├── _build_status("idle", "prompt_complete", None)
            │       ├── 当前是 busy，state 不同 → 不去重
            │       ├── _status_seq = 5 → 6
            │       └── 返回 SessionStatus(state="idle", seq=6, ...)
            │
            └── _broadcast({"method":"session_status","params":{state:"idle",seq:6,...}})
                    └── 发给所有 WebSocket → 前端停止转圈
```

---

## `_broadcast` 逐行拆解

`_broadcast` 是整个 `SessionProcess` 里最核心的"消息分发引擎"，所有要推送给前端的消息都经过它。

### 整体目标

把一条消息推送给所有连接到这个 session 的 WebSocket，同时处理两种特殊情况：有些 WebSocket 正在**历史回放**，消息不能直接发，要先缓存；有些 WebSocket 已经**断开**，要从集合中清理掉。

---

### 第一阶段：加锁，分拣「回放模式」和「实时模式」

```Python
async with self._ws_lock:
    websockets = list(self._websockets)   # ← 先做快照
    to_send: list[WebSocket] = []
    for ws in websockets:
        buffer = self._replay_buffers.get(ws)
        if buffer is not None:
            buffer.append(message)   # ← 回放模式：存 buffer
        else:
            to_send.append(ws)       # ← 实时模式：待发送列表
```

**为什么要先复制 **`**list(self._websockets)**`** 快照？** `_ws_lock` 只在 `async with` 块内持有。后面发送消息时会 `await`，锁早就释放了，如果直接遍历 `self._websockets`，别的协程可能在遍历中途增删元素，导致"在遍历时修改集合"的错误。先快照就解决了这个问题。

分拣逻辑：`_replay_buffers` 是一个 `dict[WebSocket, list[str]]`，key 存在说明这个 WebSocket 正处于历史回放阶段（调用过 `add_websocket_and_begin_replay` 之后、`end_replay` 之前）。

| WebSocket 状态 | `_replay_buffers.get(ws)` | 处理方式 |
| --- | --- | --- |
| 正在历史回放 | 返回一个 list | `buffer.append(message)`，暂存 |
| 正常实时模式 | 返回 None | 加入 `to_send`，即将直接发送 |

**为什么回放时不能直接发？** 回放阶段，前端正在接收 `wire.jsonl` 里的历史消息（按顺序重放过去的对话）。如果此时子进程产生了新的实时消息混入，前端收到的消息顺序就乱了。暂存 buffer，等历史回放完（`end_replay`）再按顺序补发，保证前端看到的消息是连续有序的。

---

### 第二阶段：锁外，实际发送

```Python
for ws in to_send:
    try:
        if ws.client_state == WebSocketState.CONNECTED:
            await ws.send_text(message)
        else:
            disconnected.add(ws)
    except Exception as e:
        logger.warning(f"websocket failed: ...")
        disconnected.add(ws)
```

**为什么这段代码在锁外？** 因为 `await ws.send_text(message)` 是真正的 IO 操作，可能耗时，还可能需要 `await` 挂起。如果在锁内执行，整个 `_ws_lock` 就会被长时间持有，其他协程（比如新 WebSocket 连接进来调用 `add_websocket_and_begin_replay`）都会被阻塞。锁内只做**快速的内存操作**（读字典、拷贝集合），锁外做真正的 IO。这是 asyncio 里的标准锁使用模式。

两层断开检测：`ws.client_state != CONNECTED` 是主动检查，发送前就知道已断开，避免一次无意义的 IO；`except Exception` 是兜底，发送过程中出错（比如连接被强制关闭），也标记为断开。两种情况都加入 `disconnected` set，统一在下一步处理。

---

### 第三阶段：再次加锁，清理断开连接

```Python
if disconnected:
    async with self._ws_lock:
        self._websockets -= disconnected          # ← 从集合中移除
        self._websocket_count = len(self._websockets)
        for ws in disconnected:
            self._replay_buffers.pop(ws, None)   # ← 清理 buffer（如果有）
```

**为什么是第二次加锁，而不是一直持着第一次的锁？** 因为第二阶段的发送是在锁外做的。在发送过程中，其他协程可能已经修改了 `self._websockets`（比如新加了一个 WebSocket，或者断开了另一个）。所以清理前必须重新加锁，确保对集合的修改是原子的。

`self._websockets -= disconnected` 是 Python set 的差集操作，一次性移除所有断开的 WebSocket。`_replay_buffers.pop(ws, None)` 用 `None` 作为默认值，即使 ws 不在 buffer 字典里也不会报错。

---

### 整体流程图

```
_broadcast(message) 被调用
        │
        ▼
  加 _ws_lock
        ├── 复制 _websockets 快照
        └── 遍历每个 ws：
              ├── ws 在 _replay_buffers？
              │       ├── 是 → buffer.append(message)（暂存）
              │       └── 否 → to_send.append(ws)
  释放 _ws_lock
        │
        ▼
  遍历 to_send（锁外 IO）：
        ├── ws 已连接 → await send_text(message) ✅
        └── ws 断开或异常 → disconnected.add(ws)
        │
        ▼
  disconnected 非空？
        │
  加 _ws_lock
        ├── self._websockets -= disconnected
        ├── _websocket_count 更新
        └── _replay_buffers 清理
  释放 _ws_lock
```

---

### 一个完整的场景举例

假设当前有 3 个 WebSocket：

| ws | 状态 |
| --- | --- |
| ws_A | 正常实时模式 |
| ws_B | 历史回放模式（刚连上，正在接收 wire.jsonl） |
| ws_C | 已断开（但还没被清理） |

此时子进程产生一条消息，调用 `_broadcast("hello")`：

**第一步，加锁分拣**：ws_A 不在 buffer，加入 `to_send`；ws_B 在 buffer，`buffer.append("hello")`；ws_C 不在 buffer，加入 `to_send`。

**第二步，锁外发送**：ws_A 的 `client_state == CONNECTED`，`await send_text("hello")` 成功；ws_C 的 `client_state != CONNECTED`，`disconnected.add(ws_C)`。

**第三步，加锁清理**：`self._websockets -= {ws_C}`，`_websocket_count = 1`（只剩 ws_A）。

ws_B 的 `"hello"` 留在 buffer 里，等 `end_replay(ws_B)` 调用时再补发，保证消息顺序。

---

## `start()` 完整详解

这个方法的职责是：**启动 **`**kimi --wire**`** 子进程，并把读取子进程 stdout 的后台任务跑起来**。

---

### 函数签名

```Python
async def start(
    self,
    *,
    reason: str | None = None,
    detail: str | None = None,
    restart_started_at: float | None = None,
) -> None:
```

三个参数都是可选的，`*` 强制调用方必须使用关键字参数。`reason` 记录本次启动原因（如 `"start"`、`"restart"`），广播到前端；`detail` 是额外调试信息；`restart_started_at` 如果是重启场景，传入重启开始的时间戳（`time.perf_counter()`），用于计算重启耗时。

---

### 第一步：加锁 + 幂等检查

```Python
async with self._lock:
    if self.is_alive:
        if self._read_task is None or self._read_task.done():
            self._read_task = asyncio.create_task(self._read_loop())
        return
```

整个 `start()` 都在 `_lock` 内执行，原因是多个 WebSocket 可能同时触发 `start()`（比如两个标签页同时打开同一个 session），锁保证只有一个协程真正执行启动逻辑。

`is_alive` 为 True 时也不是直接 return，而是**修复孤儿 task**：`_read_task is None` 说明 `_read_loop` 从未创建；`_read_task.done()` 说明 task 已完成或被取消（可能因为意外异常退出了）。这两种情况下重新创建 task，确保子进程 stdout 一直有协程在读。

---

### 第二步：清理旧状态

| 操作 | 原因 |
| --- | --- |
| `_in_flight_prompt_ids.clear()` | 旧的 prompt id 对新进程没有意义，清空避免误判 `is_busy` |
| `_expecting_exit = False` | 重置标志，新进程如果意外退出要能被 `_read_loop` 感知到 |
| `_worker_id = str(uuid4())` | 每次启动生成新的 worker 标识符，让前端/状态系统区分「重启前」和「重启后」 |

---

### 第三步：确定启动命令

```Python
STREAM_LIMIT = 16 * 1024 * 1024

if getattr(sys, "frozen", False):
    worker_cmd = [sys.executable, "__web-worker", str(self.session_id)]
else:
    worker_cmd = [
        sys.executable,
        "-m",
        "kimi_cli.web.runner.worker",
        str(self.session_id),
    ]
```

`sys.frozen` 是 **PyInstaller 打包标志**。用 PyInstaller 打成单个可执行文件后，`sys.frozen = True`，此时 `sys.executable` 就是打包后的二进制，用内置命令 `__web-worker` 来启动 worker。普通开发环境（`frozen=False`）则用 `python -m kimi_cli.web.runner.worker <session_id>`，这会执行 `worker.py` 的 `main()` → `run_worker(session_id)` → 加载 session、创建 `KimiCLI`、运行 `run_wire_stdio()`。

`STREAM_LIMIT = 16MB` 是 asyncio `StreamReader` 内部缓冲区的上限，默认只有 64KB。传递 base64 编码的图片时，单条消息可能有好几 MB，不调大会被截断。

---

### 第四步：创建子进程

```Python
self._process = await asyncio.create_subprocess_exec(
    *worker_cmd,
    stdin=asyncio.subprocess.PIPE,
    stdout=asyncio.subprocess.PIPE,
    stderr=asyncio.subprocess.PIPE,
    limit=STREAM_LIMIT,
    env=get_clean_env(),
)
```

`asyncio.create_subprocess_exec` 是 asyncio 的非阻塞进程创建，底层调用 `os.fork()` + `execve()`（Unix）。

三个 PIPE 的作用：

| pipe | 方向 | 父进程操作 | 用途 |
| --- | --- | --- | --- |
| `stdin` | 父 → 子 | `process.stdin.write(...)` | 发送 JSON-RPC 消息（prompt/cancel）给子进程 |
| `stdout` | 子 → 父 | `process.stdout.readline()` | 读取 Wire 消息，广播给 WebSocket |
| `stderr` | 子 → 父 | `process.stderr.read()` | 进程崩溃时读取错误信息上报 |

`get_clean_env()` 处理 Linux 上 PyInstaller 打包后 `LD_LIBRARY_PATH` 被污染的问题——PyInstaller 会把自己的 lib 路径注入进去，子进程如果继承这个环境变量会加载错误的动态库。`get_clean_env()` 恢复原始值。

---

### 第五步：启动读取任务

```Python
self._read_task = asyncio.create_task(self._read_loop())
```

`asyncio.create_task` 把 `_read_loop()` 协程包装成一个 `Task`，**立刻加入事件循环调度**，但不等它完成就继续往下走。`_read_loop` 是一个无限循环，持续 `await self._process.stdout.readline()`，每读一行就广播给所有 WebSocket，在子进程 stdout 关闭（进程退出）时自然结束。

---

### 第六步：发出状态通知

```Python
if restart_started_at is not None:
    elapsed_ms = int((time.perf_counter() - restart_started_at) * 1000)
    detail = f"restart_ms={elapsed_ms}"
    await self._emit_status("idle", reason=reason or "start", detail=detail)
    await self._emit_restart_notice(reason=reason, restart_ms=elapsed_ms)
else:
    await self._emit_status("idle", reason=reason or "start", detail=None)
```

普通启动（`restart_started_at is None`）直接广播 `{state: "idle", reason: "start"}`。重启后启动则先计算耗时 `elapsed_ms = now - restart_started_at`，再广播状态并调用 `_emit_restart_notice()` 发出 "Session restarted · 312ms" 通知。`time.perf_counter()` 是高精度计时器（纳秒级），专门用于性能测量，不受系统时钟调整影响，适合计算耗时。

---

### 整个调用链

```
session_stream
    │
    └── session_process.start()
            │
            ├── [锁内] 幂等检查：is_alive? → 直接 return
            │
            ├── 清理旧状态（in_flight / expecting_exit / worker_id）
            │
            ├── 构造 worker_cmd（frozen 判断）
            │
            ├── asyncio.create_subprocess_exec(...)
            │       └── 子进程：python -m kimi_cli.web.runner.worker <session_id>
            │                       │
            │                       ├── load_session_by_id(session_id)
            │                       ├── KimiCLI.create(session)
            │                       └── kimi_cli.run_wire_stdio()
            │                               └── 从 stdin 读 JSON-RPC，处理后写 stdout
            │
            ├── asyncio.create_task(_read_loop())  ← 后台永久读 stdout
            │
            └── _emit_status("idle", ...)  ← 广播给前端
```

子进程启动后，**父子进程通过 stdin/stdout 这两根 pipe 通信**，就像两个进程之间的"电话线"：父进程往 stdin 说话（发 prompt），子进程往 stdout 回话（发 Wire 消息），`_read_loop` 永远在听电话另一头。

---

## `_read_loop` 完整详解

这个方法是一个**永久运行的后台协程**，职责是：持续从子进程 `stdout` 读取输出的每一行，立刻广播给所有 WebSocket，解析消息类型维护 `is_busy` 状态，子进程意外崩溃时上报错误。

---

### 前置断言

```Python
assert self._process is not None
assert self._process.stdout is not None
assert self._process.stderr is not None
```

这是防御性编程。`_read_loop` 只会在 `start()` 里被创建，`start()` 里刚刚创建了子进程，这三个值必然存在。如果不存在，说明调用时序出错，早报错比后面 `AttributeError` 更清晰。

---

### 主循环骨架

```Python
try:
    while True:
        line = await self._process.stdout.readline()
        ...
except asyncio.CancelledError:
    raise
except Exception as e:
    logger.warning(...)
```

`while True` 无限循环，每次 `await readline()` 都会把协程挂起，等待子进程 stdout 有新数据。有数据了才被唤醒继续执行，这期间事件循环可以去处理其他协程，不会阻塞。

最外层 `try/except` 有两个分支：`CancelledError` 必须 `raise` 重新抛出，这是 asyncio 的规范——`CancelledError` 是通过 `task.cancel()` 发出的停止信号（`stop_worker` 里会调用），如果吞掉它，任务就无法被正常取消，会造成资源泄漏；其他 `Exception` 记录日志后静默退出，不让意外错误导致整个服务崩溃。

---

### 核心：处理 `readline()` 的返回值

```Python
line = await self._process.stdout.readline()
if not line:
    if self._process.stdout.at_eof():
        ...  # 进程退出了
    else:
        continue  # 空行，继续
```

`readline()` 有两种返回空 `b""` 的情况：

| 情况 | `at_eof()` | 含义 |
| --- | --- | --- |
| 子进程 stdout 关闭（进程退出） | `True` | 进程死了 |
| 读到了真正的空行（极少见） | `False` | 继续读 |

---

### 子进程意外退出的处理

```Python
if self._process.stdout.at_eof():
    if self._expecting_exit:
        break          # 主动关闭，正常退出循环

    # 意外崩溃：读 stderr 获取错误信息
    stderr = await self._process.stderr.read()
    if not stderr:
        stderr = b"No stderr"

    # 广播一条 JSONRPC 错误给所有前端
    await self._broadcast(
        JSONRPCErrorResponse(
            id=str(uuid4()),
            error=JSONRPCErrorObject(
                code=self._process.returncode or -1,
                message=stderr.decode("utf-8"),
            ),
        ).model_dump_json()
    )

    self._in_flight_prompt_ids.clear()
    await self._emit_status("error", reason="process_exit", detail=...)
    break
```

`**_expecting_exit**`** 标志**：`stop_worker()` 在杀进程前会设 `self._expecting_exit = True`，这样 `_read_loop` 读到 EOF 时知道"是我们主动停的"，安静退出。如果 `_expecting_exit = False`（默认值），EOF 意味着**子进程意外崩溃**，需要：读 stderr 拿到崩溃原因；广播 `JSONRPCErrorResponse`，前端会显示错误信息；`_in_flight_prompt_ids.clear()` 清空进行中的 prompt，因为它们永远不会有回复了；`_emit_status("error", reason="process_exit")` 推送 `error` 状态给前端（停止 loading 转圈，显示错误）。

---

### 有数据时：广播 + 解析

```Python
await self._broadcast(line.decode("utf-8").rstrip("\n"))
```

**先广播，再解析**。这是很重要的顺序设计：广播不需要解析成功，把原始行直接转发给前端，即使解析失败，前端也能收到原始数据。`rstrip("\n")` 去掉行尾换行符，因为 JSON-RPC 协议按行分隔，换行是分隔符不是内容的一部分。

---

### 解析消息，区分类型

```Python
msg = json.loads(line)
match msg.get("method"):
    case "event":
        msg["params"] = deserialize_wire_message(msg["params"])
        await self._handle_out_message(JSONRPCEventMessage.model_validate(msg))
    case "request":
        msg["params"] = deserialize_wire_message(msg["params"])
        await self._handle_out_message(JSONRPCRequestMessage.model_validate(msg))
    case _:
        if msg.get("error"):
            await self._handle_out_message(JSONRPCErrorResponse.model_validate(msg))
        else:
            await self._handle_out_message(JSONRPCSuccessResponse.model_validate(msg))
```

子进程输出的消息遵循 **JSON-RPC 2.0** 协议，用 `method` 字段区分类型：

| `method` | 类型 | 含义 | 例子 |
| --- | --- | --- | --- |
| `"event"` | `JSONRPCEventMessage` | 子进程主动推送的事件（无 id） | LLM 流式输出的 token、工具调用开始/结束 |
| `"request"` | `JSONRPCRequestMessage` | 子进程发起的请求（需要 UI 响应） | 审批请求（用户是否允许执行 shell 命令） |
| 无 `method`，有 `error` | `JSONRPCErrorResponse` | prompt 处理出错的回复 | LLM 调用失败、工具执行异常 |
| 无 `method`，无 `error` | `JSONRPCSuccessResponse` | prompt 处理成功的回复 | 一轮对话完成 |

`deserialize_wire_message(msg["params"])` 是把 `params` 字段里的 JSON 字典转换成具体的 Python 对象（比如 `LLMChunkEvent`、`ToolCallEvent` 等 Wire 消息类型），方便后续处理。`model_validate(msg)` 是 Pydantic 的方法，把普通 dict 解析成带类型的数据对象，同时做字段校验。

---

### `_handle_out_message` 只关心 Response

`event` 和 `request` 进入 `_handle_out_message` 后会直接走默认分支什么都不做，因为它们只是中间过程消息，`_broadcast` 已经把它们发给前端了，不需要在这里额外处理状态。只有 `SuccessResponse` / `ErrorResponse` 才代表"一个 prompt 处理完了"，需要更新 `_in_flight_prompt_ids` 和 `is_busy` 状态：

```Python
case JSONRPCSuccessResponse():
    if message.id in self._in_flight_prompt_ids:
        self._in_flight_prompt_ids.remove(message.id)
    if was_busy and not self.is_busy:
        await self._emit_status("idle", reason="prompt_complete")
```

---

### 整体数据流图

```
子进程 stdout
    │
    │  每完成一行输出（JSON-RPC 消息）
    ▼
readline() 被唤醒
    │
    ├── line = b""  + at_eof?
    │       ├── _expecting_exit=True → break（正常停止）
    │       └── _expecting_exit=False → 读 stderr，广播 Error，emit "error"，break
    │
    └── line 有内容
            │
            ├── _broadcast(line)  ──→  所有 WebSocket（前端实时显示）
            │
            └── json.loads(line)
                    │
                    ├── method="event"   → 流式 token / 工具调用事件
                    │       └── _handle_out_message → 什么都不做（只广播）
                    │
                    ├── method="request" → 审批请求
                    │       └── _handle_out_message → 什么都不做（只广播）
                    │
                    ├── 有 error 字段    → prompt 失败回复
                    │       └── _handle_out_message
                    │               → _in_flight.remove(id)
                    │               → _emit_status("idle", reason="prompt_error")
                    │
                    └── 其他（result）  → prompt 成功回复
                            └── _handle_out_message
                                    → _in_flight.remove(id)
                                    → _emit_status("idle", reason="prompt_complete")
```

---

### 一句话总结

`_read_loop` 就是**子进程 stdout 的永久监听者**：每读到一行立刻转发给前端，同时观察消息类型——普通 event/request 只转发不处理，成功/错误响应则更新 `is_busy` 状态，意外崩溃则上报错误。整个循环直到子进程退出（或 task 被取消）才结束。

---

## `message.id` 是什么？JSON-RPC 对话协议完整详解

`**message.id**`** 是「前端发给子进程的那条 prompt 的 id」**，不是大模型输出的 id。这个 id 由前端在发送 prompt 时自己生成，贯穿整个处理过程的始终，作为"这次对话请求"的唯一标识。

---

### 整个 JSON-RPC 对话协议

这套协议的核心思想是 **Request/Response 配对**，跟 HTTP 请求/响应一模一样：

```
前端                         父进程                     子进程 (kimi worker)
 │                             │                              │
 │── JSONRPCPromptMessage ──→  │                              │
 │   {                         │── stdin 写入 ──────────────→ │
 │     method: "prompt",       │   {method:"prompt",          │
 │     id: "req-abc-123",  ←─────── id: "req-abc-123",       │
 │     params: {               │    params: {user_input:...}} │
 │       user_input: "你好"    │                              │
 │     }                       │                              │  LLM 开始生成
 │   }                         │                              │
 │                             │  ← stdout 读到 ────────────  │
 │ ← event(TurnBegin) ───────  │  {method:"event",            │  开始输出
 │ ← event(StepBegin) ───────  │   params:{type:TurnBegin}}   │
 │ ← event(ThinkPart) ───────  │                              │  思考 token
 │ ← event(TextPart)  ───────  │                              │  文本 token
 │ ← event(ToolCallPart) ────  │                              │  工具调用
 │ ← event(ToolCallEvent) ───  │                              │  工具执行
 │ ← event(TextPart)  ───────  │                              │  继续输出
 │ ← event(TurnEnd)   ───────  │                              │  结束
 │                             │                              │
 │ ← JSONRPCSuccessResponse ─  │  {id: "req-abc-123",  ←────  │  ← 最后这一条！
 │   {                         │   result: {}}                │
 │     id: "req-abc-123",      │                              │
 │     result: {}              │                              │
 │   }                         │                              │
```

关键点：中间所有的 `event`（ThinkPart/TextPart/ToolCall...）都是**通知（Notification）**，没有 `id`，只有 `method`。`JSONRPCSuccessResponse` 才是最后的**响应（Response）**，它的 `id` = 最初 prompt 的 `id` = `"req-abc-123"`，代表「这次 prompt 处理完成了」。

---

### `_handle_out_message` 的角色

```Python
async def _handle_out_message(self, message: JSONRPCOutMessage) -> None:
    match message:
        case JSONRPCSuccessResponse():
            was_busy = self.is_busy
            if message.id in self._in_flight_prompt_ids:
                self._in_flight_prompt_ids.remove(message.id)
            if was_busy and not self.is_busy:
                await self._emit_status("idle", reason="prompt_complete")
        case JSONRPCErrorResponse():
            was_busy = self.is_busy
            if message.id in self._in_flight_prompt_ids:
                self._in_flight_prompt_ids.remove(message.id)
            if was_busy and not self.is_busy:
                await self._emit_status("idle", reason="prompt_error")
        case _:
            return  # event/request：什么都不做
```

它只关心两种消息：`SuccessResponse` 和 `ErrorResponse`。`event` 和 `request` 都走 `case _: return`，直接忽略——因为它们只是中间过程消息，`_broadcast` 已经把它们发给前端了，不需要在这里额外处理状态。

---

### `_in_flight_prompt_ids` 的生命周期

结合 `send_message` 和 `_handle_out_message` 一起看：

```Python
# send_message() 里（发送 prompt 时）：
if isinstance(in_message, JSONRPCPromptMessage):
    self._in_flight_prompt_ids.add(in_message.id)   # ← "req-abc-123" 进 set
    await self._emit_status("busy")

# _handle_out_message() 里（收到最终回复时）：
if message.id in self._in_flight_prompt_ids:
    self._in_flight_prompt_ids.remove(message.id)   # ← "req-abc-123" 出 set
if was_busy and not self.is_busy:
    await self._emit_status("idle")
```

整个生命周期：

```
前端发 prompt {id: "req-abc-123"}
        │
        ▼
_in_flight_prompt_ids = {"req-abc-123"}   → is_busy = True
        │
        │  中间产生 N 个 event（think/text/toolcall...）
        │  _in_flight_prompt_ids 不变，一直是 {"req-abc-123"}
        │
        ▼
子进程最终发 SuccessResponse {id: "req-abc-123"}
        │
        ▼
_in_flight_prompt_ids = {}   → is_busy = False
        │
        ▼
_emit_status("idle", reason="prompt_complete")
```

---

### 为什么用 set 而不是 bool？

```Python
_in_flight_prompt_ids: set[str] = set()
```

虽然 `session_stream` 的主循环里做了 `is_busy` 检查，会拒绝 busy 时的新 prompt，但有一种边界情况：**同一个 session 的两个 WebSocket 几乎同时发送 prompt**（时间差极小，第一个 prompt 还没把 `is_busy` 广播回来就收到了第二个）。用 set 存储所有 in-flight id，就能正确追踪「所有 prompt 都完成了才算 idle」，而不是用一个简单的 bool 标志可能被提前清零。

---

### 一句话总结

`message.id` 是**前端发出的那条 **`**JSONRPCPromptMessage**`** 的 id**。大模型生成过程中产生的所有 event（think/text/toolcall）都是没有 id 的通知消息，`_handle_out_message` 对它们直接忽略。只有当子进程最终回复 `JSONRPCSuccessResponse {id: "req-abc-123"}` 时，才说明这次 prompt 的完整处理（包含所有步骤、工具调用、多轮 LLM 推理）全部结束，从 `_in_flight_prompt_ids` 中移除这个 id，触发 `idle` 状态。

---

## `_handle_in_message` 完整详解

这个函数是**前端消息进入子进程前的预处理拦截器**，核心任务是：当用户发送 prompt 时，把上传的文件内容**透明地注入**到 `user_input` 里，再发给子进程。其他类型的消息（cancel、steer 等）一律原样透传，不做任何处理。

---

### 函数签名

```Python
async def _handle_in_message(self, message: JSONRPCInMessage) -> str | None:
```

输入是已解析的 `JSONRPCInMessage` 对象，输出是 `str`（改写后的 JSON 字符串）或 `None`（不需要改写，原样发送）。调用处（`send_message`）的逻辑是：

```Python
new_message = await self._handle_in_message(in_message)
if new_message is not None:
    message = new_message   # ← 用改写后的消息替换原始消息
# 否则 message 保持原样
process.stdin.write((message + "\n").encode("utf-8"))
```

---

### `match` 分支：只处理 `JSONRPCPromptMessage`

```Python
match message:
    case JSONRPCPromptMessage():
        ...   # 注入文件，改写消息
    case _:
        return None   # 其他消息：返回 None，原样发送
```

只有 `prompt` 消息才需要注入文件，`cancel`、`steer` 等消息直接返回 `None`。

---

### `_encode_uploaded_files` — 文件编码生成器

这是一个 `async generator`（用 `yield` 产出 `ContentPart`），逐个生成上传文件对应的内容部分。

**第一步：找到上传目录**

```Python
uploads_dir = session.kimi_cli_session.dir / "uploads"
if not uploads_dir.exists():
    return   # 没有上传文件，直接结束生成器
```

上传文件存放在 session 目录下的 `uploads/` 子目录，比如 `~/.kimi/sessions/abc123/uploads/photo.jpg`。

**第二步：**`**.sent**`** 标记 — 避免重复发送**

```Python
sent_marker = uploads_dir / ".sent"
if sent_marker.exists():
    already_sent = json.loads(sent_marker.read_text())
    self._sent_files.update(already_sent)

files = [f for f in all_files if f.name not in self._sent_files]
```

这里有两层防重复机制：

| 机制 | 数据结构 | 持久化 | 用途 |
| --- | --- | --- | --- |
| `self._sent_files` | 内存 set | 否（重启丢失） | 当前进程已发过的文件 |
| `uploads/.sent` | 磁盘文件 | 是 | 上一个进程已发过的文件（重启后继承） |

`.sent` 文件保留不删除，这样进程重启后新进程会读取它，避免把同一张图片发两遍给大模型。

**第三步：先发文件列表摘要**

```Python
file_list_lines = ["<uploaded_files>"]
for idx, (file, _) in enumerate(file_infos, start=1):
    file_list_lines.append(f"{idx}. {file}")
file_list_lines.append("</uploaded_files>")
yield TextPart(text="\n".join(file_list_lines) + "\n\n")
```

无论文件是什么类型，都先 yield 一个文件清单，让大模型知道上传了哪些文件：

```
<uploaded_files>
1. /Users/thosor/.kimi/sessions/abc/uploads/photo.jpg
2. /Users/thosor/.kimi/sessions/abc/uploads/data.csv
</uploaded_files>
```

**第四步：根据文件类型和模型能力，决定编码方式**

首先检查当前模型是否支持视觉/视频：

```Python
config = load_config()
capabilities = config.models[config.default_model].capabilities
is_vision = "image_in" in capabilities    # 支持图片输入
is_video_in = "video_in" in capabilities  # 支持视频输入
```

然后对每个文件按类型处理。**图片文件**（模型支持视觉时）：读取原始字节，用 Pillow 打开，如果超过 4096px 则等比缩小，转为 PNG 后 base64 编码，产出三个 part：

```Python
yield TextPart(text=f'<image path="{file_path}" content_type="{mime_type}">')
yield ImageURLPart(image_url=...(url=f"data:image/png;base64,{encoded}"))
yield TextPart(text="</image>\n\n")
```

缩放到 4096 以内是为了避免超出模型上下文限制，`data:image/png;base64,...` 是多模态 LLM 标准的图片内嵌格式。**视频文件**（模型支持视频时）只发路径标记，不内嵌——视频太大不适合 base64，让 agent 用 `ReadMediaFile` 工具去读：

```Python
yield TextPart(text=f'<video path="{file_path}" content_type="{mime_type}">')
yield TextPart(text="</video>\n\n")
```

**文本类文件**（`.py`/`.md`/`.json`/`.csv` 等）直接把内容以文本形式嵌入，包裹在 `<document>` 标签里：

```Python
yield TextPart(text=f'<document path="{file_path}" content_type="{mime_type}">')
yield TextPart(text=text_content)
yield TextPart(text="</document>\n\n")
```

`errors="replace"` 遇到无法解码的字节用 `?` 替换，不会因为乱码文件报错崩溃。不支持的文件类型（如 `.exe`、`.zip`）则跳过，不产出任何 part。

**第五步：标记已发送**

```Python
for file in files:
    self._sent_files.add(file.name)
```

只更新内存的 `_sent_files`，`.sent` 磁盘文件由别的地方负责写（fork 时），这里只维护当前进程的内存状态。

---

### 回到 `_handle_in_message`：组装最终消息

```Python
user_input: list[ContentPart] = []
async for part in self._encode_uploaded_files():
    user_input.append(part)       # ← 文件内容 parts

# 处理用户的文字输入
if isinstance(message.params.user_input, str):
    if message.params.user_input != "KIMI_FILE_UPLOAD_WITHOUT_MESSAGE":
        user_input.append(TextPart(text=message.params.user_input))
else:
    user_input += message.params.user_input
```

`"KIMI_FILE_UPLOAD_WITHOUT_MESSAGE"` 是一个特殊标记，意思是「用户只上传了文件，没有输入文字」，这种情况下不加任何文字 part，只发文件内容。最终组装成新的 JSON 消息，**id 保持不变**：

```Python
return json.dumps({
    "jsonrpc": "2.0",
    "method": "prompt",
    "id": message.id,          # ← id 不变，保持原始 prompt id
    "params": {
        "user_input": [part.model_dump(mode="json") for part in user_input],
    },
})
```

---

### 完整的数据流图

假设用户上传了 `photo.jpg` 和 `data.csv`，同时输入「帮我分析这些数据」：

```
前端发送的原始消息：
{
  "method": "prompt",
  "id": "req-123",
  "params": { "user_input": "帮我分析这些数据" }
}

_handle_in_message 处理后变成：
{
  "method": "prompt",
  "id": "req-123",           ← id 不变
  "params": {
    "user_input": [
      {"type":"text","text":"<uploaded_files>\n1. /path/photo.jpg\n2. /path/data.csv\n</uploaded_files>\n\n"},
      {"type":"text","text":"<image path=\"/path/photo.jpg\" content_type=\"image/jpeg\">"},
      {"type":"image_url","image_url":{"url":"data:image/png;base64,iVBORw0..."}},
      {"type":"text","text":"</image>\n\n"},
      {"type":"text","text":"<document path=\"/path/data.csv\" content_type=\"text/csv\">"},
      {"type":"text","text":"name,age\nAlice,30\n..."},
      {"type":"text","text":"</document>\n\n"},
      {"type":"text","text":"帮我分析这些数据"}   ← 用户原始文字放在最后
    ]
  }
}
```

子进程收到这个消息后，大模型就能同时看到图片、文件内容以及用户的问题。

---

## `get_runner_ws` 的来源追踪

`runner` 来自 `ws.app.state.runner`，那就要看这个 `runner` 是什么时候挂上去的。

### 完整来源链

FastAPI 启动时通过 `lifespan` 钩子创建 `KimiCLIRunner` 并挂到 `app.state`：

```Python
# web/app.py  168-186
@asynccontextmanager
async def lifespan(app: FastAPI):
    runner = KimiCLIRunner()
    app.state.runner = runner   # ← 在这里
    runner.start()
    yield
    await runner.stop()
```

调用链如下：

```
FastAPI 启动 (lifespan)
    → KimiCLIRunner()
    → app.state.runner = runner          ← 挂到 FastAPI app 的全局状态上
    → runner.start()
```

之后 WebSocket 连接进来时：

```
WebSocket 请求 /{session_id}/stream
    → FastAPI Depends(get_runner_ws)
    → get_runner_ws(ws) → ws.app.state.runner   ← 从 app 全局状态取出来
    → 注入给 session_stream 函数的 runner 参数
```

```Python
# src/kimi_cli/web/api/sessions.py  109-111
def get_runner_ws(ws: WebSocket) -> KimiCLIRunner:
    """Get the KimiCLIRunner from the FastAPI app state (for WebSocket routes)."""
    return ws.app.state.runner
```

### 为什么 HTTP 和 WebSocket 要分两个函数

```Python
# src/kimi_cli/web/api/sessions.py  104-111
def get_runner(req: Request) -> KimiCLIRunner:
    """Get the KimiCLIRunner from the FastAPI app state."""
    return req.app.state.runner

def get_runner_ws(ws: WebSocket) -> KimiCLIRunner:
    """Get the KimiCLIRunner from the FastAPI app state (for WebSocket routes)."""
    return ws.app.state.runner
```

逻辑完全一样，区别只是参数类型——普通 HTTP 路由的 `Depends` 注入的是 `Request`，WebSocket 路由注入的是 `WebSocket`，FastAPI 不能用同一个函数，所以写了两个。

### KimiCLIRunner 是什么

```Python
# src/kimi_cli/web/runner/process.py  659-693
class KimiCLIRunner:
    """Manages multiple session processes."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, SessionProcess] = {}
        self._lock = asyncio.Lock()

    async def get_or_create_session(self, session_id: UUID) -> SessionProcess:
        """Get or create a session process."""
        async with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = SessionProcess(session_id)
            return self._sessions[session_id]
```

它是一个**全局单例进程管理器**，维护一张 `session_id → SessionProcess` 的映射表。WebSocket 建立连接后，`session_stream` 会用这个 `runner` 调用 `get_or_create_session`，懒创建对应的 `SessionProcess`，再把 WebSocket 挂上去开始通信。
