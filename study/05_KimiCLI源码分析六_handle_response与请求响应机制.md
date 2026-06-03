# KimiCLI 源码分析（六）：_handle_response 与请求响应机制

# 深入讲解 `_handle_response` 方法

`_handle_response` 是**客户端向 WireServer 回复之前发出的请求**的处理器，是请求-响应双向通信的核心。

## 核心概念：请求-响应流程

```Plain
agent 需要用户操作
      ↓
WireServer 发送请求给客户端
(JSONRPCRequestMessage: {"id": "msg-1", "params": {...}})
      ↓
客户端处理请求（显示 UI 等）
      ↓
客户端发送响应给 WireServer
(JSONRPCSuccessResponse: {"id": "msg-1", "result": {...}})
      ↓
_handle_response() 处理响应   ← 本文重点
      ↓
将结果通知给等待中的 agent（via request.resolve()）
      ↓
agent 继续运行
```

## 第 1 步：查找对应的待处理请求

```python
async def _handle_response(self, msg: JSONRPCSuccessResponse | JSONRPCErrorResponse) -> None:
    request = self._pending_requests.pop(msg.id, None)
    if request is None:
        logger.error("No pending request for response id={id}", id=msg.id)
        return
```

`pop(msg.id, None)` 从 `_pending_requests` 字典中移除并返回请求对象。用 `pop` 而不是 `get` 是为了防止重复处理同一个请求，这是一个原子操作。

数据生命周期：

1.

1.

1.

1.

1.

| 步骤 | 数据结构 | 时间 |
| --- | --- | --- |
| Agent 需要批准 | `ApprovalRequest` 对象 | agent 执行中 |
| WireServer 记录 | `_pending_requests["req-123"] = ApprovalRequest(...)` | 发送请求时 |
| 等待客户端响应 | `await request.wait()` | agent 阻塞 |
| 客户端回复 | `{"id": "req-123", "result": {...}}` | 用户操作后 |
| 本方法查找 | `request = _pending_requests.pop("req-123")` | 响应到达时 |

## 第 2 步：按请求类型处理（模式匹配）

### ApprovalRequest（批准请求）

```python
case ApprovalRequest():
    if isinstance(msg, JSONRPCErrorResponse):
        request.resolve("reject")
        return

    try:
        result = ApprovalResponse.model_validate(msg.result)
    except pydantic.ValidationError as e:
        logger.error(...)
        request.resolve("reject")
        return

    if result.request_id != request.id:
        logger.warning("Approval response id mismatch: ...")
    request.resolve(result.response)
```

| 情况 | 处理 | 原因 |
| --- | --- | --- |
| 错误响应 | `request.resolve("reject")` | 客户端无法提供批准，默认拒绝 |
| 验证失败 | `request.resolve("reject")` | 数据格式错误，拒绝请求 |
| ID 不匹配 | 警告日志 + 继续 | 数据可能被篡改，但继续处理 |
| 成功 | `request.resolve(result.response)` | 将批准/拒绝结果传回 agent |

### ToolCallRequest（外部工具调用请求）

```python
case ToolCallRequest():
    if isinstance(msg, JSONRPCErrorResponse):
        error = msg.error.message
        request.resolve(ToolError(message=error, brief="External tool error"))
        return

    try:
        tool_result = ToolResult.model_validate(msg.result)
    except pydantic.ValidationError as e:
        request.resolve(ToolError(message="Invalid tool result payload from client.", brief="Invalid tool result"))
        return

    if tool_result.tool_call_id != request.id:
        logger.warning("Tool result id mismatch: ...")
    request.resolve(tool_result.return_value)
```

| 情况 | 处理 | 返回给 agent |
| --- | --- | --- |
| 错误响应 | 解析错误信息 | `ToolError(message="...")` |
| 验证失败 | 创建验证错误 | `ToolError(message="Invalid...")` |
| 成功 | 提取工具返回值 | `tool_result.return_value` |

使用场景：agent 需要调用部署在客户端的外部工具（比如在浏览器里执行 JavaScript），通过 Wire 协议将调用转发到客户端执行，再将结果取回。

### QuestionRequest（提问请求）

```python
case QuestionRequest():
    if isinstance(msg, JSONRPCErrorResponse):
        request.resolve({})
        return
    try:
        result = QuestionResponse.model_validate(msg.result)
    except pydantic.ValidationError as e:
        request.resolve({})
        return
    if result.request_id != request.id:
        logger.warning("Question response id mismatch: ...")
    request.resolve(result.answers)
```

错误或验证失败时返回空字典 `{}`，允许 agent 在没有用户答案的情况下继续运行。成功时返回 `result.answers` 答案字典。

## 关键设计模式

### 异步等待模式（Future 模式）

每个 `Request` 对象内部维护一个 `asyncio.Future`：

```python
class ApprovalRequest:
    def _get_future(self):
        if self._future is None:
            self._future = asyncio.get_event_loop().create_future()
        return self._future

    async def wait(self):
        return await self._get_future()   # agent 在此阻塞

    def resolve(self, response):
        future = self._get_future()
        if not future.done():
            future.set_result(response)   # 解开阻塞！
```

完整调用链：

```python
# 1. 发送请求，同时记录到 _pending_requests
self._pending_requests[msg_id] = request
await self._send_msg(JSONRPCRequestMessage(...))

# 2. agent 中阻塞等待
response = await request.wait()

# 3. 响应到达，_handle_response() 调用 resolve()
request.resolve(response)   # 解开 agent 的阻塞，agent 继续执行
```

### ID 匹配验证

所有三种请求都检查 `result.request_id != request.id`，防止客户端发送了错误的响应或并发场景下的消息混乱。

## 完整的工作流时序图

```Plain
客户端                    WireServer              Agent
  │                          │                      │
  │                          │ ← 需要批准           │
  │                          │                      ├─ 创建 ApprovalRequest
  │                          │                      ├─ await request.wait()（阻塞）
  │                          │                      │
  │ ← JSONRPCRequestMessage  │                      │
  │     {"id": "A1"}         │                      │
  │                          │                      │
  ├─ 显示 UI，用户点击"批准" │                      │
  │                          │                      │
  │ → JSONRPCSuccessResponse  │                      │
  │     {"id": "A1", ...}    │                      │
  │                          │                      │
  │              ├─ _handle_response()              │
  │              ├─ request = pop("A1")             │
  │              ├─ 验证数据                        │
  │              └─ request.resolve("approve") ────→├─ 继续执行
  │                          │                      │
```

## 三种请求的错误处理哲学

| 请求类型 | 错误时的响应 | 哲学 |
| --- | --- | --- |
| ApprovalRequest | `"reject"` | 保守安全，未明确批准就视为拒绝 |
| ToolCallRequest | `ToolError(...)` | 让 agent 知道发生了什么，由它决定如何处理 |
| QuestionRequest | `{}` | 容错宽松，允许 agent 在没有答案的情况下继续 |

---

# `_read_loop()` 的停止机制

`_read_loop()` 看起来是无限循环，但实际上有 **3 种方式**可以停止它。

## 方式 1：stdin 关闭（正常退出）

```python
while True:
    raw_line = await self._reader.readline()
    if not raw_line:
        logger.info("stdin closed, Wire server exiting")
        break   # ← 唯一的 break！
```

当客户端关闭连接、父进程关闭管道或用户关闭 stdin 时，`readline()` 返回空字节串 `b''`，`if not raw_line` 成立，循环退出。

## 方式 2：Ctrl+C 中断（信号处理）

`serve()` 方法中使用 `asyncio.wait()` 并发监控多个任务：

```python
stop_event = asyncio.Event()
loop = asyncio.get_running_loop()
remove_sigint = install_sigint_handler(loop, stop_event.set)

read_task = asyncio.create_task(self._read_loop())
stop_task = asyncio.create_task(stop_event.wait())

done, pending = await asyncio.wait(
    {read_task, stop_task},
    return_when=asyncio.FIRST_COMPLETED,
)
if stop_event.is_set():
    logger.info("Wire server interrupted, shutting down")
    if self._cancel_event is not None:
        self._cancel_event.set()
    if not read_task.done():
        read_task.cancel()   # ← 取消任务！
    with contextlib.suppress(asyncio.CancelledError):
        await read_task
```

时序图：

```
用户按 Ctrl+C
      ↓
操作系统发送 SIGINT 信号
      ↓
install_sigint_handler 捕获
      ↓
调用 stop_event.set()
      ↓
stop_event.wait() 完成
      ↓
asyncio.wait() 返回
      ↓
read_task.cancel()  ← 中断 _read_loop!
      ↓
_read_loop 中的 await readline() 抛出 CancelledError
      ↓
循环中止
```

信号处理器的跨平台实现（来自 signals.py）：

```python
try:
    loop.add_signal_handler(signal.SIGINT, handler)   # Unix
except RuntimeError:
    signal.signal(signal.SIGINT, lambda signum, frame: handler())  # Windows
```

## 方式 3：Task 被取消（外部取消）

任何地方调用 `read_task.cancel()` 都会导致 `_read_loop()` 中当前挂起的 `await` 抛出 `CancelledError`，任务终止。

## 完整的任务并发模型

```
serve() 启动
      ↓
创建 3 个并发任务：

┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│   read_task     │  │   stop_task     │  │  write_task     │
│ _read_loop()    │  │ stop_event      │  │ _write_loop()   │
│ 等待 stdin      │  │   .wait()       │  │ 等待消息队列    │
│ 处理消息        │  │ 等待 Ctrl+C     │  │ 发送消息        │
└────────┬────────┘  └────────┬────────┘  └────────┬────────┘
         │                   │                      │
         └───────────────────┴──────────────────────┘
                             │
               asyncio.wait()（FIRST_COMPLETED 模式）
                             │
              ┌──────────────┴──────────────┐
              │                             │
         stop_task 先完成               read_task 先完成
         （Ctrl+C）                     （stdin 关闭）
              │                             │
         read_task.cancel()           read_task.result()
              │                             │
              └──────────────┬──────────────┘
                             │
                         finally 块
                     ├─ 取消所有 pending 任务
                     ├─ _write_queue.shutdown()
                     └─ _shutdown() 清理资源
```

## 两个设计对比：`_read_loop` vs `_write_loop`

`_write_loop()` 有显式的 break：

```python
while True:
    try:
        msg = await self._write_queue.get()
    except QueueShutDown:
        logger.debug("Send queue shut down, stopping Wire server write loop")
        break   # ← 显式 break！
```

| 对比 | `_read_loop()` | `_write_loop()` |
| --- | --- | --- |
| 停止方式 | 外部取消（`task.cancel()`）或 stdin 关闭 | 主动 `queue.shutdown()` 触发 `QueueShutDown` |
| break | 只有 stdin 关闭时 | `QueueShutDown` 异常时 |
| 原因 | stdin 由操作系统管理，无法主动关闭 | 写队列由应用程序管理，可以主动控制 |

## 实际的停止顺序（Ctrl+C 场景）

```
1. Ctrl+C → SIGINT 信号

2. install_sigint_handler 捕获
   → stop_event.set()

3. stop_event.wait() 完成
   → asyncio.wait() 返回

4. read_task.cancel()
   → _read_loop() 中 await readline() 抛出 CancelledError

5. 任务终止
   → read_task 标记为已取消

6. finally 块执行
   ├─ read_task.cancel()（已无效）
   ├─ _write_queue.shutdown()
   │   → _write_loop() 收到 QueueShutDown，break
   └─ _shutdown()（清理所有待处理请求）
```

## 总结

| 停止方式 | 触发条件 | 停止机制 |
| --- | --- | --- |
| 正常退出 | stdin 关闭 | `if not raw_line: break` |
| Ctrl+C | 用户按下 | `read_task.cancel()` + `CancelledError` |
| 主动取消 | 代码调用 | `read_task.cancel()` + `CancelledError` |

`_read_loop()` 本身是无限循环，但它被包装在一个 asyncio Task 中，该 Task 可以被取消。`serve()` 方法通过 `asyncio.wait(FIRST_COMPLETED)` 监控所有任务，当收到 Ctrl+C 或 stdin 关闭时，优雅地中止整个服务。这是典型的 **asyncio 多任务协调模式**。
