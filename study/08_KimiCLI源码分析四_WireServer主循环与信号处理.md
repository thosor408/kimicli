# KimiCLI 源码分析（四）：WireServer 主循环与信号处理

---

# WireServer.serve() 主事件循环详解

## 整体架构：三个并发任务

```Plain
WireServer.serve()
  ├─ _write_loop   持续发送（发送队列 → stdout）
  ├─ _read_loop    持续读取（stdin → 解析 → 分发）
  └─ stop_task     等待停止信号（Ctrl+C）

三个任务并发运行，谁先完成触发主循环逻辑。

```

---

## 逐行讲解

### 初始化 stdio 流

```Python
self._reader, self._writer = await acp.stdio_streams(limit=STDIO_BUFFER_LIMIT)

```

`acp.stdio_streams()` 来自 ACP 库，创建异步 stdio 包装器。`_reader` 异步读取 stdin，`_writer` 异步写入 stdout，`limit=100MB` 防止缓冲区无限增长。

### 创建发送循环

```Python
self._write_task = asyncio.create_task(self._write_loop())

```

`_write_loop` 持续监听发送队列，有消息就序列化为 JSON 写到 stdout：

```Python
async def _write_loop(self) -> None:
    while True:
        try:
            msg = await self._write_queue.get()
        except QueueShutDown:
            break
        self._writer.write(msg.model_dump_json().encode("utf-8") + b"\\n")
        await self._writer.drain()

```

注意 `_write_task` **不参与** `asyncio.wait()`，它在后台持续运行，只有关闭时才停止。

### 安装信号处理

```Python
stop_event = asyncio.Event()
loop = asyncio.get_running_loop()
remove_sigint = install_sigint_handler(loop, stop_event.set)

```

`install_sigint_handler` 为 Ctrl+C（SIGINT）安装处理器，触发时调用 `stop_event.set()`，返回的 `remove_sigint` 函数用于最终清理时恢复原信号处理。

### 创建读取循环和停止任务

```Python
read_task = asyncio.create_task(self._read_loop())
stop_task = asyncio.create_task(stop_event.wait())

```

`read_task` 持续从 stdin 读取一行 → 解码 → 解析 JSON-RPC → 分发处理；`stop_task` 就是在等 `stop_event` 被设置。

### 等待第一个完成

```Python
done, pending = await asyncio.wait(
    {read_task, stop_task},
    return_when=asyncio.FIRST_COMPLETED,
)

```

同时监听两件事：stdin 关闭（read_task 完成）或收到 Ctrl+C（stop_task 完成）。谁先发生都会从这里返回。

### 处理两种退出情况

```Python
if stop_event.is_set():
    # 用户按 Ctrl+C
    logger.info("Wire server interrupted, shutting down")
    if self._cancel_event is not None:
        self._cancel_event.set()     # 通知 Soul 停止
    if not read_task.done():
        read_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await read_task          # 等待任务真正退出

elif read_task in done:
    # stdin 关闭或 read_task 异常
    read_task.result()               # 有异常则重新抛出

```

**取消后必须 await**：`cancel()` 只是发送信号，协程需要时间处理 `CancelledError` 并释放资源，`await` 确保任务真正停止。

### finally 块：保证清理

```Python
finally:
    remove_sigint()           # 恢复原信号处理
    for task in pending:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
    await self._shutdown()

```

`_shutdown()` 做五件事：拒绝所有待处理请求（ApprovalRequest、ToolCallRequest 等）、通知 Soul 停止、关闭发送队列并等待 `_write_task`、等待所有分发任务、关闭 stdio 流。

---

## 两种退出场景时间线

### 场景1：用户按 Ctrl+C

```Plain
T=0     serve() 启动，三个任务并发运行
T=运行中  read_loop 处理消息，write_loop 发送消息
T=Ctrl+C  SIGINT → stop_event.set() → stop_task 唤醒
T=立刻    asyncio.wait() 返回，done={stop_task}, pending={read_task}
          → cancel_event.set()（通知 Soul）
          → read_task.cancel() + await read_task
T=finally → remove_sigint()
          → _shutdown()（拒绝待处理请求、关闭 stdio）
T=完成    serve() 返回

```

### 场景2：IDE 断开连接（stdin 关闭）

```Plain
T=运行中  read_loop 在 await readline()
T=stdin关闭  readline() 返回 b''（EOF）
            read_loop break，read_task 完成
T=立刻    asyncio.wait() 返回，done={read_task}, pending={stop_task}
          → read_task.result()（无异常，继续）
T=finally → 取消 stop_task
          → _shutdown()
T=完成    服务器正常关闭

```

---

## 关键设计点

`**_write_task 不参与 asyncio.wait()**`：发送循环应该持续运行直到关闭阶段，这样能确保所有消息在关闭前被发送出去。

**try-except-finally 结构**：`try` 监听两个任务，`except KeyboardInterrupt` 是双保险（某些情况下 Ctrl+C 会绕过信号处理直接抛出异常），`finally` 无论如何都执行清理。

`**pending 变量**`：初始化为 `tasks`，之后 `asyncio.wait()` 会更新它。即使 `asyncio.wait()` 抛出异常，`finally` 里也能正确取消剩余任务（因为 `pending` 初始值包含了所有任务）。

---

## 三个阶段总结

| 阶段 | 动作 | 目的 |
| --- | --- | --- |
| 启动 | 创建三个并发任务 | 准备 I/O 和信号处理 |
| 运行 | `wait(FIRST_COMPLETED)` | 监听任何退出条件 |
| 清理 | `finally` + `_shutdown()` | 保证资源被释放 |

---

# `_shutdown()` 完整实现详解

`_shutdown()` 是 WireServer 关闭时的五步清理流程：

```python
async def _shutdown(self) -> None:
    # 1. 拒绝所有待处理的请求
    for request in self._pending_requests.values():
        if not request.resolved:
            match request:
                case ApprovalRequest():
                    request.resolve("reject")
                case ToolCallRequest():
                    request.resolve(ToolError(...))
                case QuestionRequest():
                    request.resolve({})

    # 2. 通知 Soul 停止
    if self._cancel_event is not None:
        self._cancel_event.set()

    # 3. 关闭发送队列，等待 _write_task 完成
    self._write_queue.shutdown()
    await self._write_task

    # 4. 等待所有消息分发任务完成
    await asyncio.gather(*self._dispatch_tasks, return_exceptions=True)

    # 5. 关闭 stdio 流
    self._writer.close()
    await self._writer.wait_closed()
    self._reader = None
```

**第1步：拒绝待处理请求**。关闭时如果有正在等待用户响应的请求（工具调用批准、问题询问等），要主动拒绝它们，否则 Soul 会一直阻塞等待永远不会到来的响应。三种请求类型分别有不同的拒绝方式：`ApprovalRequest` 返回 `"reject"`、`ToolCallRequest` 返回 `ToolError`、`QuestionRequest` 返回空字典。

**第2步：通知 Soul 停止**。设置 `_cancel_event` 让 Soul 的执行循环感知到取消信号，主动退出当前推理步骤。

**第3步：关闭发送队列**。`write_queue.shutdown()` 让 `_write_loop` 在队列变空后自然退出（抛出 `QueueShutDown`），然后 `await self._write_task` 等待它真正结束，确保所有消息都被发送出去。

**第4步：等待分发任务**。`_dispatch_tasks` 是处理各种请求的并发任务集合，用 `return_exceptions=True` 防止某个任务的异常导致其他任务被取消。

**第5步：关闭 stdio**。先 `close()` 发起关闭，再 `await wait_closed()` 等待底层缓冲区全部刷出，最后清空 `_reader` 引用。

---

# `install_sigint_handler` 信号处理详解

```python
def install_sigint_handler(
    loop: asyncio.AbstractEventLoop,
    callback: Callable[[], None],
) -> Callable[[], None]:
    """Install a SIGINT handler that calls callback, returns a remover."""
    original_handler = signal.getsignal(signal.SIGINT)

    def _handler(signum: int, frame: Any) -> None:
        loop.call_soon_threadsafe(callback)

    signal.signal(signal.SIGINT, _handler)

    def _remove() -> None:
        signal.signal(signal.SIGINT, original_handler)

    return _remove
```

**为什么要自定义信号处理而不用 **`**asyncio.add_signal_handler**`**？**

`asyncio.add_signal_handler` 只在 Unix 上支持，Windows 不支持。`signal.signal` + `loop.call_soon_threadsafe` 是跨平台方案：信号处理函数在主线程被调用，`call_soon_threadsafe` 把回调安全地投递到 event loop 线程执行，避免在信号处理上下文中直接调用异步代码（这是不安全的）。

`**original_handler**`** 的保存和恢复**：进入时保存原来的处理器，返回的 `_remove` 函数会把它恢复回去，确保 WireServer 的信号劫持不会影响进程的其他部分。

**完整的 Ctrl+C 信号链**：

```Plain
用户按 Ctrl+C
  ↓
OS 发送 SIGINT
  ↓
_handler(signum, frame) 被调用（主线程）
  ↓
loop.call_soon_threadsafe(stop_event.set)
  ↓
event loop 下一次迭代执行 stop_event.set()
  ↓
stop_task（await stop_event.wait()）被唤醒
  ↓
asyncio.wait() 返回，done={stop_task}
  ↓
进入关闭流程
```

`call_soon_threadsafe` 这一层的作用：信号处理函数可能在任意时刻打断正在运行的协程，直接调用 `stop_event.set()` 可能引发竞态条件，通过 `call_soon_threadsafe` 投递到 event loop 的任务队列，保证在协程调度点安全执行。

---

# `asyncio.create_task()` 详解

## 三种运行异步函数的方式

### 方式1：直接 await（顺序阻塞）

```python
async def main():
    result = await some_async_function()
    # 必须等待完成才能继续
    print(result)
```

`await` 会阻塞当前协程，直到被等待的函数完成。

### 方式2：create_task（后台并发运行）

```python
async def main():
    task = asyncio.create_task(some_async_function())
    # 立即返回，函数在后台运行
    print("Task 已启动")
    result = await task  # 需要时再等结果
```

`create_task` 立即返回 `Task` 对象，函数已经在后台开始执行。

### 方式3：asyncio.gather（并发等待多个）

```python
async def main():
    results = await asyncio.gather(func1(), func2())
    # 两个函数并发运行，全部完成后返回结果列表
```

---

## create_task 的关键特性

**立即返回，不阻塞**：`create_task` 调用后代码立即继续执行，函数在事件循环后台并发运行。

**需要活跃的 event loop**：只能在 `async` 函数内调用，否则抛出 `RuntimeError: no running event loop`。

**Task 自动开始执行**：不需要手动启动，创建即运行。

**不 await 会怎样**：如果 main 函数结束时 Task 还未完成，event loop 关闭后 Task 会被取消。最佳实践是总是 `await` 或用 `gather`。

---

## 并发效果对比演示

```python
import asyncio

async def task_a():
    await asyncio.sleep(1)
    return "A"

async def task_b():
    await asyncio.sleep(0.5)
    return "B"

# 顺序执行：总耗时 1.5 秒
async def sequential():
    a = await task_a()  # 等 1 秒
    b = await task_b()  # 再等 0.5 秒

# 并发执行：总耗时 1 秒
async def concurrent():
    ta = asyncio.create_task(task_a())
    tb = asyncio.create_task(task_b())
    a = await ta
    b = await tb
```

输出顺序对比：

```Plain
顺序：Task A 开始 → Task A 结束 → Task B 开始 → Task B 结束（1.5s）
并发：Task A 开始 → Task B 开始 → Task B 结束 → Task A 结束（1.0s）
```

---

## WireServer 中的设计原因

```python
async def serve(self) -> None:
    self._write_task = asyncio.create_task(self._write_loop())
    read_task = asyncio.create_task(self._read_loop())
    stop_task = asyncio.create_task(stop_event.wait())

    done, pending = await asyncio.wait(
        {read_task, stop_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
```

三个任务必须用 `create_task` 而不是 `await`，原因是：如果 `await self._write_loop()`，`serve()` 就会永久阻塞在那里，`_read_loop` 和 `stop_task` 永远不会启动。用 `create_task` 让三者并发运行，再用 `asyncio.wait(FIRST_COMPLETED)` 监听"谁先完成"，这才是正确的并发服务器模式。

---

## 三种方式对比

| 操作 | 行为 | 返回值 |
| --- | --- | --- |
| `await func()` | 同步等待，阻塞当前协程 | 函数结果 |
| `create_task(func())` | 立即后台运行，不阻塞 | `asyncio.Task` 对象 |
| `gather(func1(), func2())` | 并发执行后统一等待 | 结果列表 |

---

## 一句总结

`**create_task**`** 就是后台运行：立即返回 Task 对象，函数已在事件循环中并发执行，需要结果时再 **`**await**`** 取回。WireServer 用它启动三个持续运行的任务（读、写、等待信号），再用 **`**asyncio.wait**`** 监听谁先完成**。

---

# 信号处理器的生命周期：为什么要卸载

## 信号处理器的三个状态

**状态1：默认处理**。未设置自定义处理器时，SIGINT 的默认行为是立即杀死进程，无法优雅关闭。

**状态2：安装自定义处理器**。覆盖默认处理器后，Ctrl+C 触发自定义逻辑（如设置 `stop_event`），可以执行优雅关闭流程。

**状态3：卸载，恢复原状**。移除自定义处理器，SIGINT 恢复为安装前的处理器（可能是系统默认，也可能是其他库之前设置的）。

---

## 为什么必须卸载

**原因1：资源清理**。event loop 为每个信号处理器保存注册信息，不卸载会泄漏资源，并可能影响后续使用 event loop 的代码。

**原因2：避免重复安装**。如果同一个程序多次启动/关闭 WireServer，不卸载会导致处理器被多次安装，行为不确定。

**原因3：不污染其他代码**。最关键的场景：应用代码有自己的 SIGINT 处理器，调用某个库后，库安装了自己的处理器且没有卸载，应用的关闭逻辑就被破坏了。信号处理器是全局变量，必须用完就恢复。

---

## Unix vs Windows 的差异

```python
# Unix：使用 event loop 层面的 API
try:
    loop.add_signal_handler(signal.SIGINT, handler)

    def remove():
        loop.remove_signal_handler(signal.SIGINT)  # 卸载后恢复为默认

    return remove
except RuntimeError:
    pass

# Windows：signal.signal 保存原处理器后再覆盖
previous = signal.getsignal(signal.SIGINT)  # 先保存！
signal.signal(signal.SIGINT, lambda signum, frame: handler())

def remove():
    signal.signal(signal.SIGINT, previous)  # 恢复为保存的原处理器

return remove
```

关键差异：Unix 卸载后恢复为系统默认；Windows 卸载后恢复为**调用前保存的处理器**，这样即使在已有自定义处理器的环境中使用也不会丢失它。

---

## 完整的处理器生命周期

```Plain
程序启动
  ↓
初始状态：SIGINT = 默认处理器
  ↓
install_sigint_handler() 调用
  ├─ 保存原处理器 previous = signal.getsignal(SIGINT)
  └─ SIGINT = stop_event.set（WireServer 的处理器）
  ↓
WireServer 运行中
  用户按 Ctrl+C → SIGINT → stop_event.set() → serve() 开始关闭
  ↓
finally 块执行
  └─ remove_sigint()
     └─ SIGINT = previous（恢复原处理器）
  ↓
程序退出，全局状态恢复原样
```

---

## WireServer 中的模式

```python
async def serve(self) -> None:
    # 安装处理器
    remove_sigint = install_sigint_handler(loop, stop_event.set)

    try:
        # 服务器运行...
        done, pending = await asyncio.wait(...)
        ...
    finally:
        remove_sigint()       # 无论如何都卸载
        ...
        await self._shutdown()
```

放在 `finally` 是因为无论正常退出、异常退出还是其他中断，卸载都必须被执行。

---

## 最佳实践模式

```python
# 正确的信号处理器安装模式
def install_handler():
    original = signal.getsignal(signal.SIGINT)  # 保存原值
    signal.signal(signal.SIGINT, my_handler)     # 覆盖

    def cleanup():
        signal.signal(signal.SIGINT, original)   # 恢复原值

    return cleanup

# 使用
cleanup = install_handler()
try:
    ...  # 工作代码
finally:
    cleanup()  # 总是卸载
```

---

## 一句总结

**信号处理器是全局状态：安装前必须保存原值，用完必须在 **`**finally**`** 中恢复，否则会破坏其他代码的信号处理逻辑。**`**remove_sigint()**`** 就是这个恢复动作**。

---

# `_read_loop()` 详解：JSON-RPC 消息读取与分发

## 整体流程

```Plain
从 stdin 读一行
  ↓
raw_line 为空？ → 是 → 关闭服务器
  ↓
字节转字符串，去空白
  ↓
是有效 JSON？ → 否 → PARSE_ERROR
  ↓
是有效 JSON-RPC？ → 否 → INVALID_REQUEST
  ↓
是响应消息？ → 是 → 验证响应格式 → 创建任务分发 → continue
  ↓（否，是请求消息）
是有效的入站方法？ → 否 → METHOD_NOT_FOUND
  ↓
参数有效？ → 否 → INVALID_PARAMS
  ↓
创建任务分发，继续读下一行
```

---

## 逐块讲解

### 读取一行

```python
async def _read_loop(self) -> None:
    assert self._reader is not None

    while True:
        raw_line = await self._reader.readline()
        if not raw_line:
            logger.info("stdin closed, Wire server exiting")
            break
```

`readline()` 异步读取一行（以 `\n` 结尾），没有数据时阻塞等待。返回 `b''` 表示 EOF（客户端断开连接或管道关闭），此时退出循环。

### 字节转字符串

```python
line = raw_line.decode("utf-8", errors="replace").strip()
```

`errors="replace"` 确保无效 UTF-8 字节被替换为 `\ufffd` 而不是抛出异常，`.strip()` 移除尾部换行符。

### 第一层验证：JSON 格式

```python
try:
    msg_json = json.loads(line)
except ValueError:
    await self._send_msg(JSONRPCErrorResponseNullableID(
        id=None,
        error=JSONRPCErrorObject(code=ErrorCodes.PARSE_ERROR, message="Invalid JSON format"),
    ))
    continue
```

`id=None` 是因为连 JSON 都解析不了，根本拿不到 `id` 字段。

### 第二层验证：JSON-RPC 格式

```python
try:
    generic_msg = JSONRPCMessage.model_validate(msg_json)
except pydantic.ValidationError as e:
    await self._send_msg(JSONRPCErrorResponseNullableID(
        id=None,
        error=JSONRPCErrorObject(code=ErrorCodes.INVALID_REQUEST, message="Invalid request"),
    ))
    continue
```

用 Pydantic 验证是否符合 JSON-RPC 2.0 标准（必须有 `jsonrpc: "2.0"`、合法的 `id` 等）。

### 区分响应 vs 请求

```python
if generic_msg.is_response():
    # 处理响应（客户端对服务器之前发出的请求的回复）
    ...
    continue

# 以下处理请求（客户端主动发来的命令）
```

请求（`method` 字段存在）是客户端主动发来的命令；响应（`result`/`error` 字段存在）是客户端对服务器之前问题的回答（如工具调用批准结果）。两者处理逻辑完全不同，必须分支。

### 响应消息处理

```python
if generic_msg.is_response():
    msg = JSONRPCInMessageAdapter.validate_python(msg_json)
    if not isinstance(msg, (JSONRPCSuccessResponse, JSONRPCErrorResponse)):
        logger.error(...)
        continue

    task = asyncio.create_task(self._dispatch_msg(msg))
    task.add_done_callback(self._dispatch_tasks.discard)
    self._dispatch_tasks.add(task)
    continue
```

验证后立即创建任务异步分发。`_dispatch_tasks` 追踪所有正在处理的任务，`add_done_callback(discard)` 在任务完成后自动从集合中移除，`_shutdown()` 时会 `await asyncio.gather(*self._dispatch_tasks)` 等待所有任务完成，保证优雅关闭时没有消息被丢弃。

### 请求消息：方法验证

```python
if not generic_msg.method_is_inbound():
    if generic_msg.id is not None:
        await self._send_msg(JSONRPCErrorResponse(
            id=generic_msg.id,
            error=JSONRPCErrorObject(
                code=ErrorCodes.METHOD_NOT_FOUND,
                message=f"Unexpected method received: {generic_msg.method}",
            ),
        ))
    continue
```

`method_is_inbound()` 检查方法名是否是合法的入站方法（例如客户端不应该发 `turnEnd`，那是服务器发的）。检查 `id is not None` 是因为只有有 `id` 的消息需要回复错误，通知类消息（无 `id`）忽略即可。

### 请求消息：参数验证与分发

```python
try:
    msg = JSONRPCInMessageAdapter.validate_python(msg_json)
except pydantic.ValidationError as e:
    if generic_msg.id is not None:
        await self._send_msg(JSONRPCErrorResponse(
            id=generic_msg.id,
            error=JSONRPCErrorObject(code=ErrorCodes.INVALID_PARAMS, ...),
        ))
    continue

task = asyncio.create_task(self._dispatch_msg(msg))
task.add_done_callback(self._dispatch_tasks.discard)
self._dispatch_tasks.add(task)
```

最后一层验证检查具体方法的参数格式是否正确。通过后创建任务分发，模式与响应消息完全一致。

---

## 三层验证设计

| 层级 | 检查内容 | 错误码 | id 是否已知 |
| --- | --- | --- | --- |
| 第1层 | 是否是合法 JSON | `PARSE_ERROR` | 未知（`id=None`） |
| 第2层 | 是否符合 JSON-RPC 格式 | `INVALID_REQUEST` | 可能未知 |
| 第3层 | 方法名和参数是否有效 | `METHOD_NOT_FOUND` / `INVALID_PARAMS` | 已知 |

分层的原因：第1层失败时连 `id` 都解析不到，无法构造标准错误响应；第3层失败时已经完全知道 `id`，可以构造精确的错误回复。

---

## 任务追踪的重要性

```python
# 创建任务时加入追踪
self._dispatch_tasks.add(task)
task.add_done_callback(self._dispatch_tasks.discard)  # 完成自动移除

# 关闭时等待所有任务
await asyncio.gather(*self._dispatch_tasks, return_exceptions=True)
```

不追踪的后果：消息处理中途被关闭，数据不一致，客户端收不到响应。追踪后可以保证优雅关闭时所有消息都被完整处理。

---

## 一句总结

`**_read_loop**`** 是 WireServer 的输入处理引擎：持续读取 stdin、三层验证过滤非法消息、区分请求和响应分别处理、每条消息创建独立任务异步分发，同时追踪所有任务保证优雅关闭**。

---

# `session_stream()` 与 `send_message()` 详解：WebSocket 到子进程的消息转发

## 完整数据流

```Plain
Web 前端（浏览器）
  ↓ WebSocket
FastAPI session_stream()
  ↓ 第1204行：session_process.send_message(message)
send_message()
  ↓ 第655行：process.stdin.write(...)
stdin 管道
  ↓
子进程 WireServer._read_loop()
  ↓
解析 JSON-RPC，处理请求
```

---

## `session_stream()` 函数流程

```python
async def session_stream(
    session_id: UUID,
    websocket: WebSocket,
    runner: KimiCLIRunner = Depends(get_runner_ws),
) -> None:
    # 1. 接受 WebSocket 连接
    await websocket.accept()

    # 2. 获取或创建会话进程（如不存在则创建子进程）
    session_process = await runner.get_or_create_session(session_id)

    # 3. 启动子进程
    await session_process.start()

    # 4. 主循环：转发消息
    while True:
        try:
            message = await websocket.receive_text()   # 从 WebSocket 读消息
            await session_process.send_message(message)  # 转发给子进程
        except WebSocketDisconnect:
            break
```

核心就是第1171行和第1204行：接收 WebSocket 消息，转发给子进程。

---

## `send_message()` 内部流程

```python
async def send_message(self, message: str) -> None:
    # 确保子进程已启动
    await self.start()
    process = self._process
    assert process is not None
    assert process.stdin is not None

    # 验证并分类消息
    try:
        in_message = JSONRPCInMessageAdapter.validate_json(message)
        if isinstance(in_message, JSONRPCPromptMessage):
            self._in_flight_prompt_ids.add(in_message.id)
            if not was_busy:
                await self._emit_status("busy", reason="prompt")
        elif isinstance(in_message, JSONRPCCancelMessage) and not self.is_busy:
            return  # 不忙时收到取消，直接忽略
    except ValueError:
        return  # 格式错误，忽略

    # 处理特殊消息
    new_message = await self._handle_in_message(in_message)
    if new_message is not None:
        message = new_message

    # ★ 核心：写入 stdin 管道 ★
    process.stdin.write((message + "\n").encode("utf-8"))
    await process.stdin.drain()
```

第655-656行是整个链路的关键——把 JSON 字符串加 `\n` 编码后写入子进程的 stdin 管道，再 `drain()` 确保数据真正发送出去。

---

## 数据格式

```python
# 原始消息（WebSocket 收到的）
message = '{"jsonrpc":"2.0","method":"run","id":1,"params":{"prompt":"写一个函数"}}'

# send_message 写入管道的字节串
(message + "\n").encode("utf-8")
# → b'{"jsonrpc":"2.0","method":"run","id":1,"params":{"prompt":"..."}}\n'

# 子进程 _read_loop 的 readline() 读到
raw_line = await self._reader.readline()
# → 同一段字节串，以 \n 结尾
```

`\n` 是行分隔符，`_read_loop` 用 `readline()` 按行读取，每行对应一条 JSON-RPC 消息。

---

## 三层架构

```Plain
┌─────────────────────────┐
│  Web 前端（浏览器）      │
│  WebSocket 客户端        │
└──────────┬──────────────┘
           │ WebSocket
┌──────────▼──────────────┐
│  FastAPI 服务器          │
│  session_stream()        │
│    websocket.receive_text│
│         ↓               │
│    send_message()        │
│    process.stdin.write() │
│    process.stdin.drain() │
└──────────┬──────────────┘
           │ stdin 管道
┌──────────▼──────────────┐
│  Kimi CLI 子进程         │
│  WireServer              │
│  _read_loop()            │
│    readline()            │
│    解析 JSON-RPC         │
│    调用大模型            │
└─────────────────────────┘
```

---

## 关键步骤总结

| 步骤 | 位置 | 操作 |
| --- | --- | --- |
| 1 | `session_stream()` L1171 | `websocket.receive_text()` 接收 WebSocket 消息 |
| 2 | `session_stream()` L1204 | 调用 `send_message()` |
| 3 | `send_message()` L655 | `process.stdin.write(...)` 写入 stdin 管道 |
| 4 | `send_message()` L656 | `process.stdin.drain()` 刷新缓冲区 |
| 5 | 子进程 `_read_loop()` | `readline()` 读取，解析处理 |

---

## 一句总结

`**session_stream()**`** 是 WebSocket 到子进程的消息桥接器：从 WebSocket 接收 JSON-RPC 消息，通过 **`**send_message()**`** 写入子进程的 stdin 管道，子进程的 **`**_read_loop**`** 从管道另一端读取并处理**。

---

# `JSONRPCMessage` 详解：通用消息容器与类型判断

## 整体作用

`JSONRPCMessage` 是一个**通用的 JSON-RPC 消息容器**，用于第一次解析时容纳任何 JSON-RPC 2.0 消息，再通过几个方法判断消息类型，决定后续处理逻辑。

---

## 字段设计

```python
class JSONRPCMessage(_MessageBase):
    method: str | None = None
    id: str | None = None
    params: JsonType | None = None
    result: JsonType | None = None
    error: JSONRPCErrorObject | None = None
```

所有字段都是 `Optional`，因为不同消息类型有不同的字段组合：

| 消息类型 | method | id | params | result | error |
| --- | --- | --- | --- | --- | --- |
| 请求 | ✅ | ✅ | ✅ | ❌ | ❌ |
| 通知 | ✅ | ❌ | ✅ | ❌ | ❌ |
| 成功响应 | ❌ | ✅ | ❌ | ✅ | ❌ |
| 失败响应 | ❌ | ✅ | ❌ | ❌ | ✅ |

---

## 四个判断方法

### `method_is_inbound()`

```python
def method_is_inbound(self) -> bool:
    return self.method in JSONRPC_IN_METHODS
```

检查方法名是否在合法入站方法集合中（如 `{"initialize", "prompt", "steer", "replay", "cancel"}`）。服务器收到消息后先用此方法过滤非法方法名，不在列表中则返回 `METHOD_NOT_FOUND`。

### `is_request()`

```python
def is_request(self) -> bool:
    return self.method is not None and self.id is not None
```

有 `method` + 有 `id` = 请求。JSON-RPC 2.0 标准规定：请求期望服务器回复一个 `id` 相同的响应。

### `is_notification()`

```python
def is_notification(self) -> bool:
    return self.method is not None and self.id is None
```

有 `method` + 没有 `id` = 通知。单向消息，服务器不应该回复任何东西。

### `is_response()`

```python
def is_response(self) -> bool:
    return self.method is None and self.id is not None
```

没有 `method` + 有 `id` = 响应。是对某个请求的回复（`result` 或 `error` 二选一）。

---

## 四种消息类型速查

```Plain
method | id  | 对应类型       | 需要回复？
-------|-----|----------------|----------
  ✅   | ✅  | 请求           | ✅ 必须
  ✅   | ❌  | 通知           | ❌ 不需要
  ❌   | ✅  | 成功/失败响应  | ❌ 不需要
```

---

## 在 `_read_loop()` 中的实际使用

```python
# 第一步：通用容器解析
generic_msg = JSONRPCMessage.model_validate(msg_json)

# 第二步：是响应还是请求？
if generic_msg.is_response():
    # 客户端对服务器之前请求的回复（如工具调用审批结果）
    await self._handle_response(generic_msg)
    continue

# 第三步：方法名是否合法？
if not generic_msg.method_is_inbound():
    await send_error_response(code=METHOD_NOT_FOUND)
    continue

# 第四步：请求 vs 通知
if generic_msg.is_request():
    result = await process(generic_msg)
    await send(JSONRPCSuccessResponse(id=generic_msg.id, result=result))
elif generic_msg.is_notification():
    await process(generic_msg)  # 处理但不回复
```

---

## 完整示例

```python
# 请求
msg = JSONRPCMessage.model_validate({
    "jsonrpc": "2.0", "method": "prompt", "id": "123",
    "params": {"user_input": "hello"}
})
msg.is_request()        # True
msg.is_notification()   # False
msg.is_response()       # False
msg.method_is_inbound() # True

# 成功响应
resp = JSONRPCMessage.model_validate({
    "jsonrpc": "2.0", "id": "123", "result": {"output": "world"}
})
resp.is_request()       # False
resp.is_response()      # True

# 通知（无 id）
notif = JSONRPCMessage.model_validate({
    "jsonrpc": "2.0", "method": "steer",
    "params": {"content": "stop"}
})
notif.is_notification() # True
notif.is_request()      # False
```

---

## 设计模式

`JSONRPCMessage` 体现了三步处理模式：第一步用通用容器接收任何消息，第二步用 `is_xxx()` 方法快速分类，第三步再用具体消息类（`JSONRPCPromptMessage` 等）做详细参数验证。这样层次清晰，错误处理明确，每层的职责单一。

---

## 一句总结

`**JSONRPCMessage**`** 是 JSON-RPC 消息的"通用容器 + 分类器"：所有字段可选以容纳任意消息类型，四个 **`**is_xxx()**`** 方法根据 **`**method**`** 和 **`**id**`** 的有无快速判断消息类型，驱动后续不同的处理分支**。

---

# `_handle_prompt()` 详解：Agent 执行一个完整对话轮次

## 函数签名

```python
async def _handle_prompt(
    self, msg: JSONRPCPromptMessage
) -> JSONRPCSuccessResponse | JSONRPCErrorResponse:
```

输入已验证的用户输入消息，输出成功或失败的 JSON-RPC 响应。

---

## 第一部分：并发保护

```python
if self._is_streaming:
    return JSONRPCErrorResponse(
        id=msg.id,
        error=JSONRPCErrorObject(
            code=ErrorCodes.INVALID_STATE,
            message="An agent turn is already in progress",
        ),
    )
```

`_is_streaming` 是串行化执行的标志位。Agent 运行时如果再收到新 prompt，直接拒绝并返回 `INVALID_STATE` 错误。这保证 Agent 不会并发执行，避免状态混乱。

---

## 第二部分：初始化取消事件

```python
self._cancel_event = asyncio.Event()
```

每轮执行前创建新的取消信号。客户端后续发送 `cancel` 消息时，`_handle_cancel()` 会调用 `self._cancel_event.set()`，Agent 的执行循环会感知到并提前退出。

---

## 第三部分：执行 Agent

```python
await run_soul(
    self._soul,
    msg.params.user_input,
    self._stream_wire_messages,
    self._cancel_event,
    self._soul.wire_file if isinstance(self._soul, KimiSoul) else None,
)
```

`run_soul` 是 Agent 的主执行函数，执行一个完整的对话轮次：Agent 思考 → 产出文本（调用 `stream_wire_messages` 流式发送给客户端）→ 如有需要发送工具调用请求 → 等待客户端响应 → 继续执行直到完成。整个过程中 `cancel_event` 随时可以中断。

---

## 第四部分：返回值与异常处理

**正常完成**：

```python
return JSONRPCSuccessResponse(
    id=msg.id,
    result={"status": Statuses.FINISHED},
)
```

**五种异常的处理**：

| 异常 | 响应类型 | 原因 |
| --- | --- | --- |
| `LLMNotSet` | ErrorResponse | 用户未配置大模型 |
| `LLMNotSupported` | ErrorResponse | 指定的大模型不支持 |
| `ChatProviderError` | ErrorResponse | API 调用失败（网络/超时/限流） |
| `MaxStepsReached` | **SuccessResponse** | 达到步数上限，正常停止 |
| `RunCancelled` | **SuccessResponse** | 客户端主动取消，正常停止 |

`MaxStepsReached` 和 `RunCancelled` 返回 `SuccessResponse` 而不是 `ErrorResponse`，因为它们是预期的停止条件，不是系统错误：

```python
except MaxStepsReached as e:
    return JSONRPCSuccessResponse(
        id=msg.id,
        result={"status": Statuses.MAX_STEPS_REACHED, "steps": e.n_steps},
    )

except RunCancelled:
    return JSONRPCSuccessResponse(
        id=msg.id,
        result={"status": Statuses.CANCELLED},
    )
```

---

## 第五部分：finally 清理孤立请求

```python
finally:
    stale_ids = [k for k, v in self._pending_requests.items() if not v.resolved]
    for msg_id in stale_ids:
        request = self._pending_requests.pop(msg_id)
        match request:
            case ApprovalRequest():
                request.resolve("reject")
            case ToolCallRequest():
                request.resolve(ToolError(
                    message="Agent turn ended before tool result was received.",
                    brief="Turn ended",
                ))
            case QuestionRequest():
                request.resolve({})
    self._cancel_event = None
```

Agent 执行过程中可能向客户端发出请求（工具调用审批、问题询问等），这些请求存在 `_pending_requests` 中等待客户端回复。如果 Agent 中途停止（步数超限/取消/异常），这些请求永远等不到回复，会永久挂起。`finally` 块找出所有未解决的请求，按类型给出默认结果，释放等待中的 Future，防止资源泄漏。

清理完成后将 `_cancel_event` 置 `None`，为下一轮做准备。

---

## 完整执行时序

```Plain
T0  客户端发送 prompt {id:"1", user_input:"什么是AI?"}
T1  _handle_prompt 检查 _is_streaming → False，继续
T2  创建 _cancel_event
T3  await run_soul() 开始
T4  Agent 调用大模型，发送 ToolCallRequest 给客户端
    _pending_requests["tool_123"] = Future(pending)
T5  客户端执行工具，发送响应
    _pending_requests["tool_123"].resolve(result)
T6  Agent 使用工具结果继续思考，生成最终答案
T7  run_soul() 正常返回
T8  finally：检查孤立请求（无），清理 _cancel_event
T9  返回 {id:"1", result:{status:"finished"}}
```

---

## 关键设计点

`_is_streaming` 确保串行执行，`_cancel_event` 支持中断，`finally` 保证资源清理，系统错误返回 `ErrorResponse` 而正常停止（超步/取消）返回 `SuccessResponse`——这种区分让客户端能准确判断轮次是失败了还是正常结束了。

---

## 一句总结

`**_handle_prompt**`** 是单轮对话的完整生命周期管理器：并发保护 → 初始化取消事件 → 执行 Agent → 区分系统错误和正常停止 → finally 清理孤立请求**。

---

# `_is_streaming` 与 `_cancel_event` 的状态机

## `_is_streaming` 是一个 @property，不是变量

```python
@property
def _is_streaming(self) -> bool:
    return self._cancel_event is not None
```

它不存储值，每次访问时动态计算：`_cancel_event` 存在则返回 `True`，为 `None` 则返回 `False`。这样两个状态始终同步，无法独立出错，也无法直接修改 `_is_streaming`——只能通过修改 `_cancel_event`。

---

## `_cancel_event` 的生命周期

### 初始状态

```python
self._cancel_event = None
# _is_streaming = False，没有任务运行
```

### 开始运行（`_handle_prompt` 或 `_handle_replay`）

```python
self._cancel_event = asyncio.Event()  # 创建取消事件
# _is_streaming = True，有任务运行
try:
    await run_soul(...)
finally:
    self._cancel_event = None  # 清理
    # _is_streaming = False，任务结束
```

### 客户端发送 cancel（`_handle_cancel`）

```python
if self._cancel_event is not None:
    self._cancel_event.set()  # 触发取消信号
    # _cancel_event 仍不是 None，所以 _is_streaming 仍是 True
    # 但 run_soul() 会检测到 event 被 set，抛出 RunCancelled
    # 然后 finally 块把 _cancel_event 置 None
```

### 服务器关闭（`_shutdown`）

```python
if self._cancel_event is not None:
    self._cancel_event.set()
self._cancel_event = None
```

---

## 完整状态机

```Plain
初始：_cancel_event = None → _is_streaming = False
  ↓
客户端发送 prompt
  ↓
_cancel_event = asyncio.Event() → _is_streaming = True
  ├─ 分支1：正常完成
  │     run_soul() 返回
  │     finally: _cancel_event = None → False
  │
  ├─ 分支2：客户端发送 cancel
  │     _cancel_event.set()（仍不是 None）
  │     run_soul() 检测到 set → 抛出 RunCancelled
  │     finally: _cancel_event = None → False
  │
  └─ 分支3：Agent 异常（MaxStepsReached 等）
        except 处理
        finally: _cancel_event = None → False
```

---

## 防止并发的工作方式

```python
async def _handle_prompt(self, msg):
    if self._is_streaming:  # _cancel_event is not None
        return JSONRPCErrorResponse(
            id=msg.id,
            error=JSONRPCErrorObject(
                code=ErrorCodes.INVALID_STATE,
                message="An agent turn is already in progress",
            ),
        )
    # 通过后，设置 _cancel_event，阻止后续请求进入
    self._cancel_event = asyncio.Event()
    ...
```

实际时序：

```Plain
T0  _cancel_event=None，_is_streaming=False
T1  客户端发 prompt_1 → _cancel_event=Event()，_is_streaming=True
T2  客户端发 prompt_2 → if _is_streaming → 返回 INVALID_STATE 错误
T3  prompt_1 完成 → _cancel_event=None，_is_streaming=False
T4  客户端可以再发 prompt
```

---

## `_cancel_event` 的双重角色

| 状态 | 含义 |
| --- | --- |
| `None` | 无任务运行（`_is_streaming=False`） |
| `Event()`（未 set） | 有任务运行中，尚未收到取消信号 |
| `Event()`（已 set） | 有任务运行中，已收到取消信号，等待 `run_soul()` 退出 |

`_cancel_event` 同时充当两个职责：存在即代表"任务活跃"（驱动 `_is_streaming`），被 set 则代表"请求取消"（驱动 `run_soul()` 中断）。

---

## 一句总结

`**_is_streaming**`** 是通过 **`**_cancel_event is not None**`** 动态计算的属性，**`**_cancel_event**`** 的创建代表任务开始、**`**None**`** 代表任务结束、**`**set()**`** 代表取消请求，一个变量同时承载了"是否运行中"和"是否需要取消"两个语义**。

---

# `_stream_wire_messages()` 详解：Agent 与客户端的实时通信枢纽

## 总体作用

`_stream_wire_messages` 是 Agent 执行期间的**UI 消息循环**：持续监听 Agent 产生的所有 Wire 消息，按类型分流——请求消息转发给客户端并记录待回复，事件消息直接流式推送给客户端。

---

## Wire 双工管道

```python
wire_ui = wire.ui_side(merge=False)
```

`Wire` 是一个双工消息管道，有两个端点：`soul_side`（Agent 端，通过 `wire_send()` 发送消息）和 `ui_side`（UI 端，通过 `receive()` 接收消息）。`merge=False` 表示不合并消息类型，`receive()` 返回原始消息对象，便于后续 `match` 分支。

---

## 主循环

```python
async def _stream_wire_messages(self, wire: Wire) -> None:
    wire_ui = wire.ui_side(merge=False)
    while True:
        msg = await wire_ui.receive()
        match msg:
            case ApprovalRequest():
                await self._request_approval(msg)
            case ToolCallRequest():
                await self._request_external_tool(msg)
            case QuestionRequest():
                await self._request_question(msg)
            case _:
                await self._send_msg(JSONRPCEventMessage(method="event", params=msg))
```

无限循环持续接收 Agent 产生的消息。循环结束时机：`run_soul` 完成后调用 `wire.shutdown()`，`receive()` 会感知到关闭信号并退出。

---

## 四个分支

### 请求消息（需要客户端回复）

三种请求类型的处理逻辑相同：

```python
async def _request_approval(self, request: ApprovalRequest) -> None:
    msg_id = request.id
    self._pending_requests[msg_id] = request   # 记录，等待回复
    await self._send_msg(JSONRPCRequestMessage(
        id=msg_id,
        params=request
    ))
    # 不在这里 await，继续监听下一条消息
    # 客户端回复后由 _handle_response() 解决
```

发送给客户端的格式：

```json
{"jsonrpc":"2.0","method":"request","id":"approval_123","params":{"type":"approval","action":"delete_file",...}}
{"jsonrpc":"2.0","method":"request","id":"tool_456","params":{"type":"tool_call","tool_name":"calculator","arguments":{...}}}
{"jsonrpc":"2.0","method":"request","id":"question_789","params":{"type":"question","question":"确认吗？"}}
```

### 事件消息（单向推送，不需要回复）

```python
case _:
    await self._send_msg(JSONRPCEventMessage(method="event", params=msg))
```

涵盖 `TextPart`、`ThinkingPart`、`ToolCallPart`、`ErrorPart` 等所有非请求消息，统一用 `method="event"` 推送给客户端实时显示。

---

## 完整消息流

```Plain
Agent（soul_task）
  ↓ wire_send(msg)
Wire 管道
  ↓ wire_ui.receive()
_stream_wire_messages（ui_task，与 soul_task 并发）
  ├─ ApprovalRequest → _pending_requests 记录 + 发给客户端
  ├─ ToolCallRequest → _pending_requests 记录 + 发给客户端
  ├─ QuestionRequest → _pending_requests 记录 + 发给客户端
  └─ 其他（Text/Thinking/ToolResult 等）→ event 推送给客户端

客户端回复请求
  ↓
_handle_response()
  ↓
_pending_requests[id].resolve(result)
  ↓
Agent 继续执行
```

---

## 与 `run_soul` 的并发关系

```python
async def run_soul(...):
    ui_task = asyncio.create_task(
        ui_loop_fn(wire)    # ← _stream_wire_messages
    )
    soul_task = asyncio.create_task(
        soul.run(user_input)  # ← Agent 执行
    )
    # 两个任务并发运行
    ...
    finally:
        wire.shutdown()   # 关闭管道
        await wire.join() # 等待 ui_task 退出
```

```Plain
时间轴：

soul_task：思考 → 产生文本 → 调用工具 → 等待结果 → 继续
                    ↓              ↓
ui_task：  ...  处理消息 ...  处理消息 ...（持续监听 wire）
```

`soul_task` 和 `ui_task` 并发运行：Agent 产生消息，`ui_task` 同步处理并转发，实现了实时流式通信。

---

## 实际执行示例

```Plain
Step1  Agent: wire_send(TextPart("正在查询数据库..."))
       ui_task 接收 → method="event" 推送给客户端

Step2  Agent: wire_send(ToolCallRequest(tool_name="query_db"))
       ui_task 接收 → 记录到 _pending_requests["tool_xxx"]
                   → method="request" 发给客户端

Step3  客户端执行工具，发回响应 {id:"tool_xxx", result:{...}}
       _handle_response() → _pending_requests["tool_xxx"].resolve()
       Agent 从等待中恢复，继续执行

Step4  Agent: wire_send(TextPart("完成！结果是..."))
       ui_task 接收 → method="event" 推送给客户端

Step5  run_soul() 完成 → wire.shutdown() → ui_task 退出
```

---

## 一句总结

`**_stream_wire_messages**`** 是 Agent 和客户端之间的实时通信枢纽：并发运行于 **`**run_soul**`** 整个执行期间，把 Agent 产生的请求消息转发给客户端并追踪待回复，把事件消息实时流式推送给客户端，驱动双向异步交互**。

---

# `_pending_requests` 完整生命周期：从写入到 Agent 被唤醒

## 设计模式：异步 Future

整个机制基于 `asyncio.Future`：请求对象内部持有一个 `Future`，Agent 通过 `await request.wait()` 阻塞等待；客户端回复后，服务器调用 `request.resolve(result)`，触发 `future.set_result(result)`，Agent 的 `await` 立即返回。

---

## 第1阶段：请求产生与记录

Agent 执行到需要外部输入时，通过 `wire_send()` 发出请求对象，然后 `await wire_request.wait()` 阻塞：

```python
# Agent 端（soul/kimisoul.py）
wire_send(ApprovalRequest(id="approval_123", action="delete_file", ...))
resp = await wire_request.wait()  # ← 阻塞，等待 Future 有结果
```

`_stream_wire_messages` 接收到请求后记录并转发：

```python
# 服务器端（wire/server.py）
async def _request_approval(self, request: ApprovalRequest) -> None:
    self._pending_requests[request.id] = request   # 写入字典
    await self._send_msg(JSONRPCRequestMessage(     # 发给客户端
        id=request.id,
        params=request,
    ))
    # 不阻塞，继续监听下一条 Wire 消息
```

此时 Agent 被挂起，`_stream_wire_messages` 继续运行处理后续消息。

---

## 第2阶段：客户端回复

客户端收到请求后展示 UI，用户操作后发送 JSON-RPC 响应：

```json
{"jsonrpc":"2.0","id":"approval_123","result":{"request_id":"approval_123","response":"approve"}}
```

---

## 第3阶段：服务器处理响应

`_read_loop` 接收到响应，检测到 `is_response()=True`，创建任务调用 `_handle_response()`：

```python
async def _handle_response(
    self, msg: JSONRPCSuccessResponse | JSONRPCErrorResponse
) -> None:
    request = self._pending_requests.pop(msg.id, None)  # 取出请求对象
    if request is None:
        logger.error("No pending request for response id={id}", id=msg.id)
        return

    match request:
        case ApprovalRequest():
            result = ApprovalResponse.model_validate(msg.result)
            request.resolve(result.response)  # ← 关键：设置 Future 结果

        case ToolCallRequest():
            result = ToolReturnValue.model_validate(msg.result)
            request.resolve(result)

        case QuestionRequest():
            request.resolve(msg.result or {})
```

---

## 第4阶段：Future 被设置，Agent 被唤醒

`request.resolve()` 内部调用 `future.set_result()`：

```python
# wire/types.py（ApprovalRequest 类）
def resolve(self, response: ApprovalResponse.Kind) -> None:
    future = self._get_future()
    if not future.done():
        future.set_result(response)  # ← 唤醒等待的 await
```

Agent 端的 `await wire_request.wait()` 立即返回，Agent 继续执行：

```python
resp = await wire_request.wait()  # ← 现在返回了！
self._approval.resolve_request(request.id, resp)
# Agent 继续执行后续逻辑
```

---

## 完整时序图

```Plain
T1  Agent: wire_send(ApprovalRequest) + await wire_request.wait()（阻塞）
T2  ui_task: _stream_wire_messages 接收 → _pending_requests["approval_123"] = request
T3  ui_task: send_msg(JSONRPCRequestMessage) → 发给客户端
T4  客户端展示 UI，用户点击"批准"
T5  客户端: 发送 {"id":"approval_123","result":{"response":"approve"}}
T6  _read_loop: 接收 → is_response()=True → create_task(_dispatch_msg)
T7  _handle_response: _pending_requests.pop("approval_123") → request
T8  request.resolve("approve") → future.set_result("approve")
T9  Agent: await 返回，resp = "approve"，继续执行
```

---

## 三种请求的对比

| 请求类型 | `resolve()` 时的值 | Agent 等待方式 |
| --- | --- | --- |
| `ApprovalRequest` | `"approve"` / `"reject"` | `await wire_request.wait()` |
| `ToolCallRequest` | `ToolReturnValue` | `await external_tool_call.wait()` |
| `QuestionRequest` | `dict[str, str]` | `await question_request.wait()` |

三种请求结构相同，都依赖内部 `Future`，`resolve()` + `wait()` 配对工作。

---

## `_pending_requests` 生命周期总结

```Plain
写入：_request_approval / _request_external_tool / _request_question
      _pending_requests[id] = request_object

存活：等待客户端响应期间

取出：_handle_response() 中 _pending_requests.pop(id)

唤醒：request_object.resolve(result) → future.set_result(result)
      → Agent 的 await 立即返回

清理（异常路径）：_handle_prompt finally 块
      未解决的请求强制 resolve（reject/error/空）
```

---

## 一句总结

`**_pending_requests**`** 是一个以请求 id 为键、请求对象（内含 Future）为值的字典；客户端回复到达时，**`**_handle_response**`** 从字典中取出对象并调用 **`**resolve()**`**，触发 **`**future.set_result()**`**，让阻塞等待的 Agent 立即恢复执行**。

---

# Wire 双工通信：BroadcastQueue 与发布-订阅机制

## 核心架构

`Wire` 内部使用 `BroadcastQueue`（广播队列），实现发布-订阅模式：一个发送者（`soul_side`），多个订阅者（UI Loop、WireRecorder 等），所有订阅者都能收到所有消息。

```python
class Wire:
    def __init__(self):
        self._raw_queue = BroadcastQueue()     # 广播队列
        self._soul_side = WireSoulSide(self._raw_queue, ...)

    def ui_side(self, *, merge: bool) -> WireUISide:
        return WireUISide(self._raw_queue.subscribe())  # 创建订阅
```

---

## BroadcastQueue 的实现

```python
class BroadcastQueue[T]:
    def __init__(self):
        self._queues: set[Queue[T]] = set()  # 所有订阅者的队列集合

    def publish_nowait(self, item: T) -> None:
        for queue in self._queues:       # 遍历所有订阅者
            queue.put_nowait(item)       # 复制一份放入每个订阅者的队列

    def subscribe(self) -> Queue[T]:
        queue: Queue[T] = Queue()
        self._queues.add(queue)          # 加入订阅者集合
        return queue                     # 返回专属队列
```

每次 `subscribe()` 创建一个新的 `Queue`，加入 `_queues` 集合。`publish_nowait` 把消息复制给每个订阅者。

---

## 消息从 Agent 到 WireServer 的完整路径

### 第1步：Agent 发送消息

```python
# soul/__init__.py
wire_send(ApprovalRequest(...))
# → wire.soul_side.send(msg)
```

### 第2步：soul_side 发布到广播队列

```python
# wire/__init__.py (WireSoulSide)
def send(self, msg: WireMessage) -> None:
    self._raw_queue.publish_nowait(msg)  # 发布给所有订阅者
```

### 第3步：广播队列复制给所有订阅者

```python
# broadcast.py
def publish_nowait(self, item: T) -> None:
    for queue in self._queues:    # 如有3个订阅者
        queue.put_nowait(item)    # 消息被复制3份
```

### 第4步：UI Loop 从自己的队列接收

```python
# wire/server.py (_stream_wire_messages)
wire_ui = wire.ui_side(merge=False)  # 创建订阅，加入 _queues
while True:
    msg = await wire_ui.receive()    # 从自己的队列取消息
    # msg = ApprovalRequest(...)  ← 收到了！
```

---

## 订阅创建与消息流时序

```Plain
T0  run_soul() 启动
    wire = Wire()
    _raw_queue._queues = {}（无订阅者）

T1  _stream_wire_messages 开始
    wire_ui = wire.ui_side(merge=False)
    → _raw_queue.subscribe() → queue_A
    → _raw_queue._queues = {queue_A}
    await wire_ui.receive()（等待消息）

T2  Agent 执行：wire_send(ApprovalRequest(...))
    soul_side.send(msg)
    → publish_nowait(msg)
    → queue_A.put_nowait(msg)

T3  _stream_wire_messages 唤醒
    msg = ApprovalRequest(...)（收到）
    → 处理：记录到 _pending_requests，发给客户端
```

---

## 多订阅者场景

`BroadcastQueue` 支持多个订阅者同时接收同一条消息：

```Plain
Agent: wire_send(TextPart("正在处理..."))
         ↓
_raw_queue.publish_nowait(TextPart)
         ↓
  ┌──────┴──────────┐
  ↓                 ↓
queue_A          queue_B
（UI Loop）       （WireRecorder）
  ↓                 ↓
显示给客户端     写入文件记录
```

Agent 不需要知道有几个订阅者，只管 `wire_send()`。新增订阅者无需修改发送方，直接调用 `wire.ui_side()` 即可。

---

## 为什么用发布-订阅

直接通信（点对点）要求发送方知道接收方；发布-订阅解耦了两端：Agent 只管发送，多个消费者（UI Loop、记录器、监控等）各自独立订阅，互不影响。

---

## 一句总结

`**Wire**`** 通过 **`**BroadcastQueue**`** 实现发布-订阅：Agent 调用 **`**soul_side.send()**`** 发布消息，**`**BroadcastQueue.publish_nowait()**`** 把消息复制放入每个订阅者的独立 Queue，**`**_stream_wire_messages**`** 通过 **`**wire.ui_side().receive()**`** 订阅并接收所有消息**。

---

# ToolCallRequest 与 QuestionRequest 的双向传输

## ToolCallRequest 完整流程

### Soul 端：WireExternalTool.__call__()

```python
# soul/toolset.py
class WireExternalTool(CallableTool):
    async def __call__(self, *args, **kwargs) -> ToolReturnValue:
        tool_call = get_current_tool_call_or_none()
        wire = get_wire_or_none()

        # 创建请求（内部含 asyncio.Future）
        external_tool_call = ToolCallRequest.from_tool_call(tool_call)

        # 发送给所有 Wire 订阅者
        wire.soul_side.send(external_tool_call)

        # Agent 阻塞等待响应，UI 循环不受影响
        return await external_tool_call.wait()
```

调用链：`LLM 决定调用工具 → toolset.handle(tool_call) → WireExternalTool.__call__ → wire_send + await wait()`

### WireServer 端：接收、记录、发给客户端

```python
# wire/server.py
async def _request_external_tool(self, request: ToolCallRequest) -> None:
    self._pending_requests[request.id] = request  # 记录
    await self._send_msg(JSONRPCRequestMessage(id=request.id, params=request))
```

客户端收到请求执行工具，回复：

```json
{"jsonrpc":"2.0","id":"tool_req_123","result":{"tool_call_id":"tool_req_123","return_value":{"is_error":false,"output":"file content..."}}}
```

### _handle_response 唤醒 Agent

```python
case ToolCallRequest():
    tool_result = ToolResult.model_validate(msg.result)
    request.resolve(tool_result.return_value)  # future.set_result()
    # → await external_tool_call.wait() 立即返回
```

---

## QuestionRequest 完整流程

### Soul 端：AskUserQuestion.__call__()

```python
# tools/ask_user/__init__.py
class AskUserQuestion(CallableTool2[Params]):
    async def __call__(self, params: Params) -> ToolReturnValue:
        wire = get_wire_or_none()
        tool_call = get_current_tool_call_or_none()

        request = QuestionRequest(
            id=str(uuid4()),
            tool_call_id=tool_call.id,
            questions=[QuestionItem(question=q.question, options=[...]) for q in params.questions],
        )

        wire_send(request)              # 发送
        answers = await request.wait() # 阻塞等待用户回答

        if not answers:
            return ToolReturnValue(output='{"answers":{},"note":"User dismissed"}', ...)
        return ToolReturnValue(output=json.dumps({"answers": answers}), ...)
```

### WireServer 端：额外的客户端能力检查

```python
async def _request_question(self, request: QuestionRequest) -> None:
    if not self._client_supports_question:       # 客户端不支持问题 UI
        request.set_exception(QuestionNotSupported())
        return
    self._pending_requests[request.id] = request
    await self._send_msg(JSONRPCRequestMessage(id=request.id, params=request))
```

客户端展示问题 UI，用户选择后回复：

```json
{"jsonrpc":"2.0","id":"question_abc","result":{"request_id":"question_abc","answers":{"要保存文件吗？":"保存"}}}
```

### _handle_response 唤醒 Agent

```python
case QuestionRequest():
    result = QuestionResponse.model_validate(msg.result)
    request.resolve(result.answers)  # future.set_result(answers)
    # → await request.wait() 立即返回，answers = {"要保存文件吗？": "保存"}
```

---

## 完整时序对比

```Plain
ToolCallRequest：
T1  WireExternalTool.__call__ → ToolCallRequest + await wait()（阻塞）
T2  _stream_wire_messages 接收 → _pending_requests 记录 → 发给客户端
T3  客户端执行工具，发回结果
T4  _handle_response → request.resolve(result) → await 返回
T5  Agent 得到工具结果，继续执行

QuestionRequest：
T1  AskUserQuestion.__call__ → QuestionRequest + await wait()（阻塞）
T2  _stream_wire_messages 接收 → 检查客户端支持 → 发给客户端
T3  客户端展示问题 UI，用户作答，发回答案
T4  _handle_response → request.resolve(answers) → await 返回
T5  Agent 得到答案，格式化后返回工具结果
```

---

## 三种请求的完整对比

| 方面 | ApprovalRequest | ToolCallRequest | QuestionRequest |
| --- | --- | --- | --- |
| 创建位置 | approval 机制 | `WireExternalTool.__call__` | `AskUserQuestion.__call__` |
| `resolve()` 值 | `"approve"/"reject"` | `ToolReturnValue` | `dict[str, str]` |
| 额外检查 | 无 | 无 | 客户端支持能力 |
| 异常情况 | finally 中 reject | finally 中 ToolError | `QuestionNotSupported` |

三种请求结构相同：创建含 Future 的请求对象 → `wire_send` → `_pending_requests` 记录 → 发给客户端 → 客户端响应 → `resolve()` 设置 Future → Agent `await` 返回。

---

## 一句总结

**ToolCallRequest 和 QuestionRequest 与 ApprovalRequest 遵循完全相同的异步 Future 模式：Agent 端创建含 Future 的请求对象并 **`**await**`** 阻塞，WireServer 端记录、转发、接收响应后调用 **`**resolve()**`**，触发 Future 完成，Agent 立即恢复执行**。

---

# WireExternalTool 的动态注册机制

## 答案：WireExternalTool 不在 agent.yaml 中，是动态注册的

静态工具在 agent.yaml 中配置，Agent 启动时加载。`WireExternalTool` 不同——它在**客户端连接时**通过 `initialize` 消息动态注册。

---

## 完整注册流程

### 第1步：客户端发送 initialize 消息

```json
{
  "jsonrpc": "2.0",
  "method": "initialize",
  "id": "init_1",
  "params": {
    "protocol_version": "1.0",
    "client": {"name": "kimi-web-client", "version": "1.0"},
    "external_tools": [
      {
        "name": "search_api",
        "description": "Search external API",
        "parameters": {"type":"object","properties":{"query":{"type":"string"}}}
      }
    ]
  }
}
```

### 第2步：_handle_initialize 遍历并注册

```python
# wire/server.py
async def _handle_initialize(self, msg: JSONRPCInitializeMessage):
    toolset = self._soul.agent.toolset  # 获取 Agent 的工具集

    accepted, rejected = [], []

    for tool in (msg.params.external_tools or []):
        existing = toolset.find(tool.name)
        if existing is not None and not isinstance(existing, WireExternalTool):
            rejected.append({"name": tool.name, "reason": "conflicts with builtin tool"})
            continue

        ok, reason = toolset.register_external_tool(
            tool.name, tool.description, tool.parameters
        )
        if ok:
            accepted.append(tool.name)
        else:
            rejected.append({"name": tool.name, "reason": reason or "invalid schema"})

    return JSONRPCSuccessResponse(
        id=msg.id,
        result={"external_tools": {"accepted": accepted, "rejected": rejected}},
    )
```

### 第3步：register_external_tool 创建实例并加入 toolset

```python
# soul/toolset.py
def register_external_tool(self, name, description, parameters) -> tuple[bool, str | None]:
    if name in self._tool_dict:
        existing = self._tool_dict[name]
        if not isinstance(existing, WireExternalTool):
            return False, "tool name conflicts with existing tool"

    try:
        tool = WireExternalTool(
            name=name,
            description=description,
            parameters=parameters,
        )
    except Exception as e:
        return False, str(e)

    self.add(tool)                     # _tool_dict[name] = tool
    return True, None
```

---

## 完整时序

```Plain
T0  Agent 启动，agent.yaml 中的工具加载到 toolset
    _tool_dict = {"Shell": ..., "ReadFile": ..., "Task": ..., ...}

T1  客户端建立连接，发送 initialize 消息（含 external_tools）

T2  _handle_initialize 处理
    register_external_tool("search_api", ...)
    → WireExternalTool(name="search_api", ...) 创建
    → _tool_dict["search_api"] = WireExternalTool(...)

T3  返回 {accepted: ["search_api"], rejected: []}

T4  Agent 执行时，LLM 决定调用 "search_api"
    toolset.handle(tool_call)
    → WireExternalTool.__call__()
    → wire_send(ToolCallRequest) + await wait()

T5  WireServer 转发给客户端，客户端执行工具，回复结果
    → request.resolve(result) → Agent 继续
```

---

## 静态工具 vs 动态工具对比

| 方面 | 静态工具（agent.yaml） | 动态工具（WireExternalTool） |
| --- | --- | --- |
| 注册时机 | Agent 启动时 | 客户端连接时（initialize 消息） |
| 配置方式 | YAML 文件 | JSON-RPC initialize 消息 |
| 执行位置 | Agent 进程内 | 客户端侧（WireServer 转发） |
| 是否可热更新 | 否 | 是（每次连接可带不同工具） |

---

## 为什么这样设计

**灵活性**：不同客户端可以提供不同工具，无需修改 Agent 配置。**安全性**：Agent 只能调用客户端明确提供的工具，客户端控制权限。**多客户端支持**：浏览器客户端可以提供 `search` 工具，CLI 客户端提供不同工具，每次连接独立。**动态扩展**：无需重启 Agent，客户端连接时动态注册，支持热更新。

---

## 一句总结

`**WireExternalTool**`** 不在 agent.yaml 中，而是在客户端 **`**initialize**`** 消息的 **`**external_tools**`** 字段里声明，WireServer 的 **`**_handle_initialize**`** 调用 **`**toolset.register_external_tool()**`** 动态创建实例并加入工具集，让 Agent 在运行时能像调用内置工具一样调用客户端提供的外部工具**。

---

# WireExternalTool 的代理模式设计

## 核心认识：所有外部工具 __call__ 逻辑完全相同

无论工具名叫 `search_api`、`database_query` 还是 `call_service`，它们的 `__call__` 都做同一件事：获取工具调用上下文 → 创建 `ToolCallRequest` → `wire_send` 发给客户端 → `await request.wait()` 等待响应。工具名字只用于标识和路由，不影响执行逻辑。

---

## 代理模式（Proxy Pattern）

`WireExternalTool` 是一个代理/转发器，它本身不执行任何实际工作，只负责把请求转发给客户端：

```Plain
Agent 调用工具
  ↓
LLM 决定调用 "search_api"（以为是本地工具）
  ↓
toolset.handle(tool_call)
  ↓
找到 WireExternalTool("search_api")
  ↓
__call__()：不执行实际工作，只转发请求给客户端
  ↓
等待客户端执行并返回结果
  ↓
Agent 得到结果，继续执行（不知道工具是本地的还是远程的）
```

---

## 本地工具 vs 外部工具执行对比

```Plain
本地工具（Shell）                   外部工具（search_api）
Shell.__call__()                    WireExternalTool.__call__()
  ├─ 执行 shell 命令                  ├─ 获取工具调用上下文
  ├─ 与操作系统交互                   ├─ 创建 ToolCallRequest
  ├─ 获取命令输出                     ├─ wire_send(request)
  └─ 返回输出结果                     ├─ await request.wait()（等客户端）
                                      └─ 返回客户端的结果

同步、快速、本地执行                  异步、可能较慢、远程执行
```

对 Agent 而言，两者接口完全相同，无感知区别。

---

## 为什么不为每个工具写专用类（错误做法）

```python
# ❌ 错误：代码重复
class SearchAPITool(CallableTool):
    async def __call__(self, ...):
        tool_call = get_current_tool_call_or_none()
        request = ToolCallRequest.from_tool_call(tool_call)
        wire_send(request)
        return await request.wait()

class DatabaseQueryTool(CallableTool):
    async def __call__(self, ...):
        tool_call = get_current_tool_call_or_none()  # 复制粘贴
        request = ToolCallRequest.from_tool_call(tool_call)  # 复制粘贴
        wire_send(request)
        return await request.wait()  # 复制粘贴
```

问题：代码重复、难以维护、不能动态添加。

```python
# ✅ 正确：通用代理类
class WireExternalTool(CallableTool):
    async def __call__(self, ...):
        tool_call = get_current_tool_call_or_none()
        request = ToolCallRequest.from_tool_call(tool_call)
        wire_send(request)
        return await request.wait()

# 任意创建工具，共享同一套逻辑
tool1 = WireExternalTool(name="search_api", ...)
tool2 = WireExternalTool(name="database_query", ...)
tool3 = WireExternalTool(name="call_service", ...)
```

---

## toolset 全貌

```python
toolset._tool_dict = {
    # 本地工具（固定，启动时加载）
    "Shell":     Shell(...),
    "ReadFile":  ReadFile(...),
    "WriteFile": WriteFile(...),
    "Task":      Task(...),
    # ...

    # 外部工具（动态，连接时注册）
    "search_api":     WireExternalTool(name="search_api", ...),
    "database_query": WireExternalTool(name="database_query", ...),
    "call_service":   WireExternalTool(name="call_service", ...),
}
```

`toolset.handle(tool_call)` 统一处理所有工具，找到实例调用 `__call__`，Agent 不需要区分本地还是外部。

---

## 设计优势

代码复用（一个类处理所有外部工具）、易于扩展（添加新工具只需一行 `register_external_tool`）、透明性（Agent 不知道工具来源）、一致性（所有工具使用相同的 Wire 协议）、安全性（所有请求都经过 WireServer 可审计）。

这是代理模式（Proxy）+ 工厂模式（Factory）的典型组合应用。

---

## 一句总结

`**WireExternalTool**`** 是一个通用代理类：无论名字是什么，**`**__call__**`** 都执行相同的"转发→等待→返回"逻辑，工具名只用于路由。这让所有外部工具共享一套代码，客户端通过 **`**initialize**`** 消息动态注册任意数量的外部工具，无需修改 Agent 代码**。

---

# 大模型如何获得外部工具的参数信息

## 答案：通过 initialize 消息传入，存储在对象中，由 kosong 框架提取

大模型不通过 `.md` 文件获得外部工具的参数，而是通过客户端在 `initialize` 消息里直接传递的 JSON Schema，路径是：`initialize` → `WireExternalTool.parameters` → `toolset.tools` → kosong 框架 → LLM 请求。

---

## 参数信息的完整流向

### 第1步：客户端在 initialize 消息中携带参数

```json
{
  "external_tools": [{
    "name": "search_api",
    "description": "Search external API",
    "parameters": {
      "type": "object",
      "properties": {
        "query": {"type": "string", "description": "What to search for"},
        "max_results": {"type": "integer"},
        "language": {"type": "string", "enum": ["en", "zh"]}
      },
      "required": ["query"]
    }
  }]
}
```

### 第2步：parameters 保存在 WireExternalTool 对象中

```python
# soul/toolset.py
class WireExternalTool(CallableTool):
    def __init__(self, *, name, description, parameters):
        super().__init__(
            name=name,
            description=description,
            parameters=parameters,   # ← 传给父类，保存在对象属性中
        )
```

之后 `toolset._tool_dict["search_api"] = WireExternalTool(..., parameters={...})`。

### 第3步：整个 toolset 传入 LLM 框架

```python
# soul/kimisoul.py
await kosong.step(
    chat_provider,
    self._agent.system_prompt,
    self._agent.toolset,   # ← 整个 toolset 传入
    self._context.history,
    ...
)
```

### 第4步：kosong 通过 toolset.tools 提取所有工具

```python
# soul/toolset.py
@property
def tools(self) -> list[Tool]:
    return [
        tool.base for tool in self._tool_dict.values()
        if tool.name not in self._hidden_tools
    ]
```

kosong 框架遍历所有工具，取出 `name`、`description`、`parameters` 构建 LLM 请求：

```json
{
  "tools": [{
    "type": "function",
    "function": {
      "name": "search_api",
      "description": "Search external API",
      "parameters": {
        "type": "object",
        "properties": {
          "query": {"type": "string", "description": "What to search for"},
          "max_results": {"type": "integer"},
          "language": {"type": "string", "enum": ["en", "zh"]}
        },
        "required": ["query"]
      }
    }
  }]
}
```

### 第5步：大模型根据 schema 生成工具调用

```json
{
  "name": "search_api",
  "arguments": {"query": "python tutorial", "max_results": 5, "language": "en"}
}
```

---

## 完整数据流

```Plain
客户端 initialize 消息（含 parameters）
  ↓
WireServer._handle_initialize()
  ↓
toolset.register_external_tool(name, description, parameters)
  ↓
WireExternalTool(parameters={...}) 创建，存入 toolset._tool_dict
  ↓
Agent 执行：kosong.step(..., toolset, ...)
  ↓
kosong 调用 toolset.tools，提取所有工具的 name/description/parameters
  ↓
构建 LLM 请求，tools 字段包含完整 JSON Schema
  ↓
大模型理解参数 schema，生成工具调用（含参数值）
  ↓
toolset.handle(tool_call) → WireExternalTool.__call__() → 转发给客户端
```

---

## 关键洞察

参数信息全程在代码对象中流转，没有 `.md` 文件参与。客户端是参数 schema 的来源，通过 `initialize` 消息一次性传入；`WireExternalTool` 对象负责保存；`toolset.tools` 是暴露给 LLM 框架的接口。这比静态文件更灵活——不同客户端可以在每次连接时提供不同的参数 schema，无需修改任何代码。

---

## 一句总结

**大模型通过 **`**initialize**`** 消息中的 JSON Schema 获得外部工具参数：schema 保存在 **`**WireExternalTool.parameters**`** 中，Agent 执行时 kosong 框架从 **`**toolset.tools**`** 提取并构建 LLM 请求，大模型据此生成符合 schema 的工具调用参数**。

---

# Skill 与 Tool 的不同策略：如何注入和决策

## 核心区别

Skill 是**知识和指导**，通过系统提示传递，大模型主动阅读后决策；Tool 是**可执行功能**，通过 JSON Schema 传递，大模型直接调用。

---

## Skill 的注入流程

### 发现 Skill 并格式化

```python
# soul/agent.py
skills = await discover_skills_from_roots(skills_roots)

skills_formatted = "\n".join(
    f"- {skill.name}\n"
    f"  - Path: {skill.skill_md_file}\n"
    f"  - Description: {skill.description}"
    for skill in skills
)
# 生成格式：
# - codex-worker
#   - Path: /path/.../codex-worker/SKILL.md
#   - Description: Spawn and manage multiple Codex CLI agents...
# - gen-changelog
#   - Path: /path/.../gen-changelog/SKILL.md
#   - Description: Generate changelog entries...
```

### 注入到系统提示（${KIMI_SKILLS}）

```markdown
## Available skills

- codex-worker
  - Path: /Users/thosor/.../codex-worker/SKILL.md
  - Description: Spawn and manage multiple Codex CLI agents via tmux...
- gen-changelog
  - Path: /Users/thosor/.../gen-changelog/SKILL.md
  - Description: Generate changelog entries for code changes.

## How to use skills

Identify the skills that are likely to be useful for the tasks you are currently
working on, read the `SKILL.md` file for detailed instructions.
Only read skill details when needed to conserve the context window.
```

大模型在系统提示中看到 Skill 的名字、路径和描述，**需要时主动读取 SKILL.md 获取详细指导**。

---

## 大模型的决策流程

### 调用 Skill（通过 /skill:name 命令）

```Plain
用户：我想并行处理多个任务

大模型阅读系统提示
  → 看到 codex-worker：描述提到"parallel agents"
  → 需要更多细节
  → 主动读取 /skill:codex-worker
    → Agent 执行：读取 SKILL.md，附加到消息
  → 大模型获得详细的使用指导和例子
  → 基于 SKILL.md 制定执行方案
  → 调用相关 Tool 完成工作
```

### 调用 Tool（直接工具调用）

```Plain
大模型通过 toolset.tools（kosong 框架）看到工具列表
  → {"name": "Shell", "parameters": {"command": {"type": "string"}}}
  → 根据 JSON Schema 构建工具调用
  → {"name": "Shell", "arguments": {"command": "ls"}}
  → Agent 执行，返回结果
  → 大模型继续推理
```

---

## 对比：两套机制

| 方面 | Skill | Tool |
| --- | --- | --- |
| 传递方式 | 注入系统提示（名字+描述） | JSON Schema（toolset.tools） |
| 内容获取 | 主动读取 SKILL.md | 直接从 Schema 获取参数规范 |
| 决策时机 | 大模型主动判断是否需要 | 大模型决定哪个工具最合适 |
| 粒度 | 高级策略、工作流、最佳实践 | 原子操作、明确的输入输出 |
| 调用方式 | `/skill:name` 命令 | 结构化工具调用 |

---

## Tool 的 .md 文件给谁看

Tool 目录下也有 `.md` 文件（如 `shell.md`、`description.md`），但这些是给**人类**看的文档说明，大模型通过 JSON Schema 已经知道工具的参数规范，不需要读这些 `.md` 文件。

---

## 三层架构

```Plain
战略层（Skill）
  SKILL.md 提供高级策略、工作流、最佳实践
  大模型通过阅读决策"应该怎么做"
      ↓
协调层（Agent）
  通过 /skill:name 命令执行 Skill
  读取 SKILL.md，附加到对话
      ↓
执行层（Tool）
  Shell、ReadFile、WriteFile 等原子操作
  大模型通过 JSON Schema 直接调用
  实际执行工作
```

---

## 一句总结

**Skill 通过 **`**${KIMI_SKILLS}**`** 注入系统提示，大模型看到描述后主动读取 SKILL.md 获得策略指导；Tool 通过 JSON Schema 直接暴露给 LLM 框架，大模型无需额外步骤即可调用。两者构成战略（Skill）+ 执行（Tool）的两层设计**。

---

# Tool Call 审批机制：YOLO、自动批准与手动批准

## 核心认识：并非每次 tool call 都发 ToolCallRequest

Kimi CLI 实现了三层审批决策，只有最后一层才需要通过 Wire 向客户端发送请求：

```
Tool 执行
  ↓
1️⃣ YOLO 模式？  → YES → 自动批准，继续执行
  ↓ NO
2️⃣ action 在自动批准列表？ → YES → 自动批准，继续执行
  ↓ NO
3️⃣ 发送 ApprovalRequest → Wire → 客户端弹窗 → 等待用户回复
```

---

## 第1层：YOLO 模式

用户执行 `/yolo` 或配置 `default_yolo: true` 启用，所有工具调用自动批准：

```python
# soul/approval.py
if self._state.yolo:
    return True  # 立即返回，不发任何请求
```

---

## 第2层：自动批准列表

用户可以在第一次看到弹窗时选择 `"approve_for_session"`，将该 action 加入自动批准集合：

```python
# soul/approval.py
match response:
    case "approve":
        future.set_result(True)
    case "approve_for_session":
        self._state.auto_approve_actions.add(request.action)   # 记录
        self._state.notify_change()
        future.set_result(True)
    case "reject":
        future.set_result(False)
```

之后同类操作（如 `"run command"`）在整个 session 中都自动批准：

```python
if action in self._state.auto_approve_actions:
    return True  # 自动批准，不发任何请求
```

---

## 第3层：手动批准（发送 ApprovalRequest）

前两层都不满足时，创建 `Request` 对象放入队列，阻塞等待用户回复：

```python
# soul/approval.py
request = Request(
    id=str(uuid.uuid4()),
    tool_call_id=tool_call.id,
    sender=sender,
    action=action,
    description=description,
    display=display or [],
)
approved_future = asyncio.Future[bool]()
self._request_queue.put_nowait(request)
self._requests[request.id] = (request, approved_future)
return await approved_future   # 阻塞等待用户回复
```

---

## Soul 的审批转发后台任务

`kimisoul.py` 的 `_agent_loop()` 中有一个后台任务 `_pipe_approval_to_wire()`，负责把 Soul 内部的审批请求桥接到 Wire：

```python
# soul/kimisoul.py
async def _pipe_approval_to_wire():
    while True:
        request = await self._approval.fetch_request()   # 从队列取出
        wire_request = ApprovalRequest(
            id=request.id,
            action=request.action,
            description=request.description,
            sender=request.sender,
            tool_call_id=request.tool_call_id,
            display=request.display,
        )
        wire_send(wire_request)            # 发给客户端
        resp = await wire_request.wait()   # 等待客户端回复
        self._approval.resolve_request(request.id, resp)   # 唤醒工具
        wire_send(ApprovalResponse(request_id=request.id, response=resp))
```

这里 Soul 的 `Approval.Request` 和 Wire 的 `ApprovalRequest` 是**两个不同的对象**，后台任务负责在两者之间桥接。

---

## Shell 工具的完整调用链

```python
# Shell.__call__()
async def __call__(self, params: Params) -> ToolReturnValue:
    if not await self._approval.request(
        sender="Shell",
        action="run command",
        description=f"Run command `{params.command}`",
        display=[ShellDisplayBlock(language="bash", command=params.command)],
    ):
        return ToolRejectedError()   # 用户拒绝
    # 执行命令
    exitcode = await self._run_shell_command(...)
    return builder.ok() if exitcode == 0 else builder.error()
```

调用链：`LLM tool call → KimiToolset.handle() → Shell.__call__() → approval.request() → 三层判断`

---

## WireExternalTool 与 Approval 的区别

| 方面 | WireExternalTool | Approval.request() |
| --- | --- | --- |
| 用途 | 客户端工具的远程执行（代理模式） | 服务端工具的执行权限确认 |
| 发送对象 | `ToolCallRequest`（含工具参数） | `ApprovalRequest`（含 action + description） |
| 触发时机 | 每次调用必发 | 三层判断，可能不发 |
| 客户端响应 | 工具执行结果 | approve/approve_for_session/reject |

---

## 三层策略总结

| 层级 | 条件 | 行为 | 网络开销 |
| --- | --- | --- | --- |
| YOLO | `yolo=True` | 自动批准所有操作 | 零 |
| Auto-approve | `action in auto_approve_actions` | 自动批准该类操作 | 零 |
| Manual | 以上都不符合 | 发 `ApprovalRequest`，等待用户 | 有（等待交互） |

---

## 一句总结

**不是每次 tool call 都发 **`**ToolCallRequest**`**；Kimi CLI 有三层审批策略：YOLO 模式全部自动批准，auto_approve_actions 集合记录用户信任的操作类型，只有两者都不满足时才通过 Wire 发送 **`**ApprovalRequest**`** 等待用户手动确认**。
