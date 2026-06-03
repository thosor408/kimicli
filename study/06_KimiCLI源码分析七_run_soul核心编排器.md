# KimiCLI 源码分析（七）：run_soul() 核心编排器

# 深入讲解 `run_soul()` 函数

`run_soul()` 是 Kimi CLI 的**核心编排器**，负责启动和管理 agent（soul）和 UI 之间的双向通信。

## 函数签名和参数

```python
async def run_soul(
    soul: Soul,                              # agent 本身
    user_input: str | list[ContentPart],    # 用户的输入
    ui_loop_fn: UILoopFn,                   # UI 循环函数
    cancel_event: asyncio.Event,            # 取消信号
    wire_file: WireFile | None = None,      # 可选的文件记录后端
) -> None:
```

| 参数 | 作用 |
| --- | --- |
| `soul` | 实现 `Soul` 协议的对象（如 `KimiSoul`） |
| `user_input` | 用户输入，可以是字符串或内容片段列表 |
| `ui_loop_fn` | 客户端提供的 UI 循环函数（Web 服务器、TUI、stdio 等） |
| `cancel_event` | 外部可以设置的中止信号 |
| `wire_file` | 可选：记录所有 Wire 消息到文件用于回放 |

## 第 1 步：创建通信信道（Wire）

```python
wire = Wire(file_backend=wire_file)
wire_token = _current_wire.set(wire)
```

Wire 是 soul 和 UI 之间的通信枢纽：

```python
class Wire:
    """A spmc channel for communication between the soul and the UI."""
    def __init__(self, *, file_backend: WireFile | None = None):
        self._raw_queue = WireMessageQueue()      # 原始消息队列
        self._merged_queue = WireMessageQueue()   # 合并后的消息队列
        self._soul_side = WireSoulSide(...)       # Soul 的发送端
        self._recorder = _WireRecorder(...)       # 可选的文件记录
```

**为什么有两个队列？** Raw Queue 所有消息原样转发（粒度细，如每个 TextPart）；Merged Queue 将可合并的消息合并（如多个 TextPart 合并为一个），减少 UI 渲染压力。

`_current_wire.set(wire)` 将 wire 存入 **ContextVar**，整个 agent 执行过程中任何地方都能通过 `get_wire_or_none()` 访问，无需显式传参。`wire_token` 用于后续恢复。

## 第 2 步：启动 UI 循环任务

```python
ui_task = asyncio.create_task(ui_loop_fn(wire))
```

`UILoopFn` 的定义：

```python
type UILoopFn = Callable[[Wire], Coroutine[Any, Any, None]]
```

不同场景下的实现：

| 实现 | 职责 |
| --- | --- |
| WireServer（stdio） | 从 stdin 读 JSON-RPC 消息传给 agent；接收 Wire 消息发往 stdout |
| Web 服务器 | 处理 WebSocket 连接；向客户端推送消息；接收客户端响应 |
| TUI | 显示 agent 输出到终端；捕获用户键盘输入 |

UI 循环核心逻辑：

```python
while True:
    msg = await wire.ui_side.receive()   # 等待 agent 发送的消息
    # 处理消息（显示、存储、转发等）
# wire.shutdown() 时 receive() 抛出 QueueShutDown，循环退出
```

## 第 3 步：启动 Soul 运行任务

```python
soul_task = asyncio.create_task(soul.run(user_input))
```

Soul 的执行是一个多步循环：读取上下文历史 → 调用 LLM（`kosong.step`）→ 执行工具调用 → 通过 Wire 发送消息给 UI → 等待用户反馈（如批准）→ 重复。

## 第 4 步：建立并发竞速（Racing）

```python
cancel_event_task = asyncio.create_task(cancel_event.wait())
await asyncio.wait(
    [soul_task, cancel_event_task],
    return_when=asyncio.FIRST_COMPLETED,
)
```

三个并发任务同时运行：

| 任务 | 描述 |
| --- | --- |
| `soul_task` | agent 执行（可能很长） |
| `cancel_event_task` | 等待取消信号 |
| `ui_task` | 并行处理 UI 消息（已在第 2 步启动） |

`asyncio.wait(FIRST_COMPLETED)` 等待 `soul_task` 和 `cancel_event_task` 中**任意一个**完成：要么 agent 正常跑完，要么用户发送了 cancel 请求。

## 第 5 步：取消处理

```python
if cancel_event.is_set():
    soul_task.cancel()
    try:
        await soul_task
    except asyncio.CancelledError:
        raise RunCancelled from None   # ← 转换异常类型
else:
    assert soul_task.done()
    cancel_event_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await cancel_event_task
    soul_task.result()   # 有异常则抛出
```

两种情况的处理：

**Cancel 事件被设置时：** `soul_task.cancel()` 向 soul 的任意 `await` 点注入 `CancelledError`，捕获后转换为应用级的 `RunCancelled` 异常抛给上层，让调用者无需处理系统级的 `CancelledError`。

**Soul 正常完成时：** 取消不再需要的 `cancel_event_task`，然后调用 `soul_task.result()` 获取结果；若 soul 内部有未处理的异常（如 `LLMNotSet`），此处会将其重新抛出。

## 第 6 步：优雅关闭 UI

```python
finally:
    wire.shutdown()                              # 关闭消息队列
    await wire.join()                            # 等待文件记录完成
    try:
        await asyncio.wait_for(ui_task, timeout=0.5)
    except QueueShutDown:
        pass                                     # 正常退出
    except TimeoutError:
        logger.warning("UI loop timed out")      # UI 卡住了
    finally:
        _current_wire.reset(wire_token)          # 恢复上下文变量
```

| 步骤 | 作用 |
| --- | --- |
| `wire.shutdown()` | 关闭两个消息队列，让 UI 循环的 `receive()` 抛出 `QueueShutDown` |
| `await wire.join()` | 等待 wire recorder 完成文件刷写 |
| `asyncio.wait_for(ui_task, timeout=0.5)` | 给 UI 循环 0.5 秒时间优雅退出 |
| `_current_wire.reset(wire_token)` | 恢复上下文变量到之前的值 |

## 完整的执行时序图

```
run_soul() 启动
      │
      ├─ Wire 创建（_raw_queue, _merged_queue, _soul_side, _recorder）
      ├─ _current_wire.set(wire)
      │
      ├──────────────┬────────────────────────┐
      │          启动 ui_task            启动 soul_task + cancel_event_task
      │          （UI 循环）             （Agent 循环 + 取消监听）
      │              │                        │
      │      并行运行：await receive()  并行运行：LLM → 工具 → Wire.send()
      │              │                        │
      └──────────────┴────────────────────────┘
                     │
           asyncio.wait(FIRST_COMPLETED)
                     │
         ┌───────────┴──────────────┐
         │                          │
    soul 完成                 cancel_event 触发
         │                          │
    cancel_task.cancel()       soul_task.cancel()
    soul_task.result()         raise RunCancelled
         │                          │
         └───────────┬──────────────┘
                     │
               wire.shutdown()
               await wire.join()
               wait_for(ui_task, 0.5s)
               _current_wire.reset()
                     │
                   完成
```

## 关键设计特点

**并发协调：** 三个任务并行运行，通过 `asyncio.wait` 协调生命周期，任一任务完成都能触发清理流程。

**Wire 是通信枢纽：** soul 通过 `wire.soul_side.send(msg)` 发送消息，UI 通过 `await wire.ui_side.receive()` 接收，两者通过队列完全解耦，soul 不需要知道 UI 是什么。

**ContextVar 隐式传递：** soul 内部任何地方都能通过 `get_wire_or_none()` 获取当前 wire，无需层层传参。

**异常转换：** `asyncio.CancelledError` 被转换为应用级 `RunCancelled`，让调用者用业务语义而非系统语义处理取消事件。

## 异常处理总结

| 异常 | 来源 | 处理方式 |
| --- | --- | --- |
| `LLMNotSet` / `LLMNotSupported` / `ChatProviderError` | `soul.run()` | 经 `soul_task.result()` 传播给上层 |
| `MaxStepsReached` | `soul.run()` | 同上 |
| `asyncio.CancelledError` | `soul_task.cancel()` | 转换为 `RunCancelled` |
| `QueueShutDown` | `wire.shutdown()` | 预期的正常退出，静默处理 |
| `TimeoutError` | `ui_task` 关闭超时 | 日志警告，继续清理 |
