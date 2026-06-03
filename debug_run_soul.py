#!/usr/bin/env python3
"""
Debug script for testing run_soul function.
This simulates the complete soul execution with UI loop.
"""

import asyncio
import sys
from pathlib import Path

# 默认配置
DEFAULT_WORK_DIR = Path.home() / "Desktop" / "kimi-cli"
DEFAULT_SESSION_ID = "5d2e56f6-8ff8-4ea8-9d9f-588f9f245a0e"


async def mock_ui_loop(wire):
    """
    模拟 UI 循环。
    在实际场景中，这是 Shell UI、Web UI 等的事件循环。
    """
    print("[UI] UI loop started")
    message_count = 0

    try:
        async for msg in wire.ui_side.listen():
            message_count += 1
            print(f"[UI] Received message #{message_count}: {msg.__class__.__name__}")

            # 模拟 UI 处理消息
            if hasattr(msg, 'text'):
                print(f"     Content: {msg.text[:50]}...")

            # 每 10 条消息后打印统计
            if message_count % 10 == 0:
                print(f"[UI] Processed {message_count} messages so far")

    except asyncio.CancelledError:
        print(f"[UI] UI loop cancelled after {message_count} messages")
        raise
    except Exception as e:
        print(f"[UI] UI loop error: {e}")
        raise
    finally:
        print(f"[UI] UI loop shut down (total messages: {message_count})")


async def debug_run_soul(session_id: str, user_input: str, ralph_iterations: int = 0) -> None:
    """
    调试 run_soul 的完整流程。
    """
    print("=" * 70)
    print("[DEBUG] Starting run_soul debug session")
    print(f"[DEBUG] Session ID: {session_id}")
    print(f"[DEBUG] User input: {user_input}")
    print("=" * 70)

    try:
        # ① 加载 session 和创建 soul
        print("\n[STEP 1] Loading session and creating soul...")
        from kimi_cli.app import KimiCLI
        from kimi_cli.web.store.sessions import load_session_by_id

        joint_session = load_session_by_id(session_id)
        if joint_session is None:
            raise ValueError(f"Session not found: {session_id}")

        session = joint_session.kimi_cli_session
        print(f"[STEP 1] ✅ Session loaded: {session.id}")

        # ② 创建 KimiCLI 实例
        print("\n[STEP 2] Creating KimiCLI instance...")
        kimi_cli = await KimiCLI.create(
            session,
            mcp_configs=None,
            max_ralph_iterations=ralph_iterations if ralph_iterations != 0 else None,
        )
        print(f"[STEP 2] ✅ KimiCLI created with model: {kimi_cli._soul.model_name}")
        if ralph_iterations != 0:
            print(f"[STEP 2] 🔁 Ralph mode enabled: max_ralph_iterations={ralph_iterations}")

        # ③ 创建 cancel_event
        print("\n[STEP 3] Setting up cancellation event...")
        cancel_event = asyncio.Event()
        print("[STEP 3] ✅ Cancel event created")

        # ④ 调用 run_soul
        print("\n[STEP 4] Calling run_soul...")
        print("[STEP 4] Executing run_soul with:")
        print(f"         - soul: {kimi_cli._soul.name}")
        print(f"         - user_input: {user_input}")
        print(f"         - ralph_iterations: {ralph_iterations}")
        print(f"         - ui_loop_fn: mock_ui_loop")

        from kimi_cli.soul import run_soul

        # 这里会进入 run_soul 的执行流程
        await run_soul(
            soul=kimi_cli._soul,
            user_input=user_input,
            ui_loop_fn=mock_ui_loop,
            cancel_event=cancel_event,
        )

        print("\n[STEP 4] ✅ run_soul completed successfully")

    except Exception as e:
        print(f"\n[ERROR] Exception occurred: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    finally:
        print("\n" + "=" * 70)
        print("[DEBUG] run_soul debug session finished")
        print("=" * 70)


async def main():
    """主程序入口。"""
    import argparse

    parser = argparse.ArgumentParser(
        description="Debug run_soul function",
    )
    parser.add_argument(
        "session_id",
        nargs="?",
        default=DEFAULT_SESSION_ID,
        help="Session ID to debug",
    )
    parser.add_argument(
        "-i",
        "--input",
        default="帮我写一个冒泡排序，可以么",
        help="User input to send",
    )
    parser.add_argument(
        "-r",
        "--ralph",
        type=int,
        default=0,
        help="Enable Ralph mode: extra iterations after first turn (0=off, -1=unlimited)",
    )

    args = parser.parse_args()

    print(f"[INFO] Session ID: {args.session_id}")
    print(f"[INFO] User input: {args.input}\n")

    await debug_run_soul(args.session_id, args.input, args.ralph)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[INTERRUPTED] Exiting...")
        sys.exit(1)

