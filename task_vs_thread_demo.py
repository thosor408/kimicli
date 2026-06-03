#!/usr/bin/env python3
"""
asyncio.create_task() vs threading.Thread() 对比演示
回答: create_task 创建的是协程任务,不是线程!
"""

import asyncio
import threading
import time
import os

print("=" * 70)
print("第1部分: asyncio.create_task() 创建协程")
print("=" * 70)

async def async_worker(worker_id: int):
    """异步协程任务"""
    print(f"[协程 {worker_id}] 启动")
    print(f"  - 线程 ID: {threading.get_ident()}")
    print(f"  - 进程 ID: {os.getpid()}")

    await asyncio.sleep(0.1)  # 模拟异步 I/O

    print(f"[协程 {worker_id}] 完成")
    return f"协程 {worker_id} 的结果"


async def demo_create_task():
    """演示 asyncio.create_task()"""
    print(f"\n主协程运行在:")
    print(f"  - 线程 ID: {threading.get_ident()}")
    print(f"  - 进程 ID: {os.getpid()}")
    print()

    # 创建多个协程任务
    print("创建 3 个协程任务 (使用 asyncio.create_task):")
    task1 = asyncio.create_task(async_worker(1))
    task2 = asyncio.create_task(async_worker(2))
    task3 = asyncio.create_task(async_worker(3))

    print(f"\n任务类型: {type(task1)}")  # <class 'asyncio.Task'>
    print(f"任务对象: {task1}\n")

    # 等待所有任务完成
    results = await asyncio.gather(task1, task2, task3)
    print(f"\n所有任务完成,结果: {results}")
    print(f"\n⚠️ 注意: 所有协程都运行在**同一个线程**上!")


print("\n运行演示:")
asyncio.run(demo_create_task())

# ============================================================

print("\n" + "=" * 70)
print("第2部分: threading.Thread() 创建线程 (对比)")
print("=" * 70)


def sync_worker(worker_id: int):
    """同步线程任务"""
    print(f"[线程 {worker_id}] 启动")
    print(f"  - 线程 ID: {threading.get_ident()}")
    print(f"  - 进程 ID: {os.getpid()}")

    time.sleep(0.1)  # 模拟阻塞 I/O

    print(f"[线程 {worker_id}] 完成")


def demo_create_thread():
    """演示 threading.Thread()"""
    print(f"\n主线程运行在:")
    print(f"  - 线程 ID: {threading.get_ident()}")
    print(f"  - 进程 ID: {os.getpid()}")
    print()

    # 创建多个线程
    print("创建 3 个线程 (使用 threading.Thread):")
    thread1 = threading.Thread(target=sync_worker, args=(1,))
    thread2 = threading.Thread(target=sync_worker, args=(2,))
    thread3 = threading.Thread(target=sync_worker, args=(3,))

    print(f"\n线程类型: {type(thread1)}")  # <class 'threading.Thread'>
    print(f"线程对象: {thread1}\n")

    # 启动所有线程
    thread1.start()
    thread2.start()
    thread3.start()

    # 等待所有线程完成
    thread1.join()
    thread2.join()
    thread3.join()

    print(f"\n所有线程完成")
    print(f"\n⚠️ 注意: 每个线程都运行在**不同的操作系统线程**上!")


print("\n运行演示:")
demo_create_thread()

# ============================================================

print("\n" + "=" * 70)
print("第3部分: 性能对比 - 创建大量任务")
print("=" * 70)


async def measure_coroutines(count: int):
    """测量创建和运行大量协程的时间"""
    start = time.time()

    async def noop():
        await asyncio.sleep(0)

    tasks = [asyncio.create_task(noop()) for _ in range(count)]
    await asyncio.gather(*tasks)

    elapsed = time.time() - start
    print(f"创建并运行 {count:,} 个协程: {elapsed:.4f} 秒")


def measure_threads(count: int):
    """测量创建和运行大量线程的时间 (会失败!)"""
    start = time.time()

    def noop():
        time.sleep(0.001)

    try:
        threads = [threading.Thread(target=noop) for _ in range(count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        elapsed = time.time() - start
        print(f"创建并运行 {count:,} 个线程: {elapsed:.4f} 秒")
    except Exception as e:
        print(f"❌ 创建 {count:,} 个线程失败: {e}")


print("\n协程测试:")
asyncio.run(measure_coroutines(10000))  # 1万个协程 - 轻松!

print("\n线程测试:")
measure_threads(100)  # 只测 100 个线程
print("⚠️ 线程远比协程重,创建 1 万个线程会耗尽系统资源!")

# ============================================================

print("\n" + "=" * 70)
print("第4部分: kimi-cli 中的实际用法")
print("=" * 70)


class MockWire:
    def __init__(self, name):
        self.name = name


class MockSoul:
    async def run(self, input_text):
        print(f"  Soul 处理: {input_text}")
        print(f"  运行在线程: {threading.get_ident()}")
        await asyncio.sleep(0.1)


async def mock_ui_loop(wire):
    print(f"  UI 循环启动")
    print(f"  运行在线程: {threading.get_ident()}")
    await asyncio.sleep(0.2)


async def mock_run_soul(soul, user_input):
    """模拟 kimi-cli 的 run_soul 函数"""
    print(f"\n📍 run_soul() 启动")
    print(f"主线程 ID: {threading.get_ident()}\n")

    wire = MockWire("主 Wire")

    # 创建两个协程任务 (不是线程!)
    print("创建两个协程任务:")
    ui_task = asyncio.create_task(mock_ui_loop(wire))
    print(f"  1. UI 任务: {type(ui_task)} - {ui_task}")

    soul_task = asyncio.create_task(soul.run(user_input))
    print(f"  2. Soul 任务: {type(soul_task)} - {soul_task}")

    print(f"\n⚠️ 两个任务都是协程 (Task),运行在**同一个线程**上!\n")

    # 等待任务完成
    await asyncio.gather(ui_task, soul_task)

    print(f"\n所有任务完成")


print("\n模拟 kimi-cli 的 run_soul:")
soul = MockSoul()
asyncio.run(mock_run_soul(soul, "你好,世界!"))

# ============================================================

print("\n" + "=" * 70)
print("总结")
print("=" * 70)

summary = """
1. asyncio.create_task(coro) 创建的是 **协程任务 (Task)**,不是线程!

2. 协程任务的特点:
   ✅ 轻量级 - 可以轻松创建数万个
   ✅ 运行在同一个线程上 - 由事件循环调度
   ✅ 通过 await 主动让出控制权
   ✅ 内存开销小 (~几KB)

3. 线程的特点:
   ❌ 重量级 - 通常只能创建几百个
   ❌ 每个线程都是操作系统线程
   ❌ 由操作系统调度 (抢占式)
   ❌ 内存开销大 (~1MB 栈空间)

4. 在 kimi-cli 中:
   - asyncio.create_task(ui_loop_fn(wire))  ← 创建协程
   - asyncio.create_task(soul.run(input))   ← 创建协程
   - 两个协程运行在同一个线程上,通过事件循环协作

5. 类比:
   - 协程 = 轻量级的"虚拟线程"
   - 一个线程可以运行成千上万个协程
   - 就像一个 CPU 核心可以运行多个进程一样

6. 何时使用协程 vs 线程:
   ✅ 协程 (asyncio.create_task):
      - I/O 密集型任务 (网络请求、文件读写)
      - 需要大量并发
      - 已有异步库支持

   ✅ 线程 (threading.Thread):
      - CPU 密集型任务 (但 Python 有 GIL 限制)
      - 必须使用阻塞的同步库
      - 并发数量较少

   ✅ 进程 (multiprocessing.Process):
      - CPU 密集型任务 (绕过 GIL)
      - 需要真正的并行计算
"""

print(summary)

# ============================================================

print("\n" + "=" * 70)
print("附加演示: 事件循环调度可视化")
print("=" * 70)


async def visualize_scheduling():
    """可视化事件循环如何调度协程"""

    async def task_a():
        print("Task A: 步骤 1")
        await asyncio.sleep(0)  # 让出控制权
        print("Task A: 步骤 2")
        await asyncio.sleep(0)
        print("Task A: 步骤 3")

    async def task_b():
        print("Task B: 步骤 1")
        await asyncio.sleep(0)  # 让出控制权
        print("Task B: 步骤 2")
        await asyncio.sleep(0)
        print("Task B: 步骤 3")

    print("\n创建两个协程,看它们如何交替执行:")
    print("-" * 50)

    t1 = asyncio.create_task(task_a())
    t2 = asyncio.create_task(task_b())

    await asyncio.gather(t1, t2)

    print("-" * 50)
    print("注意: 两个任务交替执行,但都在同一个线程上!")
    print(f"线程 ID: {threading.get_ident()}")


asyncio.run(visualize_scheduling())

print("\n" + "=" * 70)
print("演示结束")
print("=" * 70)

