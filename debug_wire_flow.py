#!/usr/bin/env python
"""
调试脚本：跟踪 CLI 启动和 Wire 通信的完整过程 (支持工具调用)

使用方法：
  python debug_wire_flow.py

在 PyCharm 中调试：
  1. 右键此文件 → Debug 'debug_wire_flow'
  2. 在关键位置设置断点（见下方断点列表）
  3. 按 F9 (或 Fn+F9) 快速步进

注意：
  默认情况下，大部分辅助输出已被注释以减少干扰。
  如需查看完整指南，请在文件中找到对应的 print() 语句并取消注释。

⭐ 调试工具调用:
  - 已配置 --yolo 参数自动批准工具调用
  - 默认指令会调用 write 工具创建文件
  - 你可以在 TEST_SCENARIOS 中切换不同的测试场景
"""
import logging
import sys
from io import StringIO
from pathlib import Path

# 添加 src 到 Python 路径
src_path = Path(__file__).parent / "src"
sys.path.insert(0, str(src_path))

# ============================================================================
# 启用详细日志，追踪完整流程
# ============================================================================
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(name)s] %(levelname)s: %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
    ]
)

# 为特定模块启用 DEBUG 日志
for module in [
    'kimi_cli.cli',
    'kimi_cli.app',
    'kimi_cli.soul',
    'kimi_cli.wire',
    'kimi_cli.ui.shell',
]:
    logging.getLogger(module).setLevel(logging.DEBUG)

# ============================================================================
# 测试场景配置 - 选择要调试的场景
# ============================================================================

TEST_SCENARIOS = {
    "write_file": {
        "description": "创建文件 (调用 write 工具)",
        "command": "在当前目录创建一个名为 test.txt 的文件,内容是 Hello World",
    },
    "read_file": {
        "description": "读取文件 (调用 read_file 工具)",
        "command": "读取 README.md 文件的前 20 行",
    },
    "list_dir": {
        "description": "列出目录 (调用 list_dir 工具)",
        "command": "列出 src/kimi_cli 目录下的所有文件和子目录",
    },
    "grep_search": {
        "description": "搜索代码 (调用 grep_search 工具)",
        "command": "在项目中搜索所有包含 'wire_send' 的文件",
    },
    "run_command": {
        "description": "执行命令 (调用 run_terminal_cmd 工具)",
        "command": "执行 ls -la 命令查看当前目录",
    },
    "multi_step": {
        "description": "多步骤任务 (调用多个工具)",
        "command": "创建一个 demo.py 文件,写入 print('hello'),然后执行它",
    },
    "simple": {
        "description": "简单对话 (不调用工具)",
        "command": "你好,介绍一下你自己",
    },
}

# 选择要使用的场景
ACTIVE_SCENARIO = "write_file"  # 修改这里来切换场景

# ============================================================================
# 监控 Wire 通信的自定义工具
# ============================================================================

class WireDebugger:
    """用于监控 Wire 消息流的调试工具"""

    def __init__(self):
        self.message_count = 0
        self.message_history = []

    def track_message(self, direction, msg_type, msg):
        """记录消息流"""
        self.message_count += 1
        record = {
            'id': self.message_count,
            'direction': direction,  # 'send' 或 'receive'
            'type': type(msg).__name__,
            'msg': msg,
        }
        self.message_history.append(record)

        print(f"\n{'='*80}")
        print(f"[Wire Message #{self.message_count}] {direction.upper()}")
        print(f"{'='*80}")
        print(f"Type: {record['type']}")
        print(f"Content: {msg}")
        print(f"{'='*80}\n")

    def print_summary(self):
        """打印消息统计"""
        print("\n" + "="*80)
        print("WIRE 消息统计")
        print("="*80)
        for record in self.message_history:
            print(f"#{record['id']:3d} | {record['direction']:7s} | {record['type']:20s}")
        print(f"\n总计: {self.message_count} 条消息\n")


wire_debugger = WireDebugger()


# ============================================================================
# Monkey-patch 用于追踪 Wire 调用
# ============================================================================

def setup_wire_tracing():
    """为 Wire 的关键函数添加追踪"""
    from kimi_cli.soul import wire_send as original_wire_send
    from kimi_cli import soul as soul_module

    original_send = original_wire_send

    def traced_wire_send(msg):
        """追踪 wire_send 调用"""
        wire_debugger.track_message('send', type(msg).__name__, msg)
        return original_send(msg)

    # 替换全局的 wire_send
    soul_module.wire_send = traced_wire_send

    print("\n✓ Wire 追踪已启用\n")


# ============================================================================
# 关键断点位置
# ============================================================================

BREAKPOINT_GUIDE = """
================================================================================
关键调试位置（在 PyCharm 中设置断点）
================================================================================

1. CLI 启动阶段
   └─ src/kimi_cli/cli/__init__.py:main()
      │ 设置断点: 行 ~700-750 (cli() 函数入口)
      └─ 查看: sys.argv, 命令行参数解析

2. KimiCLI 创建阶段
   └─ src/kimi_cli/app.py:KimiCLI.create()
      │ 设置断点: 行 ~30-50 (create 方法)
      │ 查看: config, llm 初始化
      └─ 设置断点: 行 ~50-80 (return KimiCLI(...))
         查看: 已初始化的 soul, runtime

3. 会话和 Wire 文件初始化
   └─ src/kimi_cli/app.py:KimiCLI.create()
      │ 设置断点: 行 ~60-70 (Session.create())
      │ 查看: session 对象, context_file, wire_file 路径
      └─ 输出: ~= ~/.kimi/sessions/<hash>/<session-id>/

4. UI (Shell) 创建
   └─ src/kimi_cli/ui/shell/__init__.py:Shell.__init__()
      │ 设置断点: 行 ~35-50
      │ 查看: soul 引用, available_slash_commands 初始化
      └─ 设置断点: src/kimi_cli/ui/shell/__init__.py:Shell.run()
         查看: 交互循环开始

5. 用户输入处理
   └─ src/kimi_cli/ui/shell/__init__.py:Shell.run()
      │ 设置断点: 行 ~85-100 (prompt_session.prompt())
      └─ 查看: user_input 值

6. Soul 命令执行
   └─ src/kimi_cli/ui/shell/__init__.py:Shell.run_soul_command()
      │ 设置断点: 行 ~218 (方法入口)
      │ 设置断点: 行 ~238-250 (await run_soul(...))
      │ 查看: cancel_event, wire 参数
      └─ 设置断点: 行 ~240 (lambda wire: visualize(...))
         查看: 创建 UI 循环函数

7. Wire 创建和连接
   └─ src/kimi_cli/soul/__init__.py:run_soul()
      │ 设置断点: 行 ~176 (wire = Wire(...))
      │ 查看: wire 对象初始化, file_backend 设置
      │ 设置断点: 行 ~177 (_current_wire.set(wire))
      │ 查看: ContextVar 设置
      └─ 设置断点: 行 ~180 (ui_task = asyncio.create_task(...))
         查看: UI 循环任务创建

8. Soul 运行
   └─ src/kimi_cli/soul/__init__.py:run_soul()
      │ 设置断点: 行 ~183 (soul_task = asyncio.create_task(...))
      └─ 查看: Soul 任务创建

9. Wire 消息流
   ├─ Soul 端发送
   │  └─ src/kimi_cli/soul/kimisoul.py:run()
   │     │ 设置断点: 行 ~241 (wire_send(TurnBegin(...)))
   │     │ 设置断点: 行 ~261 (await self._turn(...))
   │     └─ 设置断点: 行 ~263 (wire_send(TurnEnd()))
   │
   └─ UI 端接收
      └─ src/kimi_cli/ui/shell/visualize.py:visualize()
         │ 设置断点: 行 ~100+ (async for msg in wire)
         │ 或 设置断点: (msg = await wire.receive())
         └─ 查看: msg 类型和内容

10. Wire 关闭
    └─ src/kimi_cli/soul/__init__.py:run_soul()
       │ 设置断点: 行 ~208 (wire.shutdown())
       │ 设置断点: 行 ~209 (await wire.join())
       └─ 查看: 清理过程

================================================================================
"""

# print(BREAKPOINT_GUIDE)  # 已注释：太长，影响调试输出


# ============================================================================
# 调试流程的简单示例
# ============================================================================

def demo_wire_flow():
    """演示 Wire 通信流程"""
    # 获取当前场景
    scenario = TEST_SCENARIOS[ACTIVE_SCENARIO]

    print("\n" + "="*80)
    print("开始演示 CLI 启动和 Wire 通信流程")
    print("="*80)
    print(f"📋 当前场景: {ACTIVE_SCENARIO}")
    print(f"📝 场景描述: {scenario['description']}")
    print(f"💬 测试指令: {scenario['command']}")
    print("="*80 + "\n")

    # 启用 Wire 追踪
    setup_wire_tracing()

    # ========================================================================
    # 模拟 CLI 参数 - 配置为调用工具
    # ========================================================================
    #
    # 参数说明:
    #   --print: 使用 print UI 模式 (非交互式,适合调试)
    #   --yolo: 自动批准所有工具调用 (不需要手动审批)
    #
    # 💡 提示: 修改顶部的 ACTIVE_SCENARIO 变量来切换不同的测试场景
    # ========================================================================

    sys.argv = ["kimi", "--print", "--yolo"]
    sys.stdin = StringIO(scenario['command'] + "\n")

    print("→ 启动 CLI...\n")

    # 导入并运行 CLI
    from kimi_cli.cli import cli

    try:
        exit_code = cli()
        print(f"\n✓ CLI 完成，退出码: {exit_code}")
    except Exception as e:
        print(f"\n✗ CLI 出错: {e}")
        import traceback
        traceback.print_exc()

    # 打印统计信息
    wire_debugger.print_summary()


# ============================================================================
# 交互式调试模式
# ============================================================================

def interactive_debug():
    """交互式调试模式"""
    print("\n" + "="*80)
    print("交互式调试模式")
    print("="*80 + "\n")

    print("选择模式:")
    print("  1. 完整演示（一键运行整个流程）")
    print("  2. 手动调试（自己设置断点然后 Debug）")
    print("  3. 只启用日志（运行时查看完整日志）")
    print()

    # 在脚本中自动选择模式
    mode = "1"  # 默认选择演示模式

    if mode == "1":
        demo_wire_flow()
    elif mode == "2":
        print("提示: 在 PyCharm 中：")
        print("  1. 右键此文件 → Debug 'debug_wire_flow'")
        print("  2. 参考上方的断点指南设置断点")
        print("  3. 按 F9 (或 Fn+F9) 单步执行")
        print("  4. 观察 Variables 面板中的变量")
        print("\n按 Enter 继续...")
        input()
        demo_wire_flow()
    elif mode == "3":
        scenario = TEST_SCENARIOS[ACTIVE_SCENARIO]
        print("运行完整流程（仅启用日志）...")
        print(f"场景: {scenario['description']}\n")
        sys.argv = ["kimi", "--print", "--yolo"]
        sys.stdin = StringIO(scenario['command'] + "\n")
        from kimi_cli.cli import cli
        try:
            cli()
        except Exception as e:
            print(f"Error: {e}")


# ============================================================================
# 快速调试检查清单
# ============================================================================

CHECKLIST = """
================================================================================
快速调试检查清单
================================================================================

□ 步骤 1: 理解架构
  → 读这些文件的顶部注释:
    - src/kimi_cli/cli/__init__.py
    - src/kimi_cli/app.py
    - src/kimi_cli/soul/__init__.py
    - src/kimi_cli/wire/__init__.py

□ 步骤 2: 运行此脚本
  $ python debug_wire_flow.py

□ 步骤 3: 设置关键断点（见上方列表）

□ 步骤 4: 在调试器中观察这些变量：
  在 Variables 面板中查看：
  - wire: Wire 对象
  - soul: Soul 对象
  - ui_task: UI 循环任务
  - soul_task: Soul 任务
  - msg: Wire 消息内容

□ 步骤 5: 跟踪消息流
  查看 Console 中的 Wire 消息输出
  或在 visualize.py 中设置 breakpoint()

□ 步骤 6: 导出日志
  $ python debug_wire_flow.py > debug_log.txt 2>&1

□ 步骤 7: 分析 Wire 文件
  $ cat ~/.kimi/sessions/*/*/wire.jsonl | jq '.'

================================================================================
"""

# print(CHECKLIST)  # 已注释：太长，影响调试输出


# ============================================================================
# 数据流可视化
# ============================================================================

DATA_FLOW = """
================================================================================
数据流可视化
================================================================================

[CLI 启动] sys.argv = ["kimi", "--print"]
    │
    ├─→ cli() 函数
    │   ├─→ KimiCLI.create()  ← 调试点 1
    │   │   ├─→ 加载配置
    │   │   ├─→ 创建 LLM
    │   │   ├─→ 创建 Session  ← 调试点 2
    │   │   │   └─→ session.wire_file = "~/.kimi/sessions/.../wire.jsonl"
    │   │   └─→ 返回 KimiCLI 对象
    │   │
    │   └─→ KimiCLI.run()
    │       ├─→ 创建 Shell UI  ← 调试点 3
    │       └─→ Shell.run()
    │           └─→ 交互循环
    │               └─→ user_input = "你好"  ← 调试点 4
    │
    └─→ Shell.run_soul_command(user_input)  ← 调试点 5
        │
        └─→ run_soul(soul, user_input, visualize_fn, cancel_event)  ← 调试点 6
            │
            ├─→ wire = Wire(file_backend=wire_file)  ← 调试点 7
            │   ├─→ self._raw_queue = WireMessageQueue()
            │   ├─→ self._merged_queue = WireMessageQueue()
            │   ├─→ self._soul_side = WireSoulSide(...)
            │   └─→ self._recorder = WireRecorder(...)  # 持久化到文件
            │
            ├─→ wire_token = _current_wire.set(wire)
            │   └─→ 设置 ContextVar，使 Soul 可访问 Wire
            │
            ├─→ ui_task = asyncio.create_task(visualize_fn(wire))  ← 调试点 8a
            │   │
            │   └─→ visualize() [UI 端运行]
            │       └─→ async for msg in wire.ui_side(...):
            │           ├─→ msg = TurnBegin  ← 第 1 条消息
            │           ├─→ msg = StepBegin
            │           ├─→ msg = TextPart
            │           ├─→ ...
            │           └─→ msg = TurnEnd  ← 最后一条消息
            │
            ├─→ soul_task = asyncio.create_task(soul.run(user_input))  ← 调试点 8b
            │   │
            │   └─→ KimiSoul.run() [Soul 端运行]
            │       ├─→ wire_send(TurnBegin(user_input=user_input))  ← 消息 1
            │       ├─→ await self._turn(user_message)
            │       │   └─→ wire_send(...) × N 条消息
            │       └─→ wire_send(TurnEnd())  ← 最后一条消息
            │
            ├─→ await asyncio.wait([soul_task, cancel_event_task])
            │   └─→ 等待其中之一完成
            │
            └─→ wire.shutdown()  ← 调试点 9
                └─→ 关闭所有队列和任务

================================================================================
"""

# print(DATA_FLOW)  # 已注释：太长，影响调试输出


# ============================================================================
# 主入口
# ============================================================================

if __name__ == "__main__":
    print("\n")
    print("╔════════════════════════════════════════════════════════════════════════╗")
    print("║  Kimi CLI Wire 通信流程调试工具 (支持工具调用)                        ║")
    print("║  用于跟踪从 CLI 启动到 Wire 通信的完整过程                             ║")
    print("╚════════════════════════════════════════════════════════════════════════╝")
    print()
    print("⚙️  配置说明:")
    print(f"   - 当前场景: {ACTIVE_SCENARIO}")
    print(f"   - 场景描述: {TEST_SCENARIOS[ACTIVE_SCENARIO]['description']}")
    print()
    print("💡 切换场景:")
    print("   修改文件中的 ACTIVE_SCENARIO 变量,可选值:")
    for key, value in TEST_SCENARIOS.items():
        marker = "✓" if key == ACTIVE_SCENARIO else " "
        print(f"   [{marker}] {key:15s} - {value['description']}")
    print()

    interactive_debug()

