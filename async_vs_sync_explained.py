#!/usr/bin/env python3
"""
详细讲解 Python 的同步 vs 异步
解答: 为什么 Session.create() 要用 async/await?
"""

import asyncio
import threading
import time

print("=" * 70)
print("第1部分: 同步 vs 异步的本质区别")
print("=" * 70)

print("""
你的困惑很正常! 让我们从本质讲起:

关键点:
1. Python 确实是单线程执行 (在一个线程内)
2. 但异步不是为了"并行执行",而是为了"不阻塞"
3. await 的作用是"让出控制权",让其他协程有机会运行
""")

# ============================================================
# 场景1: 同步代码 - 阻塞式
# ============================================================

print("\n" + "=" * 70)
print("场景1: 同步代码 - 阻塞式 (传统方式)")
print("=" * 70)

def sync_task(name, duration):
    """同步任务 - 会阻塞"""
    print(f"  [{name}] 开始执行 (线程: {threading.get_ident()})")
    time.sleep(duration)  # ⚠️ 阻塞! 整个程序停在这里
    print(f"  [{name}] 完成")
    return f"{name}_result"

print("\n执行3个同步任务:")
start = time.time()

# 顺序执行,每个任务都阻塞
result1 = sync_task("任务1", 0.5)
result2 = sync_task("任务2", 0.5)
result3 = sync_task("任务3", 0.5)

elapsed = time.time() - start
print(f"\n总耗时: {elapsed:.2f} 秒")
print(f"说明: 任务1 阻塞 0.5秒 → 任务2 阻塞 0.5秒 → 任务3 阻塞 0.5秒")
print(f"      总计: 0.5 + 0.5 + 0.5 = 1.5 秒")

# ============================================================
# 场景2: 异步代码 - 非阻塞式
# ============================================================

print("\n" + "=" * 70)
print("场景2: 异步代码 - 非阻塞式 (协作式)")
print("=" * 70)

async def async_task(name, duration):
    """异步任务 - 不阻塞"""
    print(f"  [{name}] 开始执行 (线程: {threading.get_ident()})")
    await asyncio.sleep(duration)  # ✅ 不阻塞! 让出控制权
    print(f"  [{name}] 完成")
    return f"{name}_result"

async def run_async_tasks():
    print("\n并发执行3个异步任务:")
    start = time.time()

    # 同时启动3个任务 (不等待)
    task1 = asyncio.create_task(async_task("任务1", 0.5))
    task2 = asyncio.create_task(async_task("任务2", 0.5))
    task3 = asyncio.create_task(async_task("任务3", 0.5))

    # 等待所有任务完成
    results = await asyncio.gather(task1, task2, task3)

    elapsed = time.time() - start
    print(f"\n总耗时: {elapsed:.2f} 秒")
    print(f"说明: 3个任务同时等待,事件循环在它们之间切换")
    print(f"      总计: max(0.5, 0.5, 0.5) ≈ 0.5 秒")
    print(f"      ⚠️ 注意: 虽然快了,但仍然是单线程!")

asyncio.run(run_async_tasks())

# ============================================================
# 场景3: 单个 await - 看起来像同步
# ============================================================

print("\n" + "=" * 70)
print("场景3: 单个 await - 看起来像同步 (你的困惑点!)")
print("=" * 70)

async def single_await_example():
    """单个 await 看起来像同步执行"""
    print("\n执行流程:")

    print("1. 开始")

    # 这看起来和同步代码没区别
    result = await async_task("Session.create", 0.5)

    print(f"2. 拿到结果: {result}")
    print("3. 继续执行后续代码")

    print("\n疑问: 这不就是顺序执行吗? 为什么要用 async/await?")

asyncio.run(single_await_example())

# ============================================================
# 核心答案: 为什么 Session.create() 要用 async?
# ============================================================

print("\n" + "=" * 70)
print("核心答案: 为什么 Session.create() 要用 async/await?")
print("=" * 70)

print("""
答案有3个层次:

【层次1: 历史原因 - 调用链要求】
--------------------------------------
Session.create() 内部调用了异步函数:

  async def create(...):
      session = Session(...)
      await session.refresh()  ← 这里调用了异步方法!
      return session

  async def refresh(self):
      async for record in self.wire_file.iter_records():  ← 异步迭代
          ...

规则: 如果函数内部有 await,函数必须是 async
      如果调用 async 函数,必须用 await

【层次2: 设计原因 - 为了可组合性】
--------------------------------------
即使 Session.create() 现在看起来是"顺序执行",
但它可以被用在并发场景中:

  async def create_multiple_sessions():
      # 同时创建多个 session (并发!)
      sessions = await asyncio.gather(
          Session.create(work_dir1),
          Session.create(work_dir2),
          Session.create(work_dir3),
      )

如果 Session.create() 是同步的,就无法并发了!

【层次3: 架构原因 - 整体一致性】
--------------------------------------
kimi-cli 的架构是异步的:
  - run_soul() 是异步
  - Soul.run() 是异步
  - UI 循环是异步
  - LLM 调用是异步

所有组件都用异步,保持一致性,避免混用导致的问题。
""")

# ============================================================
# 场景4: 混用同步和异步的问题
# ============================================================

print("\n" + "=" * 70)
print("场景4: 混用同步和异步的问题")
print("=" * 70)

# 错误示例1: 在异步函数中调用同步阻塞代码
async def bad_async_function():
    """不好的异步函数 - 使用同步阻塞"""
    print("\n❌ 不好的做法:")
    print("  async def bad_async_function():")
    print("      time.sleep(1)  ← 阻塞整个事件循环!")
    print("      return result")
    print("\n  问题: time.sleep() 会阻塞整个事件循环,")
    print("        其他协程都无法运行!")

# 正确示例: 使用异步版本
async def good_async_function():
    """好的异步函数 - 使用异步等待"""
    print("\n✅ 好的做法:")
    print("  async def good_async_function():")
    print("      await asyncio.sleep(1)  ← 让出控制权!")
    print("      return result")
    print("\n  好处: asyncio.sleep() 不阻塞,")
    print("        事件循环可以运行其他协程!")

asyncio.run(bad_async_function())
asyncio.run(good_async_function())

# ============================================================
# 场景5: 实际对比 - I/O 密集型任务
# ============================================================

print("\n" + "=" * 70)
print("场景5: 实际对比 - 文件 I/O 操作")
print("=" * 70)

import tempfile
from pathlib import Path

# 同步版本
def sync_read_files():
    """同步读取多个文件"""
    print("\n同步版本:")
    start = time.time()

    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建3个文件
        files = []
        for i in range(3):
            path = Path(tmpdir) / f"file{i}.txt"
            path.write_text("x" * 1000000)  # 1MB 数据
            files.append(path)

        # 同步读取 (阻塞式)
        for i, path in enumerate(files):
            print(f"  读取文件 {i}...")
            content = path.read_text()  # 阻塞!
            print(f"  文件 {i} 读取完成")

    elapsed = time.time() - start
    print(f"总耗时: {elapsed:.3f} 秒")

# 异步版本
async def async_read_files():
    """异步读取多个文件"""
    print("\n异步版本:")
    start = time.time()

    import aiofiles  # 异步文件库

    with tempfile.TemporaryDirectory() as tmpdir:
        # 创建3个文件
        files = []
        for i in range(3):
            path = Path(tmpdir) / f"file{i}.txt"
            path.write_text("x" * 1000000)
            files.append(path)

        # 异步读取 (并发式)
        async def read_file(i, path):
            print(f"  读取文件 {i}...")
            async with aiofiles.open(path, 'r') as f:
                content = await f.read()  # 不阻塞!
            print(f"  文件 {i} 读取完成")

        # 并发读取所有文件
        await asyncio.gather(*[
            read_file(i, path) for i, path in enumerate(files)
        ])

    elapsed = time.time() - start
    print(f"总耗时: {elapsed:.3f} 秒")

sync_read_files()
try:
    asyncio.run(async_read_files())
except ImportError:
    print("\n(跳过异步版本 - 需要安装 aiofiles)")

# ============================================================
# 核心概念总结
# ============================================================

print("\n" + "=" * 70)
print("核心概念总结")
print("=" * 70)

summary = """
1. **单线程 ≠ 只能顺序执行**
   - 单线程可以并发执行多个协程
   - 通过事件循环在协程间切换
   - 就像一个人可以同时"等"多件事

2. **await 的本质**
   - 不是"等待完成",而是"让出控制权"
   - 告诉事件循环: "我要等了,你去干别的吧"
   - 事件循环可以运行其他协程

3. **同步 vs 异步的区别**
   ┌─────────────────┬───────────────┬───────────────┐
   │                 │   同步        │    异步       │
   ├─────────────────┼───────────────┼───────────────┤
   │ 阻塞式 I/O      │ time.sleep()  │asyncio.sleep()│
   │ 文件读取        │ open().read() │aiofiles.open()│
   │ 网络请求        │ requests.get()│aiohttp.get()  │
   │ 等待时          │ 程序停住      │ 可以干别的    │
   └─────────────────┴───────────────┴───────────────┘

4. **为什么 Session.create() 用 async?**
   - 内部调用了 async 函数 (refresh)
   - 保持架构一致性 (整个 kimi-cli 是异步的)
   - 支持并发场景 (可以同时创建多个 session)
   - 即使单个调用看起来像同步,但这样设计更灵活

5. **类比理解**
   【同步】= 排队买咖啡
   - 你站在柜台前等咖啡做好 (阻塞)
   - 后面的人只能等你 (浪费时间)

   【异步】= 拿号等咖啡
   - 你拿号后可以坐下刷手机 (让出控制权)
   - 店员可以同时做多杯咖啡 (并发)
   - 咖啡好了叫号你再去拿 (await 完成)

6. **记忆口诀**
   同步代码像排队,
   一个完了下一个。
   异步代码像拿号,
   同时等待效率高!

   虽然都是单线程,
   协程切换不阻塞。
   await 就是让出去,
   事件循环来调度!
"""

print(summary)

# ============================================================
# 实战演示: 事件循环的工作原理
# ============================================================

print("\n" + "=" * 70)
print("实战演示: 事件循环如何在协程间切换")
print("=" * 70)

async def visualize_event_loop():
    """可视化事件循环的工作"""

    async def task(name, steps):
        for step in range(steps):
            print(f"  [{name}] 步骤 {step + 1}")
            await asyncio.sleep(0)  # 让出控制权

    print("\n创建3个协程,观察它们如何交替执行:")
    print("-" * 70)

    await asyncio.gather(
        task("协程A", 3),
        task("协程B", 3),
        task("协程C", 3),
    )

    print("-" * 70)
    print("观察: 协程们交替执行,不是A完成后才执行B")
    print("      这就是事件循环的调度!")

asyncio.run(visualize_event_loop())

print("\n" + "=" * 70)
print("演示结束 - 希望你现在理解了!")
print("=" * 70)

