#!/usr/bin/env python3
"""
ContextVar 工作机制演示
演示 Wire 注入的底层原理
"""

import asyncio
from contextvars import ContextVar

# ============================================================
# 第1部分: ContextVar 基础概念
# ============================================================

print("=" * 60)
print("第1部分: ContextVar 的定义和初始值")
print("=" * 60)

# 这一行相当于 kimi-cli 中的:
# _current_wire = ContextVar[Wire | None]("current_wire", default=None)

# 创建一个 ContextVar 变量
my_context_var = ContextVar("my_var", default="默认值")

print(f"创建 ContextVar: my_context_var")
print(f"当前值: {my_context_var.get()}")
print(f"说明: 还没有 set() 过,所以返回 default 值")
print()

# ============================================================
# 第2部分: set() 和 get() 操作
# ============================================================

print("=" * 60)
print("第2部分: 使用 set() 注入值")
print("=" * 60)

# 这一行相当于 kimi-cli 中的:
# wire_token = _current_wire.set(wire)

token = my_context_var.set("新值-123")
print(f"执行: token = my_context_var.set('新值-123')")
print(f"返回的 token: {token}")
print(f"当前值: {my_context_var.get()}")
print(f"说明: set() 会返回一个 token,用于后续 reset()")
print()

# ============================================================
# 第3部分: reset() 恢复原值
# ============================================================

print("=" * 60)
print("第3部分: 使用 reset() 恢复原值")
print("=" * 60)

print(f"执行 reset 前: {my_context_var.get()}")
my_context_var.reset(token)
print(f"执行: my_context_var.reset(token)")
print(f"执行 reset 后: {my_context_var.get()}")
print(f"说明: reset() 会恢复到 set() 之前的值")
print()

# ============================================================
# 第4部分: 异步任务隔离 (核心特性)
# ============================================================

print("=" * 60)
print("第4部分: 异步任务之间的隔离")
print("=" * 60)

# 模拟 Wire 的场景
current_wire = ContextVar("current_wire", default=None)


async def simulate_soul_run(soul_id: int, delay: float):
    """模拟 run_soul() 函数"""
    # 模拟创建 Wire 并注入
    wire_instance = f"Wire-{soul_id}"

    print(f"[Soul {soul_id}] 启动")
    print(f"[Soul {soul_id}] 注入前: {current_wire.get()}")

    # 相当于: wire_token = _current_wire.set(wire)
    token = current_wire.set(wire_instance)
    print(f"[Soul {soul_id}] 注入 Wire: {wire_instance}")
    print(f"[Soul {soul_id}] 注入后: {current_wire.get()}")

    try:
        # 模拟 Soul 运行
        await asyncio.sleep(delay)

        # 模拟在 Soul 内部调用 wire_send()
        print(f"[Soul {soul_id}] 内部调用 wire_send()")
        print(f"[Soul {soul_id}] 获取到的 Wire: {current_wire.get()}")

    finally:
        # 相当于: _current_wire.reset(wire_token)
        print(f"[Soul {soul_id}] 清理,执行 reset()")
        current_wire.reset(token)
        print(f"[Soul {soul_id}] reset 后: {current_wire.get()}")


async def demo_concurrent_souls():
    """演示多个 Soul 并发运行时的隔离"""
    print("\n启动两个并发的 Soul 任务:")
    print("-" * 60)

    # 同时启动两个 Soul
    task1 = asyncio.create_task(simulate_soul_run(soul_id=1, delay=0.5))
    task2 = asyncio.create_task(simulate_soul_run(soul_id=2, delay=0.3))

    await asyncio.gather(task1, task2)

    print("-" * 60)
    print(f"所有任务完成后,全局值: {current_wire.get()}")


# 运行演示
asyncio.run(demo_concurrent_souls())

# ============================================================
# 第5部分: 嵌套场景演示
# ============================================================

print("\n" + "=" * 60)
print("第5部分: 嵌套 set/reset 场景")
print("=" * 60)

nested_var = ContextVar("nested", default="初始值")

print(f"初始: {nested_var.get()}")

token1 = nested_var.set("第1层")
print(f"第1次 set: {nested_var.get()}")

token2 = nested_var.set("第2层")
print(f"第2次 set: {nested_var.get()}")

token3 = nested_var.set("第3层")
print(f"第3次 set: {nested_var.get()}")

print("\n开始 reset:")
nested_var.reset(token3)
print(f"reset token3: {nested_var.get()}")

nested_var.reset(token2)
print(f"reset token2: {nested_var.get()}")

nested_var.reset(token1)
print(f"reset token1: {nested_var.get()}")

# ============================================================
# 第6部分: 实际 kimi-cli 中的流程
# ============================================================

print("\n" + "=" * 60)
print("第6部分: 模拟 kimi-cli 的完整流程")
print("=" * 60)


class MockWire:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return f"Wire({self.name})"


_mock_wire = ContextVar("mock_wire", default=None)


def mock_wire_send(msg: str):
    """模拟 wire_send() 函数"""
    wire = _mock_wire.get()
    if wire is None:
        raise RuntimeError("Wire 未设置!")
    print(f"  📤 [wire_send] 通过 {wire} 发送: {msg}")


async def mock_run_soul(user_input: str):
    """模拟 run_soul() 函数"""
    print(f"\n🚀 run_soul() 启动")
    print(f"   用户输入: {user_input}")

    # 1. 创建 Wire
    wire = MockWire("主 Wire")
    print(f"   1️⃣ 创建 Wire: {wire}")

    # 2. 注入到 ContextVar
    wire_token = _mock_wire.set(wire)
    print(f"   2️⃣ 注入 Wire 到 ContextVar")
    print(f"   3️⃣ 当前可获取的 Wire: {_mock_wire.get()}")

    try:
        # 3. 启动 Soul 循环 (在 Soul 内部会调用 wire_send)
        print(f"\n   4️⃣ Soul 循环开始...")
        await mock_soul_loop(user_input)

    finally:
        # 4. 清理
        print(f"\n   🧹 清理阶段:")
        print(f"      执行 reset(wire_token)")
        _mock_wire.reset(wire_token)
        print(f"      reset 后: {_mock_wire.get()}")


async def mock_soul_loop(user_input: str):
    """模拟 Soul 内部循环"""
    # Soul 内部调用 wire_send (不需要传递 wire 参数!)
    mock_wire_send(f"TurnBegin: {user_input}")

    await asyncio.sleep(0.1)
    mock_wire_send("TextPart: 你好!")

    await asyncio.sleep(0.1)
    mock_wire_send("TurnEnd")


# 运行模拟
print("\n测试在 Soul 外部调用 wire_send():")
try:
    mock_wire_send("这应该失败")
except RuntimeError as e:
    print(f"  ❌ 预期错误: {e}")

print("\n现在通过 run_soul() 启动:")
asyncio.run(mock_run_soul("你好,世界!"))

print("\n" + "=" * 60)
print("演示结束")
print("=" * 60)

