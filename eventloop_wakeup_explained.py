#!/usr/bin/env python3
"""
详细讲解事件循环如何知道协程就绪 - Future 的回调机制

核心问题：
t8: 用户点击后,事件循环怎么知道 Soul 就绪了?
t10: set_result(True) 后,事件循环怎么知道 Tool 就绪了?

答案: Future 的回调机制 (Callback)
"""

import asyncio
from typing import Any


# ========== Future 的内部机制 ==========

def explain_future_mechanism():
    """
    讲解 Future 对象的内部机制
    """
    print("="*60)
    print("Future 对象的内部机制")
    print("="*60)

    print("""
Future 是 asyncio 的核心同步原语,它有两个关键方法:

1. await future          - 等待结果 (挂起协程)
2. future.set_result()   - 设置结果 (唤醒协程)


Future 的内部结构 (简化):

class Future:
    def __init__(self):
        self._result = None           # 存储结果
        self._state = 'PENDING'       # 状态: PENDING / FINISHED
        self._callbacks = []          # 回调函数列表 ← 关键!
        self._loop = get_event_loop() # 事件循环引用

    def set_result(self, result):
        '''设置结果 - 唤醒所有等待的协程'''
        self._result = result
        self._state = 'FINISHED'

        # 关键: 调用所有注册的回调函数
        for callback in self._callbacks:
            self._loop.call_soon(callback, self)  # ← 魔法在这里!

    def add_done_callback(self, callback):
        '''注册回调 - 当 Future 完成时调用'''
        if self._state == 'FINISHED':
            # 如果已经完成,立即调用
            self._loop.call_soon(callback, self)
        else:
            # 否则加入回调列表
            self._callbacks.append(callback)

    def __await__(self):
        '''实现 await future 语法'''
        if self._state == 'FINISHED':
            return self._result

        # 关键: 注册回调,将当前协程标记为就绪
        # 当前协程会被挂起,等待回调被调用
        yield self  # 让出控制权给事件循环


关键洞察:
- await future 会自动注册一个回调函数
- 回调函数的作用: 将等待的协程重新放入就绪队列
- set_result() 触发所有回调 → 协程被标记为就绪
- 事件循环下次调度时会执行就绪的协程
    """)


# ========== 详细时序: t8 用户点击 → Soul 就绪 ==========

async def demo_t8_wakeup():
    """
    演示 t8: 用户点击后,Soul 如何被唤醒
    """
    print("\n" + "="*60)
    print("t8 详解: 用户点击 → Soul 就绪")
    print("="*60)

    print("""
场景: Soul 协程在等待用户点击

代码:
    # Soul 协程
    response = await wire_request.wait()  # ← t6: Soul 在这里挂起

    # UI 线程 (或事件循环)
    wire_request.set_result("approve")    # ← t8: 用户点击,设置结果


详细执行流程:
    """)

    # 模拟 WireRequest (简化版)
    class WireRequest:
        def __init__(self):
            self._future = asyncio.Future()
            print("  [WireRequest] 创建 Future")

        async def wait(self):
            """等待用户回复"""
            print("  [Soul] 调用 await wire_request.wait()")
            print("  [Soul] → 实际上是 await self._future")
            print("  [Soul] → Future 未完成,协程被挂起")
            print("  [Soul] → 注册回调: 'resume_soul_coroutine'")
            print("  [Soul] [suspended]")

            # 这里会挂起协程
            result = await self._future  # ← 关键

            print("  [Soul] [resumed] 回调被触发,协程恢复!")
            return result

        def set_result(self, result):
            """用户点击后调用"""
            print("\n  [t8] [User Click] 用户点击了按钮!")
            print("  [UI] 调用 wire_request.set_result('approve')")
            print("  [UI] → 调用 self._future.set_result('approve')")
            print("  [UI] → Future 内部:")
            print("       1. 设置 _result = 'approve'")
            print("       2. 设置 _state = 'FINISHED'")
            print("       3. 遍历 _callbacks 列表")
            print("       4. 调用 loop.call_soon(callback, future)")
            print("          → callback = resume_soul_coroutine")
            print("  [Event Loop] 将 Soul 协程标记为 ready!")
            print("  [Event Loop State] Soul: ready → running")

            self._future.set_result(result)

    # 演示
    wire_request = WireRequest()

    # 模拟 Soul 协程
    async def soul_coroutine():
        print("\n[Soul] 开始执行")
        print("[Soul] 发送请求到 UI")

        # t6: 等待用户点击
        print("\n[t6] [Soul] await wire_request.wait()")

        # 模拟延迟 - 让用户"思考"
        asyncio.create_task(user_click(wire_request))

        response = await wire_request.wait()  # ← 这里会挂起

        # t9: 恢复执行
        print(f"\n[t9] [Soul] 收到用户回复: {response}")
        return response

    # 模拟用户点击
    async def user_click(req):
        await asyncio.sleep(0.1)  # 模拟用户思考
        req.set_result("approve")

    result = await soul_coroutine()
    print(f"\n最终结果: {result}")


# ========== 详细时序: t10 set_result() → Tool 就绪 ==========

async def demo_t10_wakeup():
    """
    演示 t10: set_result(True) 后,Tool 如何被唤醒
    """
    print("\n" + "="*60)
    print("t10 详解: set_result(True) → Tool 就绪")
    print("="*60)

    print("""
场景: Tool 协程在等待 Future 结果

代码:
    # Tool 协程
    approved = await approved_future  # ← t3: Tool 在这里挂起

    # Soul 协程
    approved_future.set_result(True)  # ← t10: Soul 设置结果


详细执行流程:
    """)

    # 模拟 Approval
    class Approval:
        def __init__(self):
            self._request_queue = asyncio.Queue()
            self._pending_future = None

        async def request(self, action: str):
            """工具请求批准"""
            print(f"\n[t0-t2] [Tool] 调用 approval.request('{action}')")
            print("[Tool] 创建 Future")

            # 创建 Future
            approved_future = asyncio.Future()
            self._pending_future = approved_future

            # 放入队列
            await self._request_queue.put({"action": action})

            print("\n[t3] [Tool] await approved_future")
            print("[Tool] → Future 未完成,协程被挂起")
            print("[Tool] → 注册回调: 'resume_tool_coroutine'")
            print("[Tool] [suspended]")

            # 这里会挂起协程
            result = await approved_future  # ← 关键

            print("\n[t11] [Tool] [resumed] 回调被触发,协程恢复!")
            print(f"[Tool] 批准结果: {result}")
            return result

        async def fetch_and_approve(self):
            """Soul 获取请求并批准"""
            print("\n[t4] [Soul] fetch_request()")
            request = await self._request_queue.get()

            print(f"[t5] [Soul] 收到请求: {request}")
            print("[t6-t8] [Soul] 等待用户点击... (省略)")

            await asyncio.sleep(0.1)  # 模拟用户点击

            print("\n[t9] [Soul] 用户批准了!")
            print("[t10] [Soul] 调用 approved_future.set_result(True)")
            print("[Soul] → Future 内部:")
            print("       1. 设置 _result = True")
            print("       2. 设置 _state = 'FINISHED'")
            print("       3. 遍历 _callbacks 列表")
            print("       4. 调用 loop.call_soon(callback, future)")
            print("          → callback = resume_tool_coroutine")
            print("[Event Loop] 将 Tool 协程标记为 ready!")
            print("[Event Loop State] Tool: ready → running")

            self._pending_future.set_result(True)

    # 演示
    approval = Approval()

    # 并发运行
    async def tool_coroutine():
        approved = await approval.request("run command")
        print(f"\n[t12-t13] [Tool] 执行命令! (approved={approved})")

    async def soul_coroutine():
        await approval.fetch_and_approve()

    await asyncio.gather(tool_coroutine(), soul_coroutine())


# ========== 事件循环的调度队列 ==========

def explain_event_loop_queues():
    """
    讲解事件循环的内部队列
    """
    print("\n" + "="*60)
    print("事件循环的内部队列")
    print("="*60)

    print("""
事件循环维护多个队列:

1. Ready Queue (就绪队列)
   - 存储可以立即执行的任务
   - loop.call_soon() 添加任务到这里
   - 每次循环从这里取任务执行

2. Scheduled Queue (定时队列)
   - 存储延迟执行的任务
   - loop.call_later() 添加任务到这里
   - asyncio.sleep() 使用这个机制

3. I/O Queue (I/O 队列)
   - 存储等待 I/O 的任务
   - 网络、文件等操作


事件循环的主循环 (伪代码):

    class EventLoop:
        def __init__(self):
            self.ready_queue = []      # 就绪队列
            self.scheduled_queue = []  # 定时队列
            self.io_watchers = {}      # I/O 监听器

        def call_soon(self, callback, *args):
            '''立即将任务加入就绪队列'''
            self.ready_queue.append((callback, args))

        def run_forever(self):
            while True:
                # 1. 检查定时任务
                now = time.time()
                for task in self.scheduled_queue:
                    if task.when <= now:
                        self.ready_queue.append(task)
                        self.scheduled_queue.remove(task)

                # 2. 检查 I/O 事件
                ready_ios = select(self.io_watchers, timeout=0)
                for io in ready_ios:
                    callback = self.io_watchers[io]
                    self.ready_queue.append(callback)

                # 3. 执行就绪任务
                while self.ready_queue:
                    callback, args = self.ready_queue.pop(0)
                    callback(*args)  # ← 这里会恢复协程执行!

                # 4. 如果没有就绪任务,休眠一小会儿
                if not self.ready_queue:
                    time.sleep(0.001)


关键洞察:
- Future.set_result() 调用 loop.call_soon(callback)
- callback 会将协程加入 ready_queue
- 事件循环下次迭代时执行 ready_queue 中的任务
- 协程被恢复执行!
    """)


# ========== 完整的唤醒流程 ==========

async def demo_complete_wakeup():
    """
    演示完整的唤醒流程
    """
    print("\n" + "="*60)
    print("完整的唤醒流程演示")
    print("="*60)

    print("""
我们来追踪一个完整的 await → set_result → resume 流程:
    """)

    # 创建一个 Future
    future = asyncio.Future()
    print("\n1. 创建 Future")
    print(f"   future._state = 'PENDING'")
    print(f"   future._callbacks = []")

    # 协程 A: 等待 Future
    async def waiter():
        print("\n2. [Waiter] 协程开始执行")
        print("   [Waiter] 准备 await future")

        # 当执行到这里时,会发生什么?
        # 1. 检查 future._state (PENDING)
        # 2. 注册回调到 future._callbacks
        # 3. yield future (让出控制权)
        # 4. 协程被挂起

        print("   [Waiter] await future ← 协程挂起在这里")
        result = await future  # ← 关键点

        print(f"\n5. [Waiter] 协程恢复执行!")
        print(f"   [Waiter] 收到结果: {result}")
        return result

    # 协程 B: 设置 Future 结果
    async def setter():
        # 等一下,让 waiter 先挂起
        await asyncio.sleep(0.1)

        print("\n3. [Setter] 协程开始执行")
        print("   [Setter] 准备 set_result")

        # 当执行到这里时,会发生什么?
        # 1. future._result = 42
        # 2. future._state = 'FINISHED'
        # 3. 遍历 future._callbacks
        # 4. 对每个 callback 调用 loop.call_soon(callback, future)
        #    → callback 是"恢复 waiter 协程"的函数
        # 5. waiter 被加入事件循环的就绪队列

        print("   [Setter] future.set_result(42)")
        print("   [Setter] → 触发回调: resume_waiter")
        print("   [Event Loop] waiter 被标记为 ready")
        future.set_result(42)

        print("\n4. [Setter] 完成")

    # 运行
    print("\n开始并发执行:")
    result = await asyncio.gather(waiter(), setter())

    print(f"\n6. 最终结果: {result}")

    print("\n" + "-"*60)
    print("时间线:")
    print("-"*60)
    print("t0: waiter 开始")
    print("t1: waiter await future → 挂起,注册回调")
    print("t2: setter 开始")
    print("t3: setter 执行 set_result(42)")
    print("    → 调用回调 → waiter 标记为 ready")
    print("t4: setter 完成")
    print("t5: 事件循环调度 waiter → 恢复执行")
    print("t6: waiter 完成")


# ========== 回调函数的本质 ==========

def explain_callback_essence():
    """
    讲解回调函数的本质
    """
    print("\n" + "="*60)
    print("回调函数的本质")
    print("="*60)

    print("""
当你 await future 时,asyncio 做了什么?

步骤 1: 创建回调函数 (resume callback)

    def resume_coroutine(future):
        '''这个函数会被 set_result 触发'''
        result = future.result()
        # 恢复协程执行
        coroutine.send(result)  # ← 关键!


步骤 2: 注册回调

    future.add_done_callback(resume_coroutine)


步骤 3: 让出控制权

    yield future  # 协程挂起


当 set_result 被调用时:

    def set_result(self, result):
        self._result = result
        self._state = 'FINISHED'

        # 调用所有回调
        for callback in self._callbacks:
            self._loop.call_soon(callback, self)
            #             ^
            #             └─ 这个 callback 就是 resume_coroutine!


loop.call_soon 做了什么?

    def call_soon(self, callback, *args):
        # 将 callback 加入就绪队列
        self.ready_queue.append((callback, args))

        # 事件循环下次迭代时会执行:
        # callback(*args)
        # → resume_coroutine(future)
        # → coroutine.send(result)
        # → 协程恢复!


完整流程:

    await future
    → future.add_done_callback(resume_coroutine)
    → yield future (挂起)

    (其他协程执行...)

    future.set_result(value)
    → 触发回调: loop.call_soon(resume_coroutine, future)
    → resume_coroutine 加入就绪队列

    (事件循环下次迭代)

    → 执行 resume_coroutine(future)
    → coroutine.send(value)
    → 协程恢复执行!
    """)


# ========== 总结 ==========

def summarize():
    """
    总结
    """
    print("\n" + "="*60)
    print("总结: 回答你的问题")
    print("="*60)

    print("""
Q1: t8 时,事件循环怎么知道 Soul 就绪了?

A: 通过 Future 的回调机制

    # Soul 协程
    response = await wire_request.wait()  # ← t6: 挂起
    # 实际上是 await wire_request._future
    # await 会注册回调: resume_soul

    # 用户点击 (t8)
    wire_request.set_result("approve")
    # → future.set_result("approve")
    # → 调用 loop.call_soon(resume_soul, future)
    # → Soul 协程被加入就绪队列
    # → 事件循环知道 Soul 就绪了!


Q2: t10 时,事件循环怎么知道 Tool 就绪了?

A: 同样是 Future 的回调机制

    # Tool 协程
    result = await approved_future  # ← t3: 挂起
    # await 会注册回调: resume_tool

    # Soul 协程 (t10)
    approved_future.set_result(True)
    # → 调用 loop.call_soon(resume_tool, future)
    # → Tool 协程被加入就绪队列
    # → 事件循环知道 Tool 就绪了!


核心机制:
1. await future 自动注册回调函数
2. 回调函数作用: 将协程加入就绪队列
3. set_result() 触发所有回调
4. 事件循环检查就绪队列,恢复协程


类比:
- await future = 留电话号码 (注册回调)
- set_result = 打电话通知 (触发回调)
- 事件循环 = 接线员 (调度就绪的协程)


技术术语:
- Callback: 回调函数
- Ready Queue: 就绪队列
- Event Loop: 事件循环
- Future: 代表未来的结果
    """)


# ========== 主函数 ==========

async def main():
    """
    主函数: 运行所有演示
    """
    print("="*60)
    print("事件循环唤醒机制详解")
    print("="*60)

    # 1. Future 机制
    explain_future_mechanism()

    # 2. t8 唤醒演示
    await demo_t8_wakeup()

    # 3. t10 唤醒演示
    await demo_t10_wakeup()

    # 4. 事件循环队列
    explain_event_loop_queues()

    # 5. 完整唤醒流程
    await demo_complete_wakeup()

    # 6. 回调本质
    explain_callback_essence()

    # 7. 总结
    summarize()

    print("\n" + "="*60)
    print("关键要点")
    print("="*60)
    print("""
1. await future 会自动注册回调函数到 future._callbacks
2. 回调函数的作用: 将协程加入事件循环的就绪队列
3. set_result() 会遍历 _callbacks,调用 loop.call_soon()
4. loop.call_soon() 将回调加入就绪队列
5. 事件循环下次迭代时执行就绪队列中的回调
6. 回调被执行 → 协程被恢复!

这就是事件循环"知道"协程就绪的秘密! 🎯
    """)


if __name__ == "__main__":
    asyncio.run(main())

