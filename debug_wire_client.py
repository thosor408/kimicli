#!/usr/bin/env python3
"""
Debug script for testing WireServer with simulated stdin/stdout.
This simulates a client connecting to the Wire protocol server.

Usage:
    python debug_wire_client.py [session_id] [user_input]

Example:
    python debug_wire_client.py my-session "你好，请写一个Python程序"
"""

import asyncio
import json
import sys
from pathlib import Path

# 默认配置
DEFAULT_WORK_DIR = Path.home() / "Desktop" / "kimi-cli"
DEFAULT_USER_INPUT = "你好，请帮我分析一下当前文件夹的结构"


async def create_session() -> str:
    """创建一个新的 session 并返回 session_id。"""
    from kimi_cli.session import Session
    from kaos.path import KaosPath

    work_dir = KaosPath(DEFAULT_WORK_DIR)
    session = await Session.create(work_dir)
    return session.id


async def run_debug_client(session_id: str, user_input: str) -> None:
    """运行调试客户端，模拟 JSON-RPC 协议通信。"""

    print(f"[DEBUG] Starting worker subprocess with session_id={session_id}")
    print(f"[DEBUG] User input: {user_input}\n")

    # 启动 worker 子进程
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "kimi_cli.web.runner.worker",
        session_id,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(DEFAULT_WORK_DIR),
    )

    # 任务：发送消息到 stdin
    async def send_messages():
        """发送 JSON-RPC 消息给 worker。"""
        try:
            # 1. Initialize 消息
            init_msg = {
                "jsonrpc": "2.0",
                "id": "msg-1",
                "method": "initialize",
                "params": {
                    "client_name": "debug-client",
                    "capabilities": {
                        "supports_question": True,
                        "supports_approval": True,
                    },
                },
            }
            print("[→ SEND] Initialize message")
            print(f"         {json.dumps(init_msg, ensure_ascii=False)}\n")
            proc.stdin.write((json.dumps(init_msg) + "\n").encode())
            await proc.stdin.drain()

            # 等待一下让服务器处理
            await asyncio.sleep(1)

            # 2. Run 消息
            run_msg = {
                "jsonrpc": "2.0",
                "id": "msg-2",
                "method": "run",
                "params": {
                    "user_input": user_input,
                },
            }
            print("[→ SEND] Run message")
            print(f"         {json.dumps(run_msg, ensure_ascii=False)}\n")
            proc.stdin.write((json.dumps(run_msg) + "\n").encode())
            await proc.stdin.drain()

            # 监听一段时间后关闭 stdin（表示客户端完成输入）
            await asyncio.sleep(30)
            proc.stdin.close()

        except Exception as e:
            print(f"[ERROR] Failed to send messages: {e}")
            proc.stdin.close()

    # 任务：接收来自 stdout 的消息
    async def receive_messages():
        """接收来自 worker 的 JSON-RPC 响应和事件。"""
        try:
            message_count = 0
            while True:
                try:
                    line = await asyncio.wait_for(
                        proc.stdout.readline(),
                        timeout=2.0,
                    )
                except asyncio.TimeoutError:
                    print("[← TIMEOUT] No message received for 2 seconds")
                    break

                if not line:
                    print("\n[← EOF] Worker closed stdout")
                    break

                try:
                    msg = json.loads(line)
                    message_count += 1
                    print(f"[← RECV #{message_count}] {msg.get('method', msg.get('id', 'unknown'))}")
                    print(f"            {json.dumps(msg, indent=12, ensure_ascii=False)}\n")
                except json.JSONDecodeError:
                    print(f"[← RAW] {line.decode(errors='replace').strip()}\n")

        except Exception as e:
            print(f"[ERROR] Failed to receive messages: {e}")

    # 任务：读取 stderr（日志）
    async def read_stderr():
        """读取 worker 的 stderr（调试日志）。"""
        try:
            while True:
                line = await proc.stderr.readline()
                if not line:
                    break
                print(f"[STDERR] {line.decode(errors='replace').strip()}")
        except Exception as e:
            print(f"[ERROR] Failed to read stderr: {e}")

    # 并行运行所有任务
    try:
        send_task = asyncio.create_task(send_messages())
        recv_task = asyncio.create_task(receive_messages())
        stderr_task = asyncio.create_task(read_stderr())

        # 等待所有任务完成或 worker 退出
        done, pending = await asyncio.wait(
            [send_task, recv_task, stderr_task],
            return_when=asyncio.FIRST_EXCEPTION,
        )

        # 取消待处理任务
        for task in pending:
            task.cancel()

        # 等待 worker 进程结束
        await proc.wait()
        print(f"\n[EXIT] Worker process exited with code {proc.returncode}")

    except KeyboardInterrupt:
        print("\n[INTERRUPTED] Terminating worker process...")
        proc.terminate()
        await proc.wait()


async def main():
    """主程序入口。"""
    import argparse

    parser = argparse.ArgumentParser(
        description="Debug Wire server with simulated client",
    )
    parser.add_argument(
        "session_id",
        nargs="?",
        default=None,
        help="Session ID (will create new if not provided)",
    )
    parser.add_argument(
        "-i",
        "--input",
        default=DEFAULT_USER_INPUT,
        help="User input to send",
    )
    parser.add_argument(
        "-d",
        "--work-dir",
        default=str(DEFAULT_WORK_DIR),
        help="Work directory",
    )

    args = parser.parse_args()

    # 创建或使用已有的 session
    if args.session_id:
        session_id = args.session_id
        print(f"[INFO] Using provided session_id: {session_id}\n")
    else:
        print("[INFO] Creating new session...")
        session_id = await create_session()
        print(f"[INFO] Created session_id: {session_id}\n")

    # 运行调试客户端
    await run_debug_client(session_id, args.input)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[INTERRUPTED] Exiting...")
        sys.exit(1)

