# Approval 模块架构设计

## 核心概念

**Approval 是 Kimi CLI 的安全审批机制，确保 AI Agent 在执行危险操作前获得用户许可。**

---

## 架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                         Runtime 初始化                            │
│                                                                   │
│  Runtime.create()                                                 │
│    └─> ApprovalState(yolo, auto_approve_actions, on_change)     │
│        └─> Approval(state=approval_state)                        │
│            └─> 主 Agent                                           │
│                                                                   │
│  main_approval.share()  → 创建 Subagent Approval (共享状态)      │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│                      工具执行流程 (阻塞模型)                      │
│                                                                   │
│  [1] LLM 返回 tool_call                                          │
│       ↓                                                           │
│  [2] KimiSoul._step()                                            │
│       └─> toolset.run_tool_call()                                │
│           └─> Shell.__call__(command="rm -rf /")                 │
│               │                                                   │
│               ├─> approval.request(...)        ← 请求审批        │
│               │   │                                               │
│               │   ├─> 快速检查: yolo?          → Yes: return True│
│               │   ├─> 快速检查: auto_approve?  → Yes: return True│
│               │   │                                               │
│               │   └─> 慢速路径:                                   │
│               │       ├─> 创建 Request 对象                       │
│               │       ├─> 创建 Future[bool]                       │
│               │       ├─> request_queue.put(request)              │
│               │       └─> await future  ← 工具暂停，等待用户      │
│               │           (阻塞在这里...)                          │
│               │                                                   │
│               └─> [等待 Future 结果]                              │
│                   └─> future = True  → 执行命令                   │
│                   └─> future = False → 返回 ToolRejectedError    │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│                     Soul 审批处理 (并发任务)                      │
│                                                                   │
│  KimiSoul._agent_loop()                                          │
│    └─> asyncio.create_task(_pipe_approval_to_wire)              │
│        │                                                          │
│        └─> while True:                                           │
│            ├─> request = await approval.fetch_request()          │
│            │   └─> 从 request_queue 获取                          │
│            │                                                      │
│            ├─> wire_send(ApprovalRequest(...))                   │
│            │   └─> 发送到 UI (显示弹窗)                           │
│            │                                                      │
│            ├─> response = await wire_request.wait()              │
│            │   └─> 等待用户点击 (approve/reject/approve_for_session)│
│            │                                                      │
│            └─> approval.resolve_request(request.id, response)    │
│                ├─> approve: future.set_result(True)              │
│                ├─> reject:  future.set_result(False)             │
│                └─> approve_for_session:                          │
│                    ├─> auto_approve_actions.add(action)          │
│                    ├─> notify_change() → session.save_state()    │
│                    └─> future.set_result(True)                   │
│                        (工具恢复执行!)                             │
└─────────────────────────────────────────────────────────────────┘
```

---

## 关键数据结构

### 1. Request (审批请求)

```python
@dataclass(frozen=True, kw_only=True)
class Request:
    id: str              # UUID,唯一标识
    tool_call_id: str    # 关联的 LLM tool_call
    sender: str          # 工具名 (如 "Shell")
    action: str          # 动作类型 (如 "run command")
    description: str     # 人类可读描述 (如 "Run command `ls`")
    display: list[DisplayBlock]  # 展示块 (代码高亮、diff 等)
```

**设计要点:**
- `frozen=True`: 不可变,保证线程安全
- `action`: 用于自动批准机制,同类操作可记住用户偏好
- `display`: 丰富的 UI 展示(代码块、文件差异等)

### 2. Response (审批响应)

```python
Response = Literal["approve", "approve_for_session", "reject"]
```

| 响应类型 | 含义 | 效果 |
|---------|------|------|
| `approve` | 批准这一次 | Future → True |
| `approve_for_session` | 批准这一次,并记住 | Future → True<br>+ 添加到 auto_approve_actions |
| `reject` | 拒绝 | Future → False |

### 3. ApprovalState (共享状态)

```python
class ApprovalState:
    yolo: bool                          # YOLO 模式开关
    auto_approve_actions: set[str]      # 自动批准的 action 集合
    _on_change: Callable | None         # 状态变化回调
```

**设计要点:**
- 可在多个 Approval 实例间共享
- 主 Agent 和 Subagent 共享同一套审批策略
- `on_change` 回调用于持久化到 session

### 4. Approval (审批队列)

```python
class Approval:
    _request_queue: Queue[Request]                        # 请求队列
    _requests: dict[str, tuple[Request, Future[bool]]]    # 请求追踪
    _state: ApprovalState                                 # 共享状态
```

**设计要点:**
- 生产者-消费者模型: 工具 → 队列 → Soul
- Future 同步: 工具阻塞等待 → Soul 设置结果 → 工具恢复
- 状态与队列分离: 队列独立,状态共享

---

## 三层审批策略

```
┌─────────────────────────────────────────┐
│ 1. YOLO 模式 (最高优先级)                │
│    yolo = True                           │
│    → 自动批准所有操作                     │
│    → 用于开发调试                         │
└─────────────────────────────────────────┘
              ↓ (yolo = False)
┌─────────────────────────────────────────┐
│ 2. 自动批准列表 (中优先级)               │
│    action in auto_approve_actions       │
│    → 用户之前选择了 "本次会话自动批准"    │
│    → 避免重复询问                         │
└─────────────────────────────────────────┘
              ↓ (action 不在列表中)
┌─────────────────────────────────────────┐
│ 3. 用户审批 (默认路径)                   │
│    创建 Request → 发送到 UI              │
│    → 等待用户点击                         │
│    → 最安全的方式                         │
└─────────────────────────────────────────┘
```

---

## 状态共享机制

### 为什么需要状态共享?

当主 Agent 创建 Subagent 时,希望审批策略一致:

```python
# 主 Agent
main_approval = Approval(yolo=False)
main_approval._state.auto_approve_actions.add("write file")

# Subagent (共享状态)
sub_approval = main_approval.share()

# 现在 Subagent 也会自动批准 "write file"
```

### 实现机制

```python
def share(self) -> Approval:
    """创建新的 Approval,但共享 ApprovalState"""
    return Approval(state=self._state)
```

**效果:**
- ✅ 队列独立: 主 Agent 和 Subagent 的请求不会混淆
- ✅ 状态共享: yolo 和 auto_approve_actions 全局一致
- ✅ 用户体验: 在主 Agent 中执行 `/yolo`,Subagent 也生效

---

## 持久化机制

```python
# Runtime.create() 中设置回调
def _on_approval_change() -> None:
    session.state.approval.yolo = approval_state.yolo
    session.state.approval.auto_approve_actions = set(approval_state.auto_approve_actions)
    session.save_state()  # 写入 session.json

approval_state = ApprovalState(
    yolo=session.state.approval.yolo,
    auto_approve_actions=set(session.state.approval.auto_approve_actions),
    on_change=_on_approval_change,
)
```

**触发时机:**
- 用户执行 `/yolo` → `set_yolo()` → `notify_change()` → `session.save_state()`
- 用户选择 "本次会话自动批准" → `resolve_request()` → `notify_change()` → `session.save_state()`

**效果:**
- 下次启动时,用户的审批偏好被恢复
- 如果上次开启了 YOLO 模式,这次会保持开启

---

## 并发模型详解

### 为什么工具可以"阻塞"?

```python
# 工具代码
approved = await approval.request(...)  # ← 阻塞在这里
if approved:
    execute_dangerous_operation()
```

**看起来工具被阻塞了,但实际上:**

1. **asyncio 的协程切换**: `await future` 让出控制权给事件循环
2. **Soul 继续运行**: `_pipe_approval_to_wire()` 并发执行
3. **UI 处理用户输入**: Wire 发送请求,等待用户点击
4. **Future 唤醒工具**: `set_result()` 后,工具从 `await` 恢复

### 完整时序图

**⚠️ 注意**: 标题中的 "Thread" 是**误导性表述**! Python asyncio 是**单线程**的,这里实际上是**协程 (Coroutine)**,通过 `await` 实现切换。

```
Time  Tool Coroutine      Soul Coroutine      Event Loop State
----  ------------------  ------------------  ------------------
t0    request()           (not started)       [Tool: running]
t1    create Future                           [Tool: running]
t2    put to queue                            [Tool: running]
t3    await future ──────┐                    [Tool: suspended]
                          │                   [切换到 Soul]
t4    (suspended)        │ fetch_request()    [Soul: running]
t5                       │ wire_send()        [Soul: running]
t6                       │ await wire.wait()  [Soul: suspended]
                         │                    [UI 显示弹窗]
t7                       │ (suspended)        [等待用户输入]
t8                       │ (user clicked)     [Soul: ready]
t9                       │ resolve_request()  [Soul: running]
t10                      │ set_result(True)   [Tool: ready]
                         └─────────────────>  [切换到 Tool]
t11   (resumed) <────────┘                    [Tool: running]
t12   execute command                         [Tool: running]
t13   return result                           [Tool: done]
```

**关键点**:
- ✅ **单线程**: 所有协程在同一个 OS 线程上运行
- ✅ **协作式调度**: 通过 `await` 显式让出控制权
- ✅ **事件循环**: 负责调度所有协程
- ✅ **非抢占**: 只有执行到 `await` 才会切换
- ⚠️ **同一时刻**: 只有 1 个协程在执行 (见 Event Loop State 列)

---

## 工具调用上下文检查

```python
tool_call = get_current_tool_call_or_none()
if tool_call is None:
    raise RuntimeError("Approval must be requested from a tool call.")
```

**为什么需要这个检查?**

1. **安全性**: 确保审批请求只在工具执行期间发起
2. **追踪性**: `tool_call_id` 用于关联审批请求和工具调用
3. **UI 展示**: 可以显示是哪个工具在请求审批

**实现机制:**
- 使用 `ContextVar[ToolCall]` (类似 Java ThreadLocal)
- `toolset.run_tool_call()` 设置 ContextVar
- 工具内部调用 `get_current_tool_call_or_none()` 获取

---

## 使用示例

### 1. Shell 工具

```python
class Shell(CallableTool2[Params]):
    def __init__(self, approval: Approval, environment: Environment):
        self._approval = approval

    async def __call__(self, params: Params) -> ToolReturnValue:
        # 请求审批
        if not await self._approval.request(
            sender=self.name,
            action="run command",
            description=f"Run command `{params.command}`",
            display=[ShellDisplayBlock(command=params.command)],
        ):
            return ToolRejectedError()

        # 执行命令
        exitcode = await self._run_shell_command(params.command, ...)
        return builder.ok() if exitcode == 0 else builder.error()
```

### 2. WriteFile 工具

```python
class WriteFile(CallableTool2[Params]):
    async def __call__(self, params: Params) -> ToolReturnValue:
        if not await self._approval.request(
            sender=self.name,
            action="write file",
            description=f"Write file `{params.file_path}`",
            display=[DiffDisplayBlock(old=old_content, new=new_content)],
        ):
            return ToolRejectedError()

        await kaos_path.write_text(params.contents)
        return builder.ok()
```

### 3. MCP 工具

```python
class MCPTool(CallableTool):
    async def __call__(self, *args, **kwargs) -> ToolReturnValue:
        description = f"Call MCP tool `{self._mcp_tool.name}`."
        if not await self._runtime.approval.request(
            self.name,
            f"mcp:{self._mcp_tool.name}",
            description
        ):
            return ToolRejectedError()

        result = await self._client.call_tool(self._mcp_tool.name, kwargs)
        return convert_mcp_tool_result(result)
```

---

## 用户命令

### `/yolo` - 切换 YOLO 模式

```python
@registry.command
async def yolo(soul: KimiSoul, args: str):
    if soul.runtime.approval.is_yolo():
        soul.runtime.approval.set_yolo(False)
        wire_send(TextPart(text="Actions will require approval."))
    else:
        soul.runtime.approval.set_yolo(True)
        wire_send(TextPart(text="All actions will be auto-approved."))
```

**效果:**
- 开启: 所有工具自动批准,不再弹窗
- 关闭: 恢复正常审批流程

---

## 设计哲学总结

### 1. 安全第一
- 默认需要审批,避免 AI Agent 执行危险操作
- 类似 `sudo` 的权限提升机制

### 2. 用户体验
- YOLO 模式: 开发调试时快速迭代
- 自动批准: 避免重复询问相同操作
- 持久化: 记住用户偏好

### 3. 扩展性
- 工具只需调用 `approval.request()`
- Soul 自动处理审批流程
- Subagent 自动继承审批策略

### 4. 类型安全
- 不可变请求对象 (`frozen=True`)
- 明确的响应类型 (`Literal["approve", ...]`)
- Future 类型标注 (`Future[bool]`)

### 5. 并发友好
- 异步队列 (`asyncio.Queue`)
- Future 同步机制
- 多个审批请求可以并发处理

---

## 类似设计参考

- **Browser**: JavaScript 权限请求 (地理位置、摄像头、通知)
- **Android**: 应用权限请求系统 (CAMERA, LOCATION, STORAGE)
- **sudo**: Linux 的权限提升机制
- **UAC**: Windows 用户账户控制
- **macOS**: 每次访问敏感资源都需要用户确认

Approval 模块借鉴了这些系统的设计思想,为 AI Agent 提供了类似的安全审批机制。

