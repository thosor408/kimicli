"""
debug_session_stream.py - 调试 session_stream WebSocket 端点

用法：
    1. 先启动服务：kimi web
    2. 新开终端运行此脚本：uv run python debug_session_stream.py

脚本会：
    1. 调用 POST /api/sessions 创建一个新 session
    2. 通过 WebSocket 连接 /{session_id}/stream
    3. 等待 history_complete 信号（初始化完成）
    4. 发送 initialize 握手
    5. 发送一条 prompt 消息
    6. 打印所有收到的流式消息，直到 TurnEnd
"""

import asyncio
import json
import uuid

import httpx
import websockets

BASE_URL = "http://127.0.0.1:5494"
WS_URL = "ws://127.0.0.1:5494"

# Wire event types，来自 kimi_cli/wire/types.py
TURN_END_TYPES = {"TurnEnd", "StepInterrupted"}


def _color(text: str, code: int) -> str:
    return f"\033[{code}m{text}\033[0m"


def print_ws_message(direction: str, raw: str) -> None:
    """格式化打印收到/发送的 WebSocket 消息。"""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(f"  {direction} [非JSON]: {raw[:120]}")
        return

    method = data.get("method", "")
    msg_id = data.get("id", "")
    params = data.get("params") or {}

    if method == "event":
        # Wire event 结构：params = {"type": "TurnBegin", "payload": {...}}
        event_type = params.get("type", "?")
        payload = params.get("payload", {})

        # 针对不同事件类型做摘要
        if event_type == "TextPart":
            content = payload.get("text", "")
            summary = f"TextPart content={content[:60]!r}"
        elif event_type == "ThinkPart":
            content = payload.get("thinking", "")
            summary = f"ThinkPart thinking={content[:60]!r}"
        elif event_type == "ToolCall":
            summary = f"ToolCall name={payload.get('function', {}).get('name')} id={payload.get('id')}"
        elif event_type == "ToolResult":
            summary = f"ToolResult id={payload.get('id')} ok={payload.get('ok')}"
        elif event_type == "StatusUpdate":
            tokens = payload.get("context_tokens")
            usage = payload.get("context_usage")
            summary = f"StatusUpdate tokens={tokens} usage={usage}"
        elif event_type == "StepBegin":
            summary = f"StepBegin n={payload.get('n')}"
        else:
            summary = event_type
            if payload:
                summary += f" {str(payload)[:60]}"

        print(_color(f"  {direction} event:{summary}", 92))  # 绿色

    elif method == "request":
        # Wire request 结构：params = {"type": "ApprovalRequest", "payload": {...}}
        req_type = params.get("type", "?")
        payload = params.get("payload", {})
        if req_type == "ApprovalRequest":
            summary = f"ApprovalRequest id={payload.get('id')} action={payload.get('action')!r}"
        else:
            summary = f"{req_type} {str(payload)[:60]}"
        print(_color(f"  {direction} request:{summary}", 95))  # 紫色

    elif method == "history_complete":
        print(_color(f"  {direction} history_complete (id={msg_id})", 36))  # 青色

    elif method == "session_status":
        state = params.get("state") if isinstance(params, dict) else "?"
        print(_color(f"  {direction} session_status state={state}", 33))  # 黄色

    elif method is None and msg_id:
        # JSON-RPC response
        if data.get("error"):
            print(_color(f"  {direction} RESPONSE error id={msg_id}: {data['error']}", 91))  # 红色
        else:
            print(_color(f"  {direction} RESPONSE ok id={msg_id}: {data.get('result')}", 32))

    else:
        # 其他（initialize 等）
        print(_color(f"  {direction} method={method or '?'} id={msg_id}", 33))
        detail = json.dumps(data, ensure_ascii=False)
        if len(detail) > 200:
            detail = detail[:200] + "..."
        print(f"       {detail}")


async def debug_session_stream(prompt: str = "你好，请用一句话介绍一下你自己") -> None:
    """完整的 session_stream 调试流程。"""

    print("=" * 65)
    print("STEP 1  POST /api/sessions  →  创建新 Session")
    print("=" * 65)

    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{BASE_URL}/api/sessions/", json={}, timeout=10.0)
        resp.raise_for_status()
        session_data = resp.json()

    session_id = session_data["session_id"]
    print(f"  ✓ session_id = {session_id}")
    print(f"  ✓ title      = {session_data.get('title')}")

    ws_url = f"{WS_URL}/api/sessions/{session_id}/stream"
    print()
    print("=" * 65)
    print(f"STEP 2  WebSocket 连接  →  {ws_url}")
    print("=" * 65)

    async with websockets.connect(ws_url) as ws:
        print("  ✓ 连接成功")

        # ── STEP 3: 等待 history_complete ────────────────────────────
        print()
        print("=" * 65)
        print("STEP 3  等待服务端初始化消息（replay + status + history_complete）")
        print("=" * 65)
        print("  服务端流程:")
        print("    1. 检查 session 是否存在")
        print("    2. 检查 wire.jsonl 是否有历史（新 session 没有）")
        print("    3. 发 history_complete，等待客户端就绪")
        print("    4. 启动 worker 子进程（kimi --wire）")
        print("    5. 发 session_status state=idle（就绪）")
        print()

        history_done = False
        while not history_done:
            raw = await asyncio.wait_for(ws.recv(), timeout=300.0)  # 5分钟，调试用
            print_ws_message("<<", raw)
            try:
                data = json.loads(raw)
                if data.get("method") == "history_complete":
                    history_done = True
                    print("  ✓ history_complete 收到，可以发 prompt 了")
            except Exception:
                pass

        # 继续等 worker 启动（session_status: idle 表示 worker 就绪，等待 prompt）
        # 状态枚举：stopped / idle / busy / restarting / error
        print()
        print("  等待 worker 启动（idle = 就绪）...")
        worker_ready = False
        while not worker_ready:
            raw = await asyncio.wait_for(ws.recv(), timeout=300.0)  # 5分钟，调试用
            print_ws_message("<<", raw)
            try:
                data = json.loads(raw)
                if (
                    data.get("method") == "session_status"
                    and isinstance(data.get("params"), dict)
                ):
                    state = data["params"].get("state")
                    if state == "idle":
                        worker_ready = True
                        worker_id = data["params"].get("worker_id")
                        print(f"  ✓ Worker 就绪 (idle)，worker_id={worker_id}")
                    elif state == "error":
                        detail = data["params"].get("detail", "unknown")
                        raise RuntimeError(f"Worker 启动失败: {detail}")
            except RuntimeError:
                raise
            except Exception:
                pass

        # ── STEP 4: initialize 握手 ───────────────────────────────────
        print()
        print("=" * 65)
        print("STEP 4  发送 initialize 握手")
        print("=" * 65)

        init_id = str(uuid.uuid4())
        init_msg = json.dumps({
            "jsonrpc": "2.0",
            "method": "initialize",
            "id": init_id,
            "params": {
                "protocol_version": "1",
                "client": {"name": "debug-client", "version": "0.1"},
                "capabilities": {"supports_question": False},
            },
        })
        print_ws_message(">>", init_msg)
        await ws.send(init_msg)

        # 等待 initialize 响应
        init_resp = await asyncio.wait_for(ws.recv(), timeout=300.0)  # 5分钟，调试用
        print_ws_message("<<", init_resp)

        # ── STEP 5: 发送 prompt ───────────────────────────────────────
        print()
        print("=" * 65)
        print(f"STEP 5  发送 prompt: {prompt!r}")
        print("=" * 65)

        prompt_id = str(uuid.uuid4())
        prompt_msg = json.dumps({
            "jsonrpc": "2.0",
            "method": "prompt",
            "id": prompt_id,
            "params": {"user_input": prompt},
        })
        print_ws_message(">>", prompt_msg)
        await ws.send(prompt_msg)

        # ── STEP 6: 接收流式响应 ──────────────────────────────────────
        print()
        print("=" * 65)
        print("STEP 6  接收流式响应（等待 TurnEnd）")
        print("=" * 65)
        print("  事件顺序：TurnBegin → StepBegin → TextPart... → TurnEnd")
        print()

        turn_done = False
        while not turn_done:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=300.0)  # 5分钟，调试用
                print_ws_message("<<", raw)

                data = json.loads(raw)
                if data.get("method") == "event":
                    event_type = (data.get("params") or {}).get("type", "")
                    if event_type in TURN_END_TYPES:
                        print(f"\n  ✓ 收到 {event_type}，对话轮次结束")
                        turn_done = True

            except asyncio.TimeoutError:
                print("  ! 60 秒无消息，停止等待")
                turn_done = True

    print()
    print("=" * 65)
    print("完成！")
    print(f"  Session ID  : {session_id}")
    print(f"  浏览器查看  : {BASE_URL}/?session={session_id}")
    print("=" * 65)


if __name__ == "__main__":
    asyncio.run(debug_session_stream())

