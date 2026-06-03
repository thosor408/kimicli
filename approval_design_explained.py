#!/usr/bin/env python3
"""
详细讲解 Approval 模块的设计 - 工具执行的安全审批机制

功能概述：
Approval 模块是 Kimi CLI 的核心安全机制，负责在 AI Agent 执行危险操作前
向用户请求批准。这是一个基于 asyncio 的生产者-消费者模型。

设计哲学：
"在 AI Agent 执行任何可能有风险的操作前，必须经过用户审批"
 - 执行 shell 命令
 - 修改/删除文件
 - 调用 MCP 工具
 - 其他自定义危险操作
"""

import asyncio
import uuid
from dataclasses import dataclass
from typing import Literal


# ========== 核心数据结构 ==========

@dataclass(frozen=True, kw_only=True)
class Request:
    """
    审批请求对象 (不可变)

    当工具想执行危险操作时，会创建这个请求对象并放入队列。

    字段说明：
        id:           请求的唯一标识符 (UUID)
        tool_call_id: 关联的工具调用 ID (来自 LLM 的 tool_call)
        sender:       发送者名称 (通常是工具名，如 "Shell" 或 "WriteFile")
        action:       动作类型标识 (如 "run command", "write file")
                      用于自动批准机制 - 同一 action 可以设置为自动批准
        description:  人类可读的描述 (如 "Run command `ls -la`")
                      显示给用户看的详细信息
        display:      可选的展示块 (如代码高亮、diff 预览等)

    为什么是 frozen=True?
        - 不可变性保证了多线程安全
        - 请求一旦创建就不应该被修改
        - 类似于 Rust 的 &Request (不可变引用)
    """
    id: str
    tool_call_id: str
    sender: str
    action: str
    description: str
    display: list  # 简化处理，实际是 list[DisplayBlock]


# 审批响应的三种类型
Response = Literal["approve", "approve_for_session", "reject"]
"""
approve:            批准这一次
approve_for_session: 批准这一次，并记住这个 action，后续自动批准
reject:             拒绝
"""


# ========== ApprovalState: 共享状态管理 ==========

class ApprovalState:
    """
    审批状态 (可共享)

    这个类管理审批的全局配置，可以在多个 Approval 实例间共享。

    设计理念：
        - 状态与队列分离
        - 主 Agent 和 Subagent 共享同一套审批策略
        - 用户修改 yolo 或 auto_approve_actions 时，所有 Agent 立即生效
    """

    def __init__(
        self,
        yolo: bool = False,
        auto_approve_actions: set[str] | None = None,
        on_change: callable | None = None,
    ):
        """
        初始化审批状态

        参数：
            yolo: "You Only Live Once" 模式
                  True  → 自动批准所有操作 (危险！开发调试用)
                  False → 需要逐个批准 (默认，推荐)

            auto_approve_actions: 自动批准的动作集合
                  例如: {"run command", "write file"}
                  这些动作不需要每次询问用户

            on_change: 状态变化时的回调函数
                  用于持久化状态到 session 文件
                  当用户 /yolo 或 approve_for_session 时触发
        """
        self.yolo = yolo
        self.auto_approve_actions: set[str] = auto_approve_actions or set()
        self._on_change = on_change

    def notify_change(self) -> None:
        """
        通知状态已变化

        触发 on_change 回调，通常用于：
        1. 将 yolo 状态保存到 session.state.approval.yolo
        2. 将 auto_approve_actions 保存到 session.state.approval.auto_approve_actions
        3. 调用 session.save_state() 持久化到磁盘

        这样下次启动时，用户的审批偏好会被恢复。
        """
        if self._on_change is not None:
            self._on_change()


# ========== Approval: 审批队列管理器 ==========

class Approval:
    """
    审批队列管理器

    这是一个经典的生产者-消费者模型：
    - 生产者: 工具 (Shell, WriteFile, MCPTool 等)
    - 消费者: KimiSoul 的 _agent_loop
    - 队列:   _request_queue
    - 同步:   asyncio.Future


    ===== 架构图 =====

    Tool (生产者)                         KimiSoul (消费者)
    ┌─────────────────┐                  ┌────────────────────┐
    │ Shell.__call__  │                  │ _agent_loop        │
    │                 │                  │                    │
    │ approval.request│──┐            ┌─→│ fetch_request()    │
    │   (阻塞等待)    │  │            │  │   (等待请求)       │
    └─────────────────┘  │            │  └────────────────────┘
                         │            │            ↓
                         ↓            │     发送到 Wire UI
                  ┌──────────────┐   │            ↓
                  │ Request 对象 │   │      用户做决定
                  └──────────────┘   │            ↓
                         ↓            │   resolve_request()
                  ┌──────────────┐   │            ↓
                  │ Queue.put()  │───┘     设置 Future 结果
                  └──────────────┘               ↓
                         ↓                Tool 恢复执行
                  ┌──────────────┐
                  │ await future │ (等待用户回复)
                  └──────────────┘


    ===== 关键设计 =====

    1. 异步阻塞: 工具调用 request() 后会 await future，暂停执行
    2. 单线程并发: 虽然工具"阻塞"，但事件循环可以处理其他任务
    3. 状态共享: 多个 Approval 实例可以共享同一个 ApprovalState
    4. 请求追踪: _requests 字典维护 request_id → (Request, Future) 映射
    """

    def __init__(self, yolo: bool = False, *, state: ApprovalState | None = None):
        """
        初始化审批队列

        参数：
            yolo:  是否启用 YOLO 模式 (仅在未提供 state 时使用)
            state: 共享的审批状态 (用于主 Agent 和 Subagent 共享策略)
        """
        # 请求队列: 工具 → Soul
        self._request_queue = asyncio.Queue()  # Queue[Request]

        # 请求追踪: {request_id: (Request, Future[bool])}
        # Future 用于同步工具和 Soul:
        #   - 工具 await future → 等待用户批准
        #   - Soul set_result(True/False) → 唤醒工具
        self._requests: dict[str, tuple[Request, asyncio.Future[bool]]] = {}

        # 审批状态 (可共享)
        self._state = state or ApprovalState(yolo=yolo)


    # ----- 状态共享机制 -----

    def share(self) -> "Approval":
        """
        创建一个新的 Approval 实例，共享审批状态

        使用场景：
            主 Agent 创建 Subagent 时：

            main_approval = Approval(yolo=False)
            sub_approval = main_approval.share()

            现在：
            - 主 Agent 和 Subagent 各有独立的请求队列
            - 但共享 yolo 和 auto_approve_actions 配置
            - 用户在主 Agent 中执行 /yolo，Subagent 也会生效

        为什么要分离队列和状态？
            - 队列: 每个 Agent 独立，避免请求混淆
            - 状态: 全局共享，用户体验一致
        """
        return Approval(state=self._state)


    # ----- YOLO 模式控制 -----

    def set_yolo(self, yolo: bool) -> None:
        """设置 YOLO 模式并通知变化"""
        self._state.yolo = yolo
        self._state.notify_change()

    def is_yolo(self) -> bool:
        """检查是否启用 YOLO 模式"""
        return self._state.yolo


    # ----- 工具侧: 请求审批 -----

    async def request(
        self,
        sender: str,
        action: str,
        description: str,
        display: list | None = None,
    ) -> bool:
        """
        请求审批 (工具调用)

        这是工具在执行危险操作前调用的函数。

        参数：
            sender:      工具名 (如 "Shell", "WriteFile")
            action:      动作类型 (如 "run command", "write file")
            description: 人类可读的描述 (如 "Run command `rm -rf /`")
            display:     可选的展示块 (如代码高亮)

        返回：
            True  → 用户批准，可以执行
            False → 用户拒绝，不能执行

        异常：
            RuntimeError: 如果在工具调用之外调用 (必须在 tool call 上下文中)


        ===== 执行流程 =====

        1. 检查当前是否在工具调用上下文中
           (通过 ContextVar 获取当前 tool_call)

        2. 快速路径 1: YOLO 模式 → 立即返回 True

        3. 快速路径 2: action 在 auto_approve_actions 中 → 立即返回 True

        4. 慢速路径: 需要用户批准
           a) 创建 Request 对象
           b) 创建 Future 对象 (用于同步)
           c) 将 Request 放入队列 (通知 Soul)
           d) await Future (阻塞等待用户回复)
           e) Future 被 resolve 后，返回结果
        """

        # Step 1: 检查工具调用上下文
        # (实际代码通过 get_current_tool_call_or_none() 获取)
        # 这里简化处理
        tool_call_id = "tool_call_123"  # 模拟

        print(f"\n[Tool Request] {sender} 请求批准:")
        print(f"  Action: {action}")
        print(f"  Description: {description}")

        # Step 2: YOLO 模式 - 自动批准所有操作
        if self._state.yolo:
            print("  → YOLO 模式开启，自动批准!")
            return True

        # Step 3: 自动批准列表 - 这个 action 已被用户设置为自动批准
        if action in self._state.auto_approve_actions:
            print(f"  → Action '{action}' 在自动批准列表中，自动批准!")
            return True

        # Step 4: 需要用户审批 - 创建请求并等待
        print("  → 需要用户批准，发送请求到 Soul...")

        # 创建请求对象
        request = Request(
            id=str(uuid.uuid4()),
            tool_call_id=tool_call_id,
            sender=sender,
            action=action,
            description=description,
            display=display or [],
        )

        # 创建 Future 对象 (用于同步)
        approved_future = asyncio.Future()

        # 放入队列 (非阻塞)
        await self._request_queue.put(request)

        # 记录请求 (用于后续 resolve)
        self._requests[request.id] = (request, approved_future)

        # 等待 Future 被设置结果 (阻塞，直到用户做决定)
        print(f"  → 等待用户回复... (request_id={request.id})")
        result = await approved_future
        print(f"  → 用户回复: {'批准' if result else '拒绝'}")

        return result


    # ----- Soul 侧: 获取请求 -----

    async def fetch_request(self) -> Request:
        """
        获取待审批的请求 (Soul 调用)

        这是 KimiSoul 在 _agent_loop 中调用的函数。

        返回：
            Request 对象 (需要用户审批的请求)

        特殊处理：
            如果请求的 action 在 auto_approve_actions 中
            (可能是用户在请求创建后才添加的)
            则自动批准并继续获取下一个请求


        ===== 为什么需要循环？ =====

        考虑这种情况：
        1. 工具请求批准 action="run command"
        2. 请求被放入队列
        3. 用户在另一个窗口执行 "/approve run command"
        4. auto_approve_actions 被更新
        5. fetch_request() 获取到请求
        6. 发现 action 在 auto_approve_actions 中
        7. 自动批准，继续等待下一个请求

        这避免了用户看到已经设置为自动批准的请求弹窗。
        """
        while True:
            # 从队列中获取请求 (阻塞等待)
            request = await self._request_queue.get()

            # 检查是否在等待期间被设置为自动批准
            if request.action in self._state.auto_approve_actions:
                print(f"\n[Soul] Action '{request.action}' 已被设置为自动批准，跳过...")
                self.resolve_request(request.id, "approve")
                continue  # 继续获取下一个请求

            # 返回需要用户审批的请求
            return request


    # ----- Soul 侧: 解析请求 -----

    def resolve_request(self, request_id: str, response: Response) -> None:
        """
        解析审批请求 (Soul 调用)

        这是 KimiSoul 在收到用户回复后调用的函数。

        参数：
            request_id: 请求 ID
            response:   用户的回复 ("approve", "approve_for_session", "reject")

        异常：
            KeyError: 如果请求 ID 不存在 (可能已经被解析过)


        ===== 执行流程 =====

        1. 从 _requests 字典中取出 (Request, Future)
        2. 根据 response 类型处理:
           - approve:            设置 Future 结果为 True
           - approve_for_session: 设置 Future 结果为 True，并添加到 auto_approve_actions
           - reject:             设置 Future 结果为 False
        3. Future.set_result() 会唤醒等待的工具
        """

        # 取出请求和 Future
        request_tuple = self._requests.pop(request_id, None)
        if request_tuple is None:
            raise KeyError(f"No pending request with ID {request_id}")

        request, future = request_tuple

        print(f"\n[Soul Resolve] 处理用户回复:")
        print(f"  Request ID: {request_id}")
        print(f"  Action: {request.action}")
        print(f"  Response: {response}")

        # 根据回复类型处理
        match response:
            case "approve":
                # 批准这一次
                print("  → 批准本次操作")
                future.set_result(True)

            case "approve_for_session":
                # 批准这一次，并记住这个 action
                print(f"  → 批准本次操作，并将 '{request.action}' 添加到自动批准列表")
                self._state.auto_approve_actions.add(request.action)
                self._state.notify_change()  # 持久化到 session
                future.set_result(True)

            case "reject":
                # 拒绝
                print("  → 拒绝操作")
                future.set_result(False)


# ========== 实际使用场景演示 ==========

async def demo_shell_tool():
    """
    演示 Shell 工具如何使用 Approval
    """
    print("="*60)
    print("场景1: Shell 工具请求执行命令")
    print("="*60)

    approval = Approval(yolo=False)

    # 模拟工具调用
    async def shell_execute(command: str):
        print(f"\n[Shell Tool] 准备执行命令: {command}")

        # 请求批准
        approved = await approval.request(
            sender="Shell",
            action="run command",
            description=f"Run command `{command}`",
        )

        if approved:
            print(f"[Shell Tool] 执行命令: {command}")
            # 实际执行命令...
            return "success"
        else:
            print(f"[Shell Tool] 命令被拒绝，取消执行")
            return "rejected"

    # 模拟 Soul 处理审批
    async def soul_process():
        request = await approval.fetch_request()
        print(f"\n[Soul] 收到审批请求:")
        print(f"  Sender: {request.sender}")
        print(f"  Action: {request.action}")
        print(f"  Description: {request.description}")
        print(f"  [模拟] 发送到 UI，等待用户点击...")

        # 模拟用户点击 "批准"
        await asyncio.sleep(0.1)
        print(f"  [模拟] 用户点击了 '批准'")
        approval.resolve_request(request.id, "approve")

    # 并发运行
    await asyncio.gather(
        shell_execute("ls -la"),
        soul_process(),
    )


async def demo_yolo_mode():
    """
    演示 YOLO 模式
    """
    print("\n" + "="*60)
    print("场景2: YOLO 模式 - 自动批准所有操作")
    print("="*60)

    approval = Approval(yolo=True)

    print(f"\n[Config] YOLO 模式: {approval.is_yolo()}")

    # 请求批准 (会立即返回 True)
    approved = await approval.request(
        sender="Shell",
        action="run command",
        description="Run command `rm -rf /`",
    )

    print(f"\n结果: 命令{'被批准' if approved else '被拒绝'}")


async def demo_auto_approve():
    """
    演示 approve_for_session (自动批准机制)
    """
    print("\n" + "="*60)
    print("场景3: Approve for session - 自动批准相同操作")
    print("="*60)

    approval = Approval(yolo=False)

    # 第一次请求
    async def first_request():
        print("\n[Tool] 第一次请求批准...")
        approved = await approval.request(
            sender="Shell",
            action="run command",
            description="Run command `echo hello`",
        )
        print(f"[Tool] 第一次请求结果: {'批准' if approved else '拒绝'}")

    async def soul_first():
        request = await approval.fetch_request()
        print(f"\n[Soul] 收到第一次请求")
        print(f"  [模拟] 用户点击了 '本次会话自动批准'")
        approval.resolve_request(request.id, "approve_for_session")
        print(f"[Soul] Action '{request.action}' 已添加到自动批准列表")

    # 运行第一次
    await asyncio.gather(first_request(), soul_first())

    # 第二次请求 (相同的 action)
    print("\n[Tool] 第二次请求批准...")
    approved = await approval.request(
        sender="Shell",
        action="run command",
        description="Run command `echo world`",
    )
    print(f"[Tool] 第二次请求结果: {'批准' if approved else '拒绝'} (自动批准!)")


async def demo_shared_state():
    """
    演示主 Agent 和 Subagent 共享状态
    """
    print("\n" + "="*60)
    print("场景4: 主 Agent 和 Subagent 共享审批状态")
    print("="*60)

    # 主 Agent 的 Approval
    main_approval = Approval(yolo=False)

    # 添加自动批准的 action
    main_approval._state.auto_approve_actions.add("write file")
    print(f"\n[Main Agent] 设置自动批准: write file")

    # Subagent 共享状态
    sub_approval = main_approval.share()
    print(f"[Subagent] 创建共享 Approval")

    # Subagent 请求批准 (会自动批准)
    print(f"\n[Subagent Tool] 请求批准 'write file'...")
    approved = await sub_approval.request(
        sender="WriteFile",
        action="write file",
        description="Write file test.txt",
    )
    print(f"[Subagent Tool] 结果: {'批准' if approved else '拒绝'} (继承主 Agent 的配置!)")


# ========== 关键设计点总结 ==========

def explain_design():
    """
    讲解关键设计点
    """
    print("\n" + "="*60)
    print("Approval 设计关键点总结")
    print("="*60)

    print("\n1. 生产者-消费者模型")
    print("   - 工具是生产者，创建 Request 放入队列")
    print("   - Soul 是消费者，从队列取出 Request 并发送到 UI")
    print("   - 使用 asyncio.Queue 实现异步队列")

    print("\n2. Future 同步机制")
    print("   - 工具 await future → 暂停执行，等待用户回复")
    print("   - Soul set_result() → 唤醒工具，继续执行")
    print("   - 类似 Java 的 CompletableFuture")

    print("\n3. 状态与队列分离")
    print("   - ApprovalState: 全局配置 (yolo, auto_approve_actions)")
    print("   - Approval: 队列和请求追踪")
    print("   - 主 Agent 和 Subagent 可以共享状态")

    print("\n4. 三层审批策略")
    print("   - 快速路径 1: YOLO 模式 (开发调试)")
    print("   - 快速路径 2: auto_approve_actions (用户设置)")
    print("   - 慢速路径:   请求用户审批 (默认)")

    print("\n5. 持久化机制")
    print("   - on_change 回调 → session.save_state()")
    print("   - 用户的审批偏好会被保存")
    print("   - 下次启动时恢复")

    print("\n6. 不可变请求对象")
    print("   - @dataclass(frozen=True) → 创建后不可修改")
    print("   - 保证多线程安全 (虽然 Python 是单线程)")
    print("   - 更清晰的语义: 请求是快照，不是可变状态")

    print("\n7. 工具调用上下文检查")
    print("   - get_current_tool_call_or_none() 获取当前 tool_call")
    print("   - 使用 ContextVar 实现 (类似 ThreadLocal)")
    print("   - 确保只在工具内部调用 approval.request()")


# ========== 调用链追踪 ==========

def explain_call_chain():
    """
    讲解完整的调用链
    """
    print("\n" + "="*60)
    print("完整调用链追踪")
    print("="*60)

    print("""
1. 用户输入: "请删除 test.txt 文件"

2. LLM 返回 tool_call: write_file(path="test.txt", contents="")

3. KimiSoul._step() 执行工具:
   └─> toolset.run_tool_call()
       └─> Shell.__call__(command="rm test.txt")
           ├─> approval.request()              # ← 请求审批
           │   ├─> 检查 yolo 模式 (False)
           │   ├─> 检查 auto_approve_actions (未设置)
           │   ├─> 创建 Request 对象
           │   ├─> 创建 Future 对象
           │   ├─> request_queue.put(request)  # 放入队列
           │   └─> await future                # 阻塞等待
           │       (工具执行暂停...)
           │
           └─> [等待用户回复]

4. KimiSoul._agent_loop() 并发任务:
   └─> _pipe_approval_to_wire()
       ├─> approval.fetch_request()            # 从队列获取
       ├─> wire_send(ApprovalRequest)          # 发送到 UI
       ├─> await wire_request.wait()           # 等待 UI 回复
       │   (UI 显示弹窗，用户点击...)
       ├─> approval.resolve_request()          # 解析用户回复
       │   └─> future.set_result(True/False)   # 设置 Future 结果
       └─> wire_send(ApprovalResponse)         # 通知 UI 已处理

5. Shell.__call__() 恢复执行:
   ├─> future 返回 True
   ├─> 执行 rm test.txt
   └─> 返回 ToolResult

6. KimiSoul._step() 继续:
   └─> 将 ToolResult 添加到 context
       └─> 下一轮 LLM 调用
    """)


# ========== 主函数 ==========

async def main():
    """
    主函数: 运行所有演示
    """
    print("="*60)
    print("Approval 模块设计详解")
    print("="*60)

    # 场景演示
    await demo_shell_tool()
    await demo_yolo_mode()
    await demo_auto_approve()
    await demo_shared_state()

    # 设计讲解
    explain_design()
    explain_call_chain()

    print("\n" + "="*60)
    print("总结")
    print("="*60)
    print("""
Approval 模块是 Kimi CLI 的核心安全机制，设计精妙：

1. **生产者-消费者模型**: 工具请求 → 队列 → Soul 处理
2. **Future 同步机制**: 工具暂停 → 等待用户 → 恢复执行
3. **三层审批策略**: YOLO / 自动批准 / 用户审批
4. **状态共享机制**: 主 Agent 和 Subagent 共享配置
5. **持久化支持**: 审批偏好保存到 session
6. **类型安全**: 不可变请求对象，明确的响应类型

这个设计保证了：
- 安全性: 危险操作必须经过用户批准
- 灵活性: YOLO 模式和自动批准机制
- 用户体验: 记住用户偏好，避免重复询问
- 扩展性: Subagent 自动继承审批策略

类似的设计在其他系统中也很常见：
- Browser: JavaScript 权限请求 (地理位置、摄像头等)
- Android: 应用权限请求系统
- sudo: Linux 的权限提升机制
    """)


if __name__ == "__main__":
    asyncio.run(main())

