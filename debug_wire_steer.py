"""
Wire 模式 + Steer 机制调试脚本
用法：
    uv run python debug_wire_steer.py

启动后会：
1. 以子进程方式拉起 kimi --wire 服务器
2. 完成 JSON-RPC initialize 握手
3. 发送一条耗时的 prompt（让 LLM 做个长任务）
4. 在 LLM 还在流式输出期间，插入一条 steer 消息
5. 实时打印所有从服务器收到的 JSON-RPC 事件（带颜色和时间戳）
6. 收到 prompt 的最终 response 后打印摘要并退出

依赖：只需 kimi-cli 本身，无需额外安装。
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime

# ──────────────────────────────────────────────
# 颜色输出（无需 rich，用 ANSI 转义）
# ──────────────────────────────────────────────
RESET  = "\033[0m"
BOLD   = "\033[1m"
GRAY   = "\033[90m"
CYAN   = "\033[96m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
MAGENTA= "\033[95m"
BLUE   = "\033[94m"

def ts() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]

def log(color: str, tag: str, msg: str) -> None:
    print(f"{GRAY}[{ts()}]{RESET} {color}{BOLD}[{tag}]{RESET} {msg}", flush=True)

def log_send(msg: str) -> None:
    log(CYAN, "SEND", msg)

def log_recv(msg: str) -> None:
    log(GREEN, "RECV", msg)

def log_event(event_type: str, payload_str: str) -> None:
    color = {
        "TurnBegin":      BLUE,
        "TurnEnd":        BLUE,
        "StepBegin":      YELLOW,
        "StepInterrupted":RED,
        "TextPart":       RESET,
        "ThinkPart":      MAGENTA,
        "ToolCall":       CYAN,
        "ToolResult":     CYAN,
        "StatusUpdate":   GRAY,
        "ApprovalRequest":RED,
        "CompactionBegin":YELLOW,
        "CompactionEnd":  YELLOW,
    }.get(event_type, RESET)
    log(color, f"EVENT/{event_type}", payload_str[:200])

def log_info(msg: str) -> None:
    log(YELLOW, "INFO", msg)

def log_error(msg: str) -> None:
    log(RED, "ERROR", msg)


# ──────────────────────────────────────────────
# Wire 客户端
# ──────────────────────────────────────────────

class WireClient:
    """最小化的 Wire 协议客户端，用于 debug。"""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer
        self._msg_id = 0
        self._pending: dict[str, asyncio.Future[dict]] = {}
        self._events: asyncio.Queue[dict] = asyncio.Queue()
        self._read_task: asyncio.Task | None = None

    def _next_id(self) -> str:
        self._msg_id += 1
        return str(self._msg_id)

    async def start(self) -> None:
        self._read_task = asyncio.create_task(self._read_loop())

    async def stop(self) -> None:
        if self._read_task:
            self._read_task.cancel()
            try:
                await self._read_task
            except asyncio.CancelledError:
                pass

    async def _read_loop(self) -> None:
        """持续从 stdout 读取服务器消息并分发。"""
        while True:
            try:
                raw = await self._reader.readline()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log_error(f"读取失败: {e}")
                break

            if not raw:
                log_info("服务器 stdout 关闭")
                # 唤醒所有挂起的 future
                for fut in self._pending.values():
                    if not fut.done():
                        fut.set_exception(EOFError("服务器连接断开"))
                break

            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue

            try:
                msg = json.loads(line)
            except json.JSONDecodeError as e:
                log_error(f"JSON 解析失败: {e}  原始: {line[:100]}")
                continue

            log_recv(json.dumps(msg, ensure_ascii=False)[:300])
            self._dispatch(msg)

    def _dispatch(self, msg: dict) -> None:
        """分发消息：响应 → 对应 future；事件通知 → events 队列。"""
        msg_id = msg.get("id")
        method = msg.get("method")

        # 这是一条响应（有 id 但没有 method，或者有 result/error）
        if msg_id and not method:
            fut = self._pending.pop(str(msg_id), None)
            if fut and not fut.done():
                fut.set_result(msg)
            return

        # 这是服务器主动推送的通知
        if method == "event":
            params = msg.get("params", {})
            event_type = params.get("type", "?")
            payload = params.get("payload", {})
            log_event(event_type, json.dumps(payload, ensure_ascii=False))
            self._events.put_nowait(msg)
        elif method == "request":
            # ApprovalRequest / ToolCallRequest 等，需要发 response
            params = msg.get("params", {})
            event_type = params.get("type", "?")
            payload = params.get("payload", {})
            log_event(event_type, f"[REQUEST] {json.dumps(payload, ensure_ascii=False)[:200]}")
            self._events.put_nowait(msg)
        else:
            log_info(f"未知消息: {json.dumps(msg, ensure_ascii=False)[:200]}")

    async def send(self, msg: dict) -> None:
        """发送一条 JSON-RPC 消息（单行 JSON + 换行）。"""
        raw = json.dumps(msg, ensure_ascii=False) + "\n"
        log_send(json.dumps(msg, ensure_ascii=False)[:300])
        self._writer.write(raw.encode("utf-8"))
        await self._writer.drain()

    async def request(self, msg: dict) -> dict:
        """发送并等待对应 id 的响应。"""
        msg_id = msg["id"]
        fut: asyncio.Future[dict] = asyncio.get_event_loop().create_future()
        self._pending[str(msg_id)] = fut
        await self.send(msg)
        return await fut

    # ── 高级封装 ──────────────────────────

    async def initialize(self) -> dict:
        msg_id = self._next_id()
        return await self.request({
            "jsonrpc": "2.0",
            "method": "initialize",
            "id": msg_id,
            "params": {
                "protocol_version": "1.3",
                "client": {"name": "debug-wire-client", "version": "0.1"},
                "capabilities": {"supports_question": True},
            },
        })

    async def prompt(self, user_input: str) -> asyncio.Future[dict]:
        """
        发送 prompt，立即返回 Future（不阻塞）。
        Future 在收到服务器响应时 resolve。
        """
        msg_id = self._next_id()
        fut: asyncio.Future[dict] = asyncio.get_event_loop().create_future()
        self._pending[str(msg_id)] = fut

        # prompt 不能用 model_serializer，直接手写 JSON
        raw = json.dumps({
            "jsonrpc": "2.0",
            "method": "prompt",
            "id": msg_id,
            "params": {"user_input": user_input},
        }, ensure_ascii=False) + "\n"
        log_send(f"[prompt #{msg_id}] {user_input[:80]}...")
        self._writer.write(raw.encode("utf-8"))
        await self._writer.drain()
        return fut

    async def steer(self, user_input: str) -> dict:
        """发送 steer 并等待服务器确认（同步，非常快）。"""
        msg_id = self._next_id()
        raw = json.dumps({
            "jsonrpc": "2.0",
            "method": "steer",
            "id": msg_id,
            "params": {"user_input": user_input},
        }, ensure_ascii=False) + "\n"
        fut: asyncio.Future[dict] = asyncio.get_event_loop().create_future()
        self._pending[str(msg_id)] = fut
        log_send(f"[steer #{msg_id}] {user_input[:80]}")
        self._writer.write(raw.encode("utf-8"))
        await self._writer.drain()
        return await fut

    async def cancel(self) -> dict:
        msg_id = self._next_id()
        return await self.request({
            "jsonrpc": "2.0",
            "method": "cancel",
            "id": msg_id,
            "params": None,
        })

    async def approve(self, request_id: str) -> None:
        """自动批准审批请求。"""
        await self.send({
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"response": "approve"},
        })


# ──────────────────────────────────────────────
# 主流程
# ──────────────────────────────────────────────

# ❶ 修改这里的 prompt 来控制要测试的任务
PROMPT = (
    "请用 Python 写一个计算斐波那契数列的函数，"
    "并写一个简单的性能测试，计算 fib(35)。"
    "写完后，再想想有没有更好的实现方式。"
)

# ❷ 多久后发送 steer（秒）
STEER_DELAY = 2.0

# ❸ steer 的内容
STEER_MESSAGE = "等等，改用迭代法实现，不要用递归。"

# ❹ 是否自动批准所有审批请求（True = yolo 模式）
AUTO_APPROVE = True

# ❺ 超时时间（秒）
TIMEOUT = 120


async def run_scenario(
    prompt: str,
    steer_delay: float,
    steer_message: str,
    auto_approve: bool,
    timeout: float,
) -> None:
    # 启动 kimi --wire 子进程
    # --yolo 减少审批弹窗，更清楚地看 steer 效果；去掉可以测试审批流程
    # 用 uv run kimi --wire 是最稳妥的方式，能确保 virtualenv 一致
    cmd = ["uv", "run", "kimi", "--wire", "--yolo"]
    log_info(f"启动子进程: {' '.join(cmd)}")

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,  # 把日志打到 stderr，不干扰协议
    )

    assert proc.stdin and proc.stdout and proc.stderr

    # 同时把 stderr 的日志打出来（用单独任务）
    async def pipe_stderr() -> None:
        while True:
            line = await proc.stderr.readline()
            if not line:
                break
            print(f"{GRAY}[KIMI-LOG]{RESET} {line.decode('utf-8', errors='replace').rstrip()}", flush=True)

    stderr_task = asyncio.create_task(pipe_stderr())

    client = WireClient(proc.stdout, proc.stdin)
    await client.start()

    try:
        # ── 步骤 1：握手 ──────────────────
        log_info(">>> 步骤 1: initialize 握手")
        init_resp = await asyncio.wait_for(client.initialize(), timeout=10)
        if "error" in init_resp:
            log_error(f"initialize 失败: {init_resp['error']}")
            return
        server_info = init_resp.get("result", {})
        log_info(
            f"服务器: {server_info.get('server', {})}  "
            f"协议版本: {server_info.get('protocol_version')}"
        )

        # ── 步骤 2：发送 prompt ────────────
        log_info(f">>> 步骤 2: 发送 prompt（将在 {steer_delay}s 后插入 steer）")
        log_info(f"    prompt 内容: {prompt}")
        prompt_future = await client.prompt(prompt)

        # ── 步骤 3：等一会儿，然后发 steer ──
        log_info(f">>> 步骤 3: 等待 {steer_delay}s，然后插入 steer...")

        steer_sent = False
        steer_resp: dict | None = None
        t_start = time.monotonic()

        # 并发等待：prompt 完成 OR 到时间发 steer
        async def wait_and_steer() -> None:
            nonlocal steer_sent, steer_resp
            await asyncio.sleep(steer_delay)
            if prompt_future.done():
                log_info("prompt 已结束，steer 不再发送")
                return
            log_info(f">>> 步骤 3: 发送 steer: {steer_message!r}")
            steer_resp = await client.steer(steer_message)
            steer_sent = True
            if steer_resp.get("result", {}).get("status") == "steered":
                log_info(f"✓ steer 已被接受（status=steered）")
            else:
                log_error(f"✗ steer 被拒绝: {steer_resp}")

        # 后台运行审批自动处理
        async def auto_approve_loop() -> None:
            while True:
                try:
                    raw_event = await asyncio.wait_for(
                        client._events.get(), timeout=1.0
                    )
                except asyncio.TimeoutError:
                    if prompt_future.done():
                        return
                    continue
                params = raw_event.get("params", {})
                event_type = params.get("type", "")
                payload = params.get("payload", {})
                if event_type == "ApprovalRequest" and auto_approve:
                    req_id = payload.get("id", "")
                    action = payload.get("action", "")
                    log_info(f"  → 自动批准审批请求: action={action!r} id={req_id}")
                    await client.approve(req_id)

        steer_task = asyncio.create_task(wait_and_steer())
        approve_task = asyncio.create_task(auto_approve_loop())

        # ── 步骤 4：等待 prompt 完成 ───────
        log_info(">>> 步骤 4: 等待 LLM 完成...")
        try:
            prompt_resp = await asyncio.wait_for(prompt_future, timeout=timeout)
        except asyncio.TimeoutError:
            log_error(f"超时（{timeout}s），发送 cancel...")
            await client.cancel()
            prompt_resp = await asyncio.wait_for(prompt_future, timeout=10)

        # 取消辅助任务
        steer_task.cancel()
        approve_task.cancel()
        for t in [steer_task, approve_task]:
            try:
                await t
            except (asyncio.CancelledError, Exception):
                pass

        t_elapsed = time.monotonic() - t_start

        # ── 步骤 5：打印结果摘要 ──────────
        log_info("=" * 60)
        log_info(f">>> 步骤 5: 完成摘要")
        log_info(f"    总耗时: {t_elapsed:.2f}s")
        log_info(f"    steer 是否发出: {steer_sent}")
        if steer_sent and steer_resp:
            log_info(f"    steer 响应: {steer_resp.get('result')}")

        result = prompt_resp.get("result", {})
        error = prompt_resp.get("error")
        if error:
            log_error(f"    prompt 最终状态: ERROR — {error}")
        else:
            status = result.get("status", "?")
            color = GREEN if status == "finished" else YELLOW
            log(color, "RESULT", f"status={status}  steps={result.get('steps', '?')}")

    finally:
        await client.stop()
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            proc.kill()
        stderr_task.cancel()
        try:
            await stderr_task
        except asyncio.CancelledError:
            pass
        log_info("子进程已退出")


if __name__ == "__main__":
    print(f"""
{BOLD}{CYAN}╔══════════════════════════════════════════════════════╗
║         Wire 模式 + Steer 机制调试脚本               ║
╚══════════════════════════════════════════════════════╝{RESET}

配置：
  prompt      = {PROMPT[:60]}...
  steer_delay = {STEER_DELAY}s 后插入 steer
  steer 内容  = {STEER_MESSAGE}
  auto_approve= {AUTO_APPROVE}
  timeout     = {TIMEOUT}s

颜色说明：
  {CYAN}[SEND]{RESET}          → 本脚本发给服务器的消息
  {GREEN}[RECV]{RESET}          → 服务器返回的原始消息
  {YELLOW}[EVENT/StepBegin]{RESET}→ LLM 开始新 step
  {RESET}[EVENT/TextPart]{RESET} → LLM 流式文本输出
  {CYAN}[EVENT/ToolCall]{RESET} → LLM 触发工具调用
  {RED}[EVENT/ApprovalRequest]{RESET} → 等待用户审批
  {GRAY}[KIMI-LOG]{RESET}       → kimi 进程内部日志（来自 stderr）
""", flush=True)

    asyncio.run(run_scenario(
        prompt=PROMPT,
        steer_delay=STEER_DELAY,
        steer_message=STEER_MESSAGE,
        auto_approve=AUTO_APPROVE,
        timeout=TIMEOUT,
    ))

