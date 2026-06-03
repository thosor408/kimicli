#!/usr/bin/env python3
"""
详细讲解 asyncio 协程切换机制 - 修正时序图中的 "Thread" 误解

核心问题：
Approval 模块的时序图中标注了 "Tool Thread", "Soul Thread", "UI Thread"，
但实际上 Python asyncio 是单线程的，这些应该叫做 "Tool Coroutine", "Soul Coroutine"。

本脚本将详细讲解：
1. 为什么不是多线程
2. 协程如何切换 (靠 await)
3. 事件循环的调度机制
4. 正确的时序图理解
"""

import asyncio
import time
from threading import current_thread


# ========== 误区澄清 ==========

def explain_thread_vs_coroutine():
    """
    讲解线程 vs 协程的区别
    """
    print("="*60)
    print("误区澄清: Thread vs Coroutine")
    print("="*60)

    print("\n❌ 错误理解: Tool Thread, Soul Thread, UI Thread")
    print("   → 暗示有 3 个线程在并发运行")
    print("   → 实际上 Python asyncio 是单线程!")

    print("\n✅ 正确理解: Tool Coroutine, Soul Coroutine, UI Coroutine")
    print("   → 只有 1 个线程 (主线程)")
    print("   → 3 个协程在这个线程上轮流执行")
    print("   → 通过 await 关键字实现切换")

    print("\n" + "-"*60)
    print("对比:")
    print("-"*60)

    print("\n多线程 (Threading):")
    print("  - OS 级别的并发")
    print("  - 抢占式调度 (OS 决定何时切换)")
    print("  - 真正的并行 (多核 CPU)")
    print("  - 线程切换开销大 (上下文切换)")
    print("  - Python GIL 限制: 同一时刻只有 1 个线程执行 Python 代码")

    print("\n协程 (Coroutine / asyncio):")
    print("  - 用户级别的并发")
    print("  - 协作式调度 (程序员通过 await 控制切换)")
    print("  - 伪并行 (单线程,轮流执行)")
    print("  - 切换开销小 (只是函数调用)")
    print("  - 没有 GIL 问题 (本来就是单线程)")


# ========== 协程切换演示 ==========

async def demo_coroutine_switch():
    """
    演示协程如何通过 await 切换
    """
    print("\n" + "="*60)
    print("演示: 协程切换机制")
    print("="*60)

    # 获取当前线程
    thread_id = current_thread().ident
    print(f"\n主线程 ID: {thread_id}")

    async def coroutine_a():
        """协程 A"""
        tid = current_thread().ident
        print(f"\n[协程 A] 开始执行 (线程 ID: {tid})")
        print(f"[协程 A] 执行一些计算...")

        # 遇到 await - 让出控制权
        print(f"[协程 A] 遇到 await asyncio.sleep(0.1) - 让出控制权!")
        await asyncio.sleep(0.1)  # ← 切换点

        # 恢复执行
        tid = current_thread().ident
        print(f"[协程 A] 恢复执行 (线程 ID: {tid})")
        print(f"[协程 A] 完成!")
        return "A done"

    async def coroutine_b():
        """协程 B"""
        # 稍微延迟启动,让 A 先执行
        await asyncio.sleep(0.05)

        tid = current_thread().ident
        print(f"\n[协程 B] 开始执行 (线程 ID: {tid})")
        print(f"[协程 B] 执行一些计算...")

        # 遇到 await - 让出控制权
        print(f"[协程 B] 遇到 await asyncio.sleep(0.1) - 让出控制权!")
        await asyncio.sleep(0.1)  # ← 切换点

        # 恢复执行
        tid = current_thread().ident
        print(f"[协程 B] 恢复执行 (线程 ID: {tid})")
        print(f"[协程 B] 完成!")
        return "B done"

    # 并发运行两个协程
    print("\n启动两个协程 (gather)...")
    results = await asyncio.gather(coroutine_a(), coroutine_b())

    print(f"\n结果: {results}")
    print(f"\n注意: 两个协程的线程 ID 都是 {thread_id} - 同一个线程!")


# ========== 事件循环调度机制 ==========

def explain_event_loop():
    """
    讲解事件循环如何调度协程
    """
    print("\n" + "="*60)
    print("事件循环调度机制")
    print("="*60)

    print("""
asyncio 的核心是事件循环 (Event Loop)，它负责调度所有协程。

事件循环的工作流程：

1. 维护一个任务队列 (Ready Queue)
2. 从队列中取出一个任务 (协程)
3. 运行这个协程,直到遇到 await
4. await 表示"我要等待某个异步操作,先去执行别的"
5. 将当前协程挂起,放入等待队列
6. 继续从就绪队列取下一个任务
7. 当异步操作完成时,将协程重新放回就绪队列
8. 循环往复


伪代码:

    ready_queue = []     # 就绪队列
    waiting_dict = {}    # 等待字典 {future: coroutine}

    while True:
        # 检查是否有等待的操作完成了
        for future, coro in waiting_dict.items():
            if future.is_done():
                ready_queue.append(coro)
                del waiting_dict[future]

        # 取出一个就绪的协程
        if ready_queue:
            coro = ready_queue.pop(0)

            # 运行协程,直到遇到 await
            try:
                future = coro.send(None)  # 恢复协程执行
                # 遇到 await,协程被挂起
                waiting_dict[future] = coro
            except StopIteration:
                # 协程执行完毕
                pass
        else:
            # 没有就绪的任务,休眠一小会儿
            time.sleep(0.001)
    """)


# ========== Approval 时序图详解 ==========

async def demo_approval_timeline():
    """
    用实际代码演示 Approval 的协程切换时序
    """
    print("\n" + "="*60)
    print("Approval 协程切换时序 (实际演示)")
    print("="*60)

    # 模拟 Approval
    request_queue = asyncio.Queue()
    response_future = None

    # 模拟工具协程
    async def tool_coroutine():
        nonlocal response_future

        print("\n[t0] Tool: 调用 approval.request()")
        print("[t1] Tool: 创建 Future")
        response_future = asyncio.Future()

        print("[t2] Tool: 将请求放入队列")
        await request_queue.put({"id": "req-123", "action": "run command"})

        print("[t3] Tool: await future (让出控制权!) ──────┐")
        print("[t4] Tool: (suspended, 协程挂起)")

        # 这里会切换到 soul_coroutine
        result = await response_future  # ← 切换点

        print("[t11] Tool: (resumed, 协程恢复) <────────┘")
        print("[t12] Tool: 执行命令")
        print("[t13] Tool: 返回结果")

        return result

    # 模拟 Soul 协程
    async def soul_coroutine():
        # 等待一下,让 tool 先执行到 await
        await asyncio.sleep(0.01)

        print("\n[t4] Soul: fetch_request() - 从队列获取")
        request = await request_queue.get()  # ← 切换点

        print(f"[t5] Soul: wire_send() - 发送到 UI")
        print(f"[t6] Soul: await wire.wait() (让出控制权!) ─> UI 显示弹窗")
        print(f"[t7] Soul: (suspended, 协程挂起)")

        # 模拟用户点击 (延迟)
        await asyncio.sleep(0.1)  # ← 切换点

        print("\n[t8] Soul: (用户点击了 ✓)")
        print("[t9] Soul: resolve_request()")
        print("[t10] Soul: set_result(True) ───> 唤醒 Tool!")

        # 设置 Future 结果
        response_future.set_result(True)
        # Tool 协程会被重新放入就绪队列

    # 并发运行
    print("\n启动两个协程...")
    result = await asyncio.gather(tool_coroutine(), soul_coroutine())

    print(f"\n最终结果: {result}")


# ========== 正确的时序图 ==========

def show_correct_timeline():
    """
    展示正确的时序图
    """
    print("\n" + "="*60)
    print("正确的时序图")
    print("="*60)

    print("""
Time  Tool Coroutine      Soul Coroutine      Event Loop State
----  ------------------  ------------------  ------------------
t0    request()           (not started)       [Tool: running]
t1    create Future                           [Tool: running]
t2    put to queue                            [Tool: running]
t3    await future ──────┐                    [Tool: suspended]
                          │                   [切换到 Soul]
t4    (suspended)        │ fetch_request()    [Soul: running]
t5                       │ wire_send()        [Soul: running]
t6                       │ await sleep() ───> [Soul: suspended]
                         │                    [等待定时器]
t7                       │ (suspended)        [idle / 其他任务]
t8                       │ (sleep done)       [Soul: ready]
                         │ (resumed)          [Soul: running]
t9                       │ resolve_request()  [Soul: running]
t10                      │ set_result(True)   [Tool: ready]
                         └─────────────────>  [切换到 Tool]
t11   (resumed) <────────┘                    [Tool: running]
t12   execute command                         [Tool: running]
t13   return result                           [Tool: done]


关键点:
1. 只有 1 个线程在运行
2. 同一时刻只有 1 个协程在执行 (Event Loop State)
3. await 是切换点 - 让出控制权给事件循环
4. 事件循环决定下一个运行哪个协程
5. Future.set_result() 会将等待的协程标记为 ready
    """)


# ========== await 的本质 ==========

async def demo_await_mechanism():
    """
    演示 await 的本质
    """
    print("\n" + "="*60)
    print("await 的本质")
    print("="*60)

    print("""
await 关键字做了两件事:

1. 检查右边的对象是否已经完成 (awaitable.done())
   - 如果已完成: 直接获取结果,继续执行
   - 如果未完成: 让出控制权,挂起当前协程

2. 注册回调: 当 awaitable 完成时,唤醒当前协程


伪代码:

    # 协程代码
    result = await some_future

    # 等价于
    if some_future.done():
        result = some_future.result()
    else:
        # 让出控制权
        current_coroutine.suspend()
        # 注册回调
        some_future.add_done_callback(lambda: resume(current_coroutine))
        # 切换到事件循环
        yield some_future
    """)

    print("\n实际演示:")

    async def demo():
        print("\n1. 创建一个 Future")
        future = asyncio.Future()

        print("2. 在另一个协程中设置结果")
        async def setter():
            await asyncio.sleep(0.1)
            print("   [setter] 设置 Future 结果")
            future.set_result("hello")

        asyncio.create_task(setter())

        print("3. await future (会挂起,直到 setter 设置结果)")
        result = await future  # ← 这里会切换到 setter 协程

        print(f"4. 恢复执行,获得结果: {result}")

    await demo()


# ========== asyncio.gather 的工作原理 ==========

async def demo_gather():
    """
    演示 asyncio.gather 如何并发运行多个协程
    """
    print("\n" + "="*60)
    print("asyncio.gather 的工作原理")
    print("="*60)

    print("""
asyncio.gather(coro1, coro2) 做了什么?

1. 将 coro1 和 coro2 都包装成 Task
2. Task 会被立即放入事件循环的就绪队列
3. 事件循环轮流执行这些 Task
4. 当所有 Task 都完成时,gather 返回结果列表


注意:
- 不是同时执行 (单线程!)
- 而是轮流执行 (交错执行)
- 看起来像并发,实际是快速切换
    """)

    print("\n实际演示:")

    async def task1():
        print("  [Task 1] 开始")
        await asyncio.sleep(0.1)  # ← 切换点
        print("  [Task 1] 完成")
        return "result1"

    async def task2():
        print("  [Task 2] 开始")
        await asyncio.sleep(0.05)  # ← 切换点
        print("  [Task 2] 完成")
        return "result2"

    print("\n启动 gather...")
    results = await asyncio.gather(task1(), task2())
    print(f"\n结果: {results}")

    print("\n执行顺序:")
    print("  1. Task 1 开始 → await sleep → 切换")
    print("  2. Task 2 开始 → await sleep → 切换")
    print("  3. Task 2 完成 (0.05s 到了)")
    print("  4. Task 1 完成 (0.1s 到了)")


# ========== 对比: 真正的多线程 ==========

def demo_real_threading():
    """
    对比: 如果用真正的多线程会怎样
    """
    print("\n" + "="*60)
    print("对比: 真正的多线程")
    print("="*60)

    print("""
如果 Approval 使用多线程 (假设):

    import threading

    def tool_thread():
        request_queue.put(request)
        result = response_future.get()  # 阻塞等待
        execute_command()

    def soul_thread():
        request = request_queue.get()   # 阻塞等待
        wire_send(request)
        response = input("批准?")
        response_future.put(True)

    t1 = threading.Thread(target=tool_thread)
    t2 = threading.Thread(target=soul_thread)
    t1.start()
    t2.start()


问题:
1. 线程切换开销大 (OS 级别的上下文切换)
2. 需要线程同步 (锁、信号量等)
3. Python GIL 限制性能
4. 调试困难 (竞态条件)
5. 资源占用高 (每个线程需要独立的栈空间)


asyncio 的优势:
1. 轻量级 (协程只是函数调用)
2. 显式切换 (await 标记,容易理解)
3. 没有竞态条件 (单线程)
4. 可以同时管理成千上万个协程
5. 适合 I/O 密集型任务 (等待网络、磁盘等)
    """)


# ========== 总结 ==========

def summarize():
    """
    总结
    """
    print("\n" + "="*60)
    print("总结")
    print("="*60)

    print("""
回答你的问题:

Q: 以上为什么是 Thread 呀，不应该是协程么?
A: 你说得对! 应该是协程 (Coroutine)，不是线程 (Thread)。
   时序图中用 "Thread" 是不准确的表述,容易造成误解。


Q: 怎么切换的协程啊，靠 await 么？
A: 完全正确! 协程切换完全靠 await 关键字。

   当协程执行到 await 时:
   1. 检查 awaitable 是否已完成
   2. 如果未完成,挂起当前协程
   3. 将控制权交还给事件循环
   4. 事件循环从就绪队列中取出下一个协程
   5. 当 awaitable 完成时,将协程重新标记为就绪
   6. 事件循环会在未来某个时刻恢复这个协程


关键点:
✅ 单线程: 所有协程在同一个线程上运行
✅ 协作式: 必须通过 await 显式让出控制权
✅ 事件循环: 负责调度所有协程
✅ 非抢占: OS 不会强制切换 (不像多线程)
✅ 高效: 切换开销小,适合 I/O 密集型任务


正确的术语:
❌ Tool Thread, Soul Thread
✅ Tool Coroutine, Soul Coroutine
或者
✅ Tool Task, Soul Task (Task 是协程的包装)


类比:
协程就像一群人在玩传球游戏:
- 只有 1 个球 (CPU)
- 拿到球的人可以做事 (执行)
- 做到一半可以主动传球给别人 (await)
- 没有人抢球 (协作式)
- 裁判决定传给谁 (事件循环)
    """)


# ========== 主函数 ==========

async def main():
    """
    主函数: 运行所有演示
    """
    print("="*60)
    print("协程切换机制详解")
    print("="*60)

    # 1. 澄清误区
    explain_thread_vs_coroutine()

    # 2. 演示协程切换
    await demo_coroutine_switch()

    # 3. 讲解事件循环
    explain_event_loop()

    # 4. Approval 时序演示
    await demo_approval_timeline()

    # 5. 正确的时序图
    show_correct_timeline()

    # 6. await 的本质
    await demo_await_mechanism()

    # 7. gather 原理
    await demo_gather()

    # 8. 对比多线程
    demo_real_threading()

    # 9. 总结
    summarize()


if __name__ == "__main__":
    asyncio.run(main())

