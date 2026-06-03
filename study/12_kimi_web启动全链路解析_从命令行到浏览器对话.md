# kimi web 启动全链路解析：从命令行到浏览器对话

本文详细梳理从终端输入 `kimi web` 到浏览器可以与 AI 对话的完整代码调用链，包含每个环节的关键概念解释。

---

## 一、整体架构图

```
终端输入 kimi web
    │
    ▼
① CLI 分发（Typer）
    └─ src/kimi_cli/cli/__init__.py + cli/web.py
    │
    ▼
② 服务启动准备（run_web_server）
    └─ src/kimi_cli/web/app.py
    │  ├─ 端口探测（5494 是否可用）
    │  ├─ 打印 ASCII Banner
    │  └─ 启动"打开浏览器"后台线程（1.5秒后执行）
    │
    ▼
③ uvicorn 启动（阻塞）
    └─ 绑定 127.0.0.1:5494
    │  ├─ 调用工厂函数 create_app()，拿到 FastAPI 对象（路由表已注册）
    │  └─ 执行 lifespan：KimiCLIRunner() 初始化（空字典，啥都没做）
    │
    ▼
④ 浏览器自动打开 http://127.0.0.1:5494/
    │
    ▼
⑤ HTTP GET / → StaticFiles → 返回 index.html（React 入口）
    │
    ▼
⑥ 浏览器执行 React JS
    ├─ GET /api/sessions → 获取历史 session 列表
    ├─ 读取 URL ?session=xxx → 若有则恢复已有 session
    ├─ 用户点"新建"时才 POST /api/sessions → 创建新 session，拿到 session_id（UUID）
    └─ WebSocket 连接 ws://127.0.0.1:5494/api/sessions/{session_id}/stream
    │
    ▼
⑦ session_stream() 处理 WebSocket 连接
    ├─ 鉴权检查
    ├─ 有历史？→ 从 wire.jsonl 回放历史消息给浏览器
    ├─ runner.get_or_create_session(session_id) → 创建 SessionProcess 对象
    └─ session_process.start() → spawn worker 子进程
    │
    ▼
⑧ worker.py 子进程：KimiCLI.create() → run_wire_stdio()
    └─ WireServer 监听 stdin（JSON-RPC），输出到 stdout（JSON-RPC events）
    │
    ▼
⑨ 双向消息流转
    浏览器输入 → WebSocket → 子进程 stdin → KimiSoul → LLM
    LLM 输出   → WireServer → 子进程 stdout → _read_loop → _broadcast → WebSocket → 浏览器
```

---

## 二、关键概念解释

### 2.1 Typer：CLI 框架

Typer 是 Python 的 CLI 框架，通过装饰器把 Python 函数变成命令行命令。

**kimi web 的路由分发过程：**

```Python
# cli/__init__.py：主命令
cli = typer.Typer(...)

@cli.callback(invoke_without_command=True)
def kimi(ctx, ...):
    if ctx.invoked_subcommand is not None:
        return  # 有子命令就交出去

# 挂载子命令
cli.add_typer(web_cli, name="web")   # kimi web → web_cli
cli.add_typer(mcp_cli, name="mcp")   # kimi mcp → mcp_cli
```

```Python
# cli/web.py：子命令
@cli.callback(invoke_without_command=True)
def web(ctx, host, port, open_browser, ...):
    from kimi_cli.web.app import run_web_server
    run_web_server(host=..., port=..., open_browser=True)
```

执行顺序：`kimi web` → Typer 发现 `web` 是子命令 → 先调 `kimi()` 做通用初始化（遇到 `return` 退出）→ 再调 `web()` 函数处理具体逻辑。

---

### 2.2 FastAPI + uvicorn：Web 服务器

- **FastAPI**：定义路由（"收到什么请求，执行什么函数"），但**自己不监听端口**
- **uvicorn**：ASGI 服务器，真正绑定 TCP 端口，接收网络请求，然后交给 FastAPI 处理

```
FastAPI  ≈  餐厅的菜单和厨师（定义提供什么服务）
uvicorn  ≈  餐厅大门和前台（负责迎接客人、分配请求）
```

**create_app() 是工厂函数，不是启动函数：**

```Python
def create_app() -> FastAPI:
    application = FastAPI(lifespan=lifespan)

    # 注册中间件
    application.add_middleware(GZipMiddleware, ...)
    application.add_middleware(AuthMiddleware, ...)
    application.add_middleware(CORSMiddleware, ...)

    # 注册路由
    application.include_router(config_router)    # /api/config
    application.include_router(sessions_router)  # /api/sessions（含 WebSocket）
    application.include_router(work_dirs_router) # /api/work-dirs

    # 挂载静态文件（兜底，最后挂）
    application.mount("/", StaticFiles(directory=STATIC_DIR, html=True))

    return application  # 只是返回配置好的对象，没有启动任何服务
```

**uvicorn.run() 才是真正的启动，而且是阻塞的：**

```Python
uvicorn.run(
    "kimi_cli.web.app:create_app",  # 工厂函数路径（字符串）
    factory=True,                    # 让 uvicorn 去调用这个工厂函数
    host=host,
    port=actual_port,
)
# 这行之后程序不再往下走，一直阻塞到 Ctrl+C
```

`factory=True` 的意义：uvicorn 会在启动时自己调用 `create_app()` 拿到 FastAPI 实例，这样支持 `--reload` 热重载（每次重载重新调用工厂函数）。

---

### 2.3 lifespan：服务启动/关闭钩子

lifespan 是 FastAPI 提供的生命周期钩子，`yield` 之前是"服务启动时执行"，`yield` 之后是"服务关闭时执行"。

```Python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── startup：在 "Application startup complete" 打印之前执行 ──
    runner = KimiCLIRunner()
    runner.start()   # 注意：这里其实是 pass，什么都没做

    try:
        yield        # 整个服务器运行期间卡在这里
    finally:
        # ── shutdown：Ctrl+C 后执行 ──
        await runner.stop()  # 停止所有 worker 子进程
```

**时序关系：**

```
uvicorn 绑定端口
    → lifespan yield 之前代码执行（KimiCLIRunner 初始化）
    → 打印 "Application startup complete."   ← 出现这行说明服务已就绪
    → 开始接受请求
    → [服务器运行中，卡在 yield]
    → Ctrl+C
    → lifespan finally 执行（清理资源）
```

浏览器发出第一个请求时，lifespan 早已执行完毕，runner 完全就绪。

---

### 2.4 为什么要用 WebSocket？

HTTP 是"请求-响应"模型，客户端主动问，服务器被动答，**服务器不能主动推送**。

WebSocket 在 HTTP 握手后升级为长连接，**双向实时通信**，服务器可以随时主动推消息给客户端。

AI 回复是**流式输出**（token 一个接一个生成），必须服务端主动推，否则用户要等全部生成完才能看到内容。

| 方案 | 原理 | 延迟 | 资源消耗 |
| --- | --- | --- | --- |
| HTTP 轮询 | 浏览器每隔1秒问"有新消息吗" | 高（最差等一整个轮询间隔） | 大量无效请求 |
| WebSocket | 一次连接，token 生成即推送 | 极低（毫秒级） | 一条长连接复用 |

---

### 2.5 SessionProcess 与 Worker 子进程

每个 session 对应一个独立的 **worker 子进程**，运行 `kimi --wire` 模式（Wire JSON-RPC）。

**为什么是子进程而不是协程？** 一个 session 崩溃不影响其他 session 和服务器；每个 worker 有自己的内存空间，互不干扰。

**子进程启动时机：懒加载（按需启动）**

```Python
class KimiCLIRunner:
    def __init__(self):
        self._sessions: dict[UUID, SessionProcess] = {}  # 空字典，什么都没有

    def start(self):
        pass  # 什么都没做！
```

真正 spawn 子进程是在 WebSocket 连接建立后：

```Python
# sessions.py 的 session_stream() 函数
session_process = await runner.get_or_create_session(session_id)
await session_process.start()  # ← 这里才真正 asyncio.create_subprocess_exec(...)
```

子进程启动代码：

```Python
worker_cmd = [sys.executable, "-m", "kimi_cli.web.runner.worker", str(self.session_id)]

self._process = await asyncio.create_subprocess_exec(
    *worker_cmd,
    stdin=asyncio.subprocess.PIPE,   # 写入 → 发 JSON-RPC 请求给 worker
    stdout=asyncio.subprocess.PIPE,  # 读取 → 收 JSON-RPC 事件从 worker
    stderr=asyncio.subprocess.PIPE,
)
self._read_task = asyncio.create_task(self._read_loop())  # 后台持续读 stdout
```

---

### 2.6 Wire JSON-RPC：主进程与 Worker 的通信协议

Worker 子进程运行 Wire 模式，用 JSON-RPC 协议通过 stdin/stdout 通信：

```
主进程（SessionProcess）                         worker 子进程（WireServer）
        │                                                    │
        │  ── stdin ──>  {"method":"prompt","params":{"user_input":"你好"}}
        │                                                    │
        │  <── stdout ── {"method":"event","params":{"type":"TextDelta","text":"你"}}
        │  <── stdout ── {"method":"event","params":{"type":"TextDelta","text":"好"}}
        │  <── stdout ── {"method":"event","params":{"type":"TurnComplete"}}
```

`_read_loop` 持续读 stdout，每读到一行就 `_broadcast()` 广播给所有连接的 WebSocket：

```Python
async def _read_loop(self):
    while True:
        line = await self._process.stdout.readline()  # 读一行 JSON-RPC 消息
        await self._broadcast(line.decode())           # 广播给所有浏览器标签页
```

这里"广播"的意思是：同一个 session 可以同时有多个浏览器标签页连接，每个标签页都能收到同样的消息，实时同步。

---

### 2.7 历史回放机制

每次 Worker 输出的消息都会被写入 `~/.kimi/sessions/{id}/wire.jsonl`（每行一条 JSON-RPC 消息）。

当用户**重新打开一个已有的 session** 时：

1. WebSocket 连接建立
2. 发现 `wire.jsonl` 存在 → 进入回放模式
3. 把历史消息逐条发给浏览器，浏览器"重建"之前的对话界面
4. 发送 `history_complete` 信号 → 切换到实时模式
5. 再 `session_process.start()` 启动新的 Worker 子进程

这就是为什么关掉浏览器标签重新打开，历史对话仍然在的原因。

---

## 三、完整时间线（带代码位置）

| 步骤 | 时机 | 代码位置 | 说明 |
| --- | --- | --- | --- |
| CLI 分发 | 输入命令 | `cli/__init__.py` + `cli/web.py` | Typer 路由到 `web()` 函数 |
| 参数处理 | 立即 | `web/app.py:run_web_server()` | 端口探测、Token 生成 |
| Banner 打印 | 立即 | `web/app.py:print_banner()` | ASCII 大字 |
| 后台线程 | 立即（1.5s后触发） | `web/app.py:open_browser_after_delay()` | `threading.Thread` + `webbrowser.open()` |
| uvicorn 启动 | 阻塞调用 | `web/app.py:uvicorn.run()` | 绑定端口，调用 `create_app()` |
| 路由注册 | create_app 执行时 | `web/app.py:create_app()` | `include_router`、`add_middleware`、`mount` |
| lifespan startup | uvicorn 启动后 | `web/app.py:lifespan()` | `KimiCLIRunner()` 初始化（空操作） |
| 浏览器打开 | 约 1.5s 后 | 系统 | `webbrowser.open()` |
| 返回 index.html | 浏览器 GET / | `StaticFiles` 兜底 | `web/static/index.html` |
| 获取/创建 session | 前端 JS 启动时 | `web/api/sessions.py` | GET 历史列表；读 URL ?session=xxx 恢复；仅新建时 POST |
| WebSocket 连接 | 前端 JS | `web/api/sessions.py:session_stream()` | 升级协议 |
| 历史回放 | WebSocket 建立后 | `web/api/sessions.py:replay_history()` | 读 `wire.jsonl` |
| spawn 子进程 | WebSocket 建立后 | `web/runner/process.py:SessionProcess.start()` | `asyncio.create_subprocess_exec` |
| Worker 启动 | 子进程内 | `web/runner/worker.py:run_worker()` | `KimiCLI.create()` + `run_wire_stdio()` |
| 可以对话 | Worker 就绪后 | — | 双向 JSON-RPC 管道建立 |

---

## 四、各组件职责一句话总结

| 组件 | 职责 |
| --- | --- |
| **Typer CLI** | 解析命令行参数，路由到对应函数 |
| **run_web_server** | 启动前的准备工作（端口、Token、Banner） |
| **uvicorn** | 真正监听 TCP 端口，接收请求，交给 FastAPI |
| **FastAPI** | 路由表 + 请求处理函数的注册中心 |
| **lifespan** | 服务启动/关闭钩子（创建/销毁 KimiCLIRunner） |
| **KimiCLIRunner** | 所有 SessionProcess 的字典容器，按需创建 |
| **SessionProcess** | 管理单个 session 的 Worker 子进程 + WebSocket 广播 |
| **Worker 子进程** | 运行 KimiCLI Wire 模式，通过 stdin/stdout JSON-RPC 通信 |
| **WireServer** | Worker 内的 JSON-RPC 服务器，连接 KimiSoul 与外部 |
| **KimiSoul** | 核心 Agent 循环，调用 LLM，执行工具 |

---

## 为什么终端输入 `kimi` 就能运行？Python 入口点机制详解

### 第一步：安装时注册了入口点

`pyproject.toml` 里有这两行：

```
[project.scripts]
kimi = "kimi_cli.cli:cli"
kimi-cli = "kimi_cli.cli:cli"
```

意思是：**当执行 **`**kimi**`** 这个命令时，调用 **`**kimi_cli.cli**`** 模块里的 **`**cli**`** 函数**。

### 第二步：安装时生成了一个可执行脚本

`uv sync` 或 `pip install -e .` 执行后，Python 会在虚拟环境的 `bin/` 目录下自动生成一个脚本文件，内容就是：

```Python
#!/Users/thosor/Desktop/kimi-cli/.venv/bin/python3
from kimi_cli.cli import cli
sys.exit(cli())
```

### 完整的调用链

```
终端输入：kimi web
    │
    ▼
shell 找到 PATH 里的 kimi 可执行文件（.venv/bin/kimi）
    │
    ▼
执行这个脚本：
  from kimi_cli.cli import cli
  cli()          ← Typer app 对象，直接调用
    │
    ▼
Typer 解析 sys.argv = ["kimi", "web", ...]
找到 web 子命令 → 执行对应的函数
```

| 阶段 | 发生了什么 |
| --- | --- |
| `uv sync`（安装时） | 读 `pyproject.toml` → 在 `.venv/bin/kimi` 生成一个小 Python 脚本 |
| 终端输入 `kimi web` | shell 找到 `.venv/bin/kimi` 并执行它 |
| 脚本内部 | `from kimi_cli.cli import cli; cli()` |
| Typer | 解析命令行参数，路由到 `web` 子命令 |

---

## `uv sync` 在安装什么？`.venv` 怎么来的？

`uv sync` 读取 `pyproject.toml`，做了三件事：

```
uv sync
  │
  ├─① 创建 .venv/
  │    在项目目录下创建一个独立的 Python 虚拟环境
  │    .venv/bin/python3  ← 这个项目专用的 Python 解释器
  │
  ├─② 安装所有依赖包
  │    读 pyproject.toml 里的 [project.dependencies]
  │    把 fastapi、typer、loguru 等全装到 .venv/lib/python3.x/site-packages/
  │
  └─③ 安装项目本身（editable 模式）
       读 [project.scripts]：
         kimi = "kimi_cli.cli:cli"
       在 .venv/bin/ 下生成 kimi 脚本
```

`.venv` 就是 `uv sync` 第一次运行时自动创建的，相当于一个隔离的沙盒，里面有：

```
.venv/
  bin/
    python3      ← 这个项目专用的 Python
    kimi          ← 自动生成的入口脚本
    kimi-cli      ← 同上
  lib/
    python3.14/
      site-packages/
        fastapi/   ← 装在这里，不影响系统 Python
        typer/
        kimi_cli/  ← 项目源码本身也链接在这里
        ...
```

---

## `sys.exit(cli())` 是谁在执行？shebang 机制

操作系统执行的，整个过程：

```
你在终端输入：kimi web
      │
      ▼
shell（zsh）在 $PATH 里找 kimi 这个文件
找到了：/Users/thosor/Desktop/kimi-cli/.venv/bin/kimi
      │
      ▼
shell 看文件第一行：
  #!/Users/thosor/Desktop/kimi-cli/.venv/bin/python3
  ↑ 这叫 shebang（#!）
      │
      ▼
操作系统用 shebang 指定的解释器来运行这个文件：
  /Users/thosor/Desktop/kimi-cli/.venv/bin/python3  .venv/bin/kimi  web
  ↑ 解释器                                           ↑ 脚本文件      ↑ 参数
      │
      ▼
Python 解释器执行脚本内容：
  from kimi_cli.cli import cli   ← 导入 Typer app
  sys.exit(cli())                ← 调用它，传入 sys.argv = ["kimi", "web"]
      │
      ▼
Typer 解析参数，找到 web 子命令，执行对应函数
```

`.venv/bin/kimi` 第一行的 `#!` 就是告诉操作系统：**"用这个解释器来运行我"**。所以 `kimi web` 等价于手动执行：

```Shell
/Users/thosor/Desktop/kimi-cli/.venv/bin/python3 \
  /Users/thosor/Desktop/kimi-cli/.venv/bin/kimi \
  web
```

只不过 shebang + PATH 让这一切自动化了。

---

## 为什么在别的目录找不到 `kimi`？`$PATH` 与虚拟环境

`.venv/bin/` 没有加入你的 `$PATH`。`$PATH` 是 shell 的环境变量，存着一串目录列表，每次输入命令 zsh 就按顺序在这些目录里找同名文件。`PATH` 里根本没有 `.venv/bin/`，所以 zsh 找不到 `kimi`。

虚拟环境就是一个**独立的 Python 小王国**，和系统 Python 完全隔离：

```
系统层面
  /usr/bin/python3          ← 系统 Python
  /usr/local/bin/           ← 系统全局命令

项目的虚拟环境（.venv/）
  .venv/bin/python3         ← 项目专用 Python（可以是不同版本）
  .venv/bin/kimi            ← 只在这个项目里存在的命令
  .venv/lib/site-packages/  ← 项目依赖，不污染系统
```

有三种方式能用到 `.venv/bin/kimi`：

**方法一：激活虚拟环境（临时修改 PATH）**

```Shell
cd /Users/thosor/Desktop/kimi-cli
source .venv/bin/activate    # 激活，PATH 最前面会加上 .venv/bin/
kimi web   # ✅ 可以用了
deactivate  # 退出激活，PATH 恢复原样
```

**方法二：**`**uv run**`**（不用激活，临时注入）**

```Shell
uv run kimi web
# 等价于：临时把 .venv/bin 加到 PATH 最前面，执行 kimi web，然后恢复
```

这就是为什么项目里一直用 `uv run kimi ...` 而不是直接 `kimi ...`。

**方法三：安装到全局（永久可用）**

```Shell
uv tool install kimi-cli
# 把 kimi 安装到 ~/.local/bin/（在 PATH 里），任意目录都能用
```

| 情况 | 能不能用 `kimi` |
| --- | --- |
| 任意目录，没激活 venv | ❌ `command not found` |
| `cd` 到项目目录，`source .venv/bin/activate` | ✅ |
| 任意目录，`uv run kimi` | ✅ |
| `uv tool install` 全局安装 | ✅ 任意目录直接用 |

---

## FastAPI + uvicorn + lifespan 深度解析

本节结合 `src/kimi_cli/web/app.py` 的实际代码，从最底层原理把三者的关系和工作机制讲清楚。

---

### 核心问题：FastAPI 和 uvicorn 到底是什么关系？

**先理解 ASGI 协议**

Python Web 有一个标准叫 **ASGI**（Asynchronous Server Gateway Interface），它规定了"网络服务器"和"Web 应用框架"之间怎么传数据：

```
用户浏览器
    ↓ TCP 连接
uvicorn（网络服务器）  ←→  ASGI 协议  ←→  FastAPI（Web 框架）
```

- `uvicorn` 负责：**监听网卡、接收 TCP 连接、解析 HTTP 协议** → 把请求转成 Python 字典
- `FastAPI` 负责：**看字典里的路径是什么，调哪个函数，返回什么** → 生成响应字典
- uvicorn 再把响应字典**转回 HTTP 格式**发给浏览器

它们之间**互不依赖**——uvicorn 不知道 FastAPI 的存在，FastAPI 也不知道 uvicorn 的存在，只要都遵守 ASGI 协议就行。

---

### 第一个懵点：`create_app()` 为什么不启动服务？

```Python
def create_app(...) -> FastAPI:

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ...

    application = FastAPI(
        title="Kimi Code CLI Web Interface",
        lifespan=lifespan,          # ← 把生命周期钩子注册进去
    )

    application.add_middleware(cast(Any, GZipMiddleware), ...)
    application.add_middleware(cast(Any, AuthMiddleware), ...)
    application.add_middleware(cast(Any, CORSMiddleware), ...)

    application.include_router(config_router)     # /api/config
    application.include_router(sessions_router)   # /api/sessions
    application.include_router(work_dirs_router)  # /api/work-dirs
    if not restrict_sensitive_apis:
        application.include_router(open_in_router)

    if STATIC_DIR.exists():
        application.mount("/", StaticFiles(...), name="static")  # 兜底

    return application   # ← 只是返回一个配置好的对象！
```

`**create_app()**`** 干的事：就像填一张「餐厅菜单」。**

- `add_middleware` = 写上"所有菜先过安保检查（Auth）、再压缩（GZip）"
- `include_router` = 写上"/api/sessions 这道菜由 sessions 厨师做"
- `mount` = 写上"其他所有路径都上静态文件这道菜"
- `return application` = 把菜单交出去

**没有绑定端口，没有开始监听，什么网络动作都没发生。**

---

### 第二个懵点：`uvicorn.run()` 为什么是阻塞的？

```Python
uvicorn.run(
    "kimi_cli.web.app:create_app",   # ← 字符串，不是对象！
    factory=True,
    host=host,
    port=actual_port,
    reload=reload,
    log_level="info",
    timeout_graceful_shutdown=3,
)
```

`uvicorn.run()` 内部做了这些事：

```
uvicorn.run() 被调用
    ↓
1. 创建 asyncio 事件循环
2. 绑定 TCP 端口 127.0.0.1:5494
3. 调用 create_app() 拿到 FastAPI 对象（factory=True）
4. 触发 lifespan startup（KimiCLIRunner 初始化）
5. 开始 accept() 循环：无限等待新连接...
         ← 程序卡在这里，永不返回
    ↓ Ctrl+C
6. 触发 lifespan shutdown（runner.stop()）
7. 释放端口，asyncio 事件循环退出
8. uvicorn.run() 才返回
```

**为什么要传字符串而不是直接传对象？**

```Python
# 方式A：传字符串（本项目用的）
uvicorn.run("kimi_cli.web.app:create_app", factory=True)

# 方式B：传对象（简单项目常见）
app = create_app()
uvicorn.run(app)
```

传字符串 + `factory=True` 的好处：uvicorn 每次热重载时，会**重新 import 模块、重新调用 **`**create_app()**`，确保代码变更生效。传对象的话，重载时拿到的还是内存里的旧对象。

---

### 第三个懵点：`lifespan` 的 yield 是怎么回事？

这是 Python 的 **async context manager（异步上下文管理器）** 语法：

```Python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # ═══ 这里是 startup ═══
    app.state.startup_dir = os.getcwd()
    app.state.session_token = session_token   # 把配置存到 app.state
    app.state.runner = runner = KimiCLIRunner()
    runner.start()   # pass，什么都没做（懒加载）

    try:
        yield         # ← 暂停在这里，把控制权交给 uvicorn
    finally:
        # ═══ 这里是 shutdown ═══
        await runner.stop()   # 停止所有 Worker 子进程
```

`**yield**`** 的含义：**

```
lifespan 函数执行到 yield
    ↓
uvicorn："好，startup 完成了，我开始接受请求"
    ↓
[服务器正常运行中... 可能是几小时]
    ↓
Ctrl+C，uvicorn 开始关闭
    ↓
uvicorn 通知 lifespan："继续执行 yield 之后的代码"
    ↓
finally 块执行：runner.stop() 停止所有 Worker 子进程
    ↓
uvicorn 退出
```

**为什么用 **`**try/finally**`** 而不是直接写？**

```Python
# 如果不用 try/finally：
async def lifespan(app):
    runner = KimiCLIRunner()
    yield
    await runner.stop()   # ← 如果 yield 期间发生异常，这行永远不会执行！

# 用 try/finally：无论正常退出还是异常，finally 必定执行
async def lifespan(app):
    runner = KimiCLIRunner()
    try:
        yield
    finally:
        await runner.stop()   # ← 保证清理资源
```

---

### 完整时序：把三者串起来

```
run_web_server() 调用 uvicorn.run()
        │
        ▼
uvicorn 内部：
  1. 解析 "kimi_cli.web.app:create_app" 字符串
  2. import kimi_cli.web.app 模块
  3. 调用 create_app()  ← 工厂函数执行
        │
        ▼
  create_app() 执行：
    - 定义 lifespan 函数（还没执行）
    - FastAPI(..., lifespan=lifespan)  ← 注册但不执行
    - add_middleware × 3
    - include_router × 4
    - mount StaticFiles
    - return application  ← 返回配置好的 FastAPI 对象
        │
        ▼
  uvicorn 拿到 FastAPI 对象：
  4. 绑定 TCP 端口 127.0.0.1:5494
  5. 调用 lifespan.__aenter__()  ← 开始执行 lifespan
        │
        ▼
  lifespan startup 执行：
    - app.state.session_token = ...
    - app.state.runner = KimiCLIRunner()
    - runner.start()  → pass（啥没干）
    - 到达 yield，暂停
        │
        ▼
  uvicorn 打印 "Application startup complete."
  6. 开始 accept() 循环，接受浏览器请求
        │
        ▼
  [服务器运行中，卡在事件循环]
        │
        ▼ Ctrl+C
  7. 调用 lifespan.__aexit__()
        │
        ▼
  lifespan finally 执行：
    - runner.stop()  → 逐个停止 Worker 子进程
        │
        ▼
  uvicorn 退出，uvicorn.run() 返回
  run_web_server() 返回
```

---

### 一张图总结三者分工

```
kimi web
  └─ web() 函数            ← 参数处理（bind_host 判断）
       └─ run_web_server()  ← 准备工作（Banner、端口、后台线程）
            └─ uvicorn.run()  ← 真正启动，阻塞在这里
                 ├─ create_app()   ← 只配置路由/中间件，返回对象
                 │    └─ lifespan  ← 注册启动/关闭钩子
                 └─ accept()循环  ← 永久监听，接受 HTTP/WebSocket
```

**记住核心区别：**

- `create_app()` = **配置**（填菜单），不阻塞，立即返回
- `uvicorn.run()` = **启动**（开餐厅大门），阻塞，永不返回直到 Ctrl+C
- `lifespan` = **钩子**（开门前/关门后的准备/清理），由 uvicorn 驱动执行

---

## `uvicorn.run()` 与 asyncio 事件循环：从同步到异步的入口

这是个非常好的问题！答案是：`**uvicorn.run()**`** 会自己新建一个 asyncio 事件循环**，和调用 `web()` 函数的那个线程上下文完全独立。

---

### `web()` 函数是同步函数，没有事件循环

```Python
@cli.callback(invoke_without_command=True)
def web(          # ← 注意：def，不是 async def
    ctx: typer.Context,
    ...
):
    from kimi_cli.web.app import run_web_server
    ...
    run_web_server(...)   # ← 普通的同步调用
```

`web()` 是一个**普通同步函数**，Typer 直接在主线程调用它。调用时**没有任何事件循环存在**。

---

### `run_web_server()` 也是同步函数

```Python
def run_web_server(...) -> None:   # ← 也是 def，不是 async def
    ...
    uvicorn.run(
        "kimi_cli.web.app:create_app",
        factory=True,
        host=host,
        port=actual_port,
    )
    # ↑ 这行调用之后主线程被阻塞，直到 Ctrl+C
```

整个调用链都是**同步的**：

```
zsh 进程
  └─ python .venv/bin/kimi web  （主线程，同步）
       └─ Typer 解析参数
            └─ web()            （同步函数）
                 └─ run_web_server()  （同步函数）
                      └─ uvicorn.run()  ← 在这里新建事件循环
```

---

### uvicorn.run() 内部：新建事件循环

`uvicorn.run()` 的核心源码逻辑（简化）：

```Python
# uvicorn/main.py（简化版）
def run(app, **kwargs):
    server = Server(config=Config(app, **kwargs))

    # 关键：新建一个全新的 asyncio 事件循环
    loop = asyncio.new_event_loop()          # ← 全新创建
    asyncio.set_event_loop(loop)

    try:
        loop.run_until_complete(server.serve())  # ← 阻塞，直到 serve() 结束
    finally:
        loop.close()
```

`**asyncio.new_event_loop()**` = 创建一个全新的事件循环，不复用任何已有的。

所以完整的线程 / 事件循环关系是：

```
操作系统进程（Python 主进程）
│
├─ 主线程
│    │
│    ├─ [同步代码区] Typer → web() → run_web_server()
│    │
│    └─ uvicorn.run() 调用后：
│         │
│         └─ asyncio.new_event_loop() 创建新事件循环
│              │
│              └─ loop.run_until_complete(server.serve())
│                   │
│                   ├─ 绑定 TCP 端口
│                   ├─ 调用 create_app()
│                   ├─ 执行 lifespan startup
│                   ├─ accept() 循环（永不退出）
│                   │
│                   ↓ Ctrl+C
│                   ├─ 执行 lifespan shutdown
│                   └─ 事件循环退出
│
│    ← uvicorn.run() 返回，主线程继续（但 run_web_server() 也直接返回了）
│
└─ 后台 daemon 线程（1.5s 后打开浏览器，已经执行完了）
```

---

### 为什么不复用已有的事件循环？

**原因 1：调用时根本没有事件循环**

`web()` 是同步函数，Typer 在同步环境里调用它，此时 `asyncio.get_event_loop()` 要么返回一个默认的空循环，要么在 Python 3.10+ 直接报 `DeprecationWarning`。根本没有"正在运行的事件循环"可以复用。

**原因 2：隔离性**

新建事件循环意味着 uvicorn 完全掌控这个循环的生命周期——它可以干净地关闭、清理所有 task，不会影响外部代码。

---

### 对比：如果在已有事件循环里调用 uvicorn

有时候你会在 Jupyter Notebook 或者已有的 async 代码里启动 uvicorn，这时候就不能用 `uvicorn.run()`，要改用：

```Python
# 在已有事件循环里启动（不新建循环）
config = uvicorn.Config(app, host="127.0.0.1", port=5494)
server = uvicorn.Server(config)
await server.serve()   # ← 用 await，复用当前事件循环
```

本项目用的是 `uvicorn.run()`（同步版本），所以是**新建事件循环**。

---

### 一句话总结

`uvicorn.run()` 内部调用 `asyncio.new_event_loop()` 创建全新的事件循环，与 `web()` 函数所在的同步主线程完全独立。`web()` → `run_web_server()` → `uvicorn.run()` 整条调用链都是**同步代码**，没有任何已有的事件循环需要复用。

---

## 事件循环到底是什么？会新建线程吗？

这是异步编程的核心认知，搞清楚了，asyncio 就通了一大半。

---

### 事件循环 = 一个不停转的「任务调度员」

```
事件循环每一圈做这几件事：
  1. 看看有没有 IO 完成了（网络数据到了？文件读完了？）
  2. 看看有没有定时器到时了（sleep(1) 到1秒了？）
  3. 把已经就绪的任务取出来，执行一小段
  4. 回到第1步，继续转
```

用代码感受一下：

```Python
import asyncio

async def task_a():
    print("A: 开始")
    await asyncio.sleep(1)   # ← 让出控制权，等1秒
    print("A: 结束")

async def task_b():
    print("B: 开始")
    await asyncio.sleep(0.5) # ← 让出控制权，等0.5秒
    print("B: 结束")

loop = asyncio.new_event_loop()
loop.run_until_complete(asyncio.gather(task_a(), task_b()))

# 输出：
# A: 开始
# B: 开始
# B: 结束   ← 0.5秒后，B先完成
# A: 结束   ← 1秒后，A完成
```

`task_a` 和 `task_b` **交替执行**，但全程只有**一个线程**。

---

### 事件循环会新建线程吗？

**不会。** 这是最关键的认知。

```
线程  ←→  事件循环
 │              │
 │   1:1 绑定   │
 └──────────────┘

一个线程上只能运行一个事件循环
一个事件循环只能跑在一个线程上
```

`asyncio.new_event_loop()` **只是创建了一个调度对象**，不新建任何线程。

---

### 新建事件循环后，代码在哪个线程跑？

**还是原来那个线程。** 验证：

```Python
import asyncio
import threading

print(f"主线程 ID: {threading.get_ident()}")   # 假设是 12345

async def check():
    print(f"async 函数线程 ID: {threading.get_ident()}")  # 也是 12345！

loop = asyncio.new_event_loop()
loop.run_until_complete(check())

# 输出：
# 主线程 ID: 12345
# async 函数线程 ID: 12345   ← 同一个线程！
```

`loop.run_until_complete()` 的内部逻辑（伪代码）：

```Python
def run_until_complete(coroutine):
    task = 把协程包装成任务

    while task未完成:          # ← 在当前线程里转圈
        检查IO是否就绪()
        检查定时器是否到期()
        执行就绪的任务片段()    # ← 还是当前线程执行

    return task的结果
```

**调用 **`**run_until_complete()**`** 的线程就是执行 async 代码的线程，这个函数会阻塞当前线程直到完成。**

---

### 对应到 kimi-cli 的实际情况

```
主线程（线程 ID = 12345）
│
├─ Typer 解析命令（同步）          线程 12345
├─ web() 函数执行（同步）          线程 12345
├─ run_web_server() 执行（同步）   线程 12345
│
└─ uvicorn.run() 被调用
        │
        ├─ asyncio.new_event_loop()  ← 创建调度对象，不新建线程
        │
        └─ loop.run_until_complete(server.serve())
                │
                │  ← 事件循环开始转，仍在线程 12345 上
                │
                ├─ lifespan startup 执行        线程 12345
                ├─ 绑定 TCP 端口                线程 12345
                ├─ 等待浏览器请求（IO 等待）
                │       ↓ 请求来了
                ├─ FastAPI 处理请求             线程 12345
                ├─ KimiSoul 调用 LLM（IO 等待）
                │       ↓ LLM 返回
                ├─ 继续处理...                  线程 12345
                │
                ↓ Ctrl+C
                └─ loop.run_until_complete() 返回
                        │
                        主线程 12345 继续（run_web_server 也返回了）
```

**全程只有线程 12345（主线程），没有新线程被创建。**

---

### 那多个请求同时来，怎么并发处理？

这是 async 最精妙的地方——**用「让出控制权」代替「多线程」**。

```
时间轴（单线程 12345）：

t=0ms    请求A 到达，开始处理
t=1ms    请求A 需要等 LLM 返回（await），让出控制权
t=1ms    请求B 到达，开始处理        ← 事件循环立刻调度 B
t=2ms    请求B 需要等数据库，让出控制权
t=100ms  LLM 返回，请求A 继续处理   ← 事件循环调度 A 继续
t=101ms  数据库返回，请求B 继续处理
```

**关键字是 **`**await**`：每次 `await` 就是"我在等 IO，你去干别的事"，事件循环趁这个间隙去处理其他就绪的任务。

---

### 和多线程的根本区别

|  | 多线程 | asyncio 事件循环 |
| --- | --- | --- |
| 并发方式 | OS 抢占式切换 | 协程主动 `await` 让出 |
| 线程数量 | N个任务 = N个线程 | N个任务 = 1个线程 |
| 切换时机 | OS 随时打断 | 只在 `await` 处切换 |
| 数据竞争 | 需要加锁 | 天然无竞争（单线程） |
| 适合场景 | CPU 密集 | IO 密集（网络/文件） |

Web 服务器处理请求大量时间都在等 IO（等浏览器发数据、等 LLM 返回），所以用 asyncio 事件循环比多线程更高效。

---

### 一句话总结

**事件循环是在当前线程里运行的一个"任务调度员"，不新建线程。** `asyncio.new_event_loop()` 只是创建调度对象；`loop.run_until_complete()` 让当前线程进入调度循环，async 函数也在这同一个线程里执行。并发靠的不是线程切换，而是协程在 `await` 处主动让出控制权。

---

## lifespan 的 `yield`：暂停自己，而不是等人

这个困惑非常典型！关键在于：`**yield**`** 不是等某个人，而是把控制权还给 uvicorn，uvicorn 拿到之后就去干它的事了，**`**lifespan**`** 函数本身被「挂起」在 yield 这一行。**

---

### `yield` 在这里的真实语义

```Python
@asynccontextmanager
async def lifespan(app):
    # ── 第一段：startup ──
    runner = KimiCLIRunner()
    runner.start()   # pass，啥没做

    try:
        yield        # ← 函数在这里"冻结"，把控制权交给 uvicorn
                     #   uvicorn 拿到控制权后去开始接受请求
                     #   lifespan 函数本身挂起，不往下走
    finally:
        # ── 第二段：shutdown ──
        await runner.stop()   # 只有 uvicorn 主动"解冻"时才执行
```

`**yield**`** 不是在等什么东西返回，而是主动暂停自己。**

---

### 谁来"解冻"它？什么时候解冻？

是 **uvicorn** 在调用这个 context manager，它决定何时继续执行：

```Python
# uvicorn 内部对 lifespan 的使用（伪代码）
async def serve():
    async with lifespan(app):    # ← 进入：执行到 yield，暂停
        # yield 之后，uvicorn 执行到这里
        await start_accepting_requests()   # 开始接受请求（可能运行几小时）

    # ← 离开 with 块时：uvicorn 让 lifespan 从 yield 继续，执行 finally
```

`async with lifespan(app)` 等价于：

```Python
# 进入 with 块 = 执行到 yield 暂停
ctx = lifespan(app)
await ctx.__aenter__()   # 执行到 yield，停在这里

# with 块内部 = uvicorn 正常跑服务（可能几小时）
await start_accepting_requests()

# 离开 with 块 = 通知 lifespan 从 yield 继续
await ctx.__aexit__(...)  # lifespan 的 yield 之后代码执行（finally）
```

---

### 完整时间线

```
uvicorn 执行 async with lifespan(app):
    │
    ▼ 进入 with 块，驱动 lifespan 执行

lifespan 第一段执行：
    app.state.runner = KimiCLIRunner()
    runner.start()   → pass（就是注册一个空容器）
    到达 yield
    ← 函数挂起，控制权交回 uvicorn

    │
    ▼ uvicorn 拿到控制权

uvicorn：打印 "Application startup complete."
uvicorn：开始 accept() 循环，接受 HTTP/WebSocket 请求
    │
    │  [这里可能运行几分钟、几小时...]
    │  [lifespan 函数一直挂在 yield 那行，什么都不做]
    │
    ▼ Ctrl+C，uvicorn 开始关闭

uvicorn：退出 with 块，通知 lifespan 继续
    │
    ▼ lifespan 从 yield 之后恢复执行

lifespan finally 执行：
    await runner.stop()   → 停止所有 Worker 子进程

    │
    ▼ lifespan 函数结束

uvicorn：完全退出
```

---

### `yield` 的两种用法，不要混淆

在 Python 里 `yield` 有两种完全不同的用法：

**用法1：生成器（返回值）**

```Python
def gen():
    yield 1    # 返回值给调用者，然后暂停
    yield 2
    yield 3

for x in gen():
    print(x)   # 1, 2, 3
```

**用法2：context manager（交出控制权）← lifespan 用的**

```Python
@contextmanager
def my_ctx():
    print("进入")
    yield          # 不返回值，只是暂停，把控制权交给 with 块
    print("退出")

with my_ctx():
    print("with 块内部")
# 输出顺序：进入 → with块内部 → 退出
```

`lifespan` 里的 `yield` 属于**用法2**，没有返回值，就是一个**暂停点**，把控制权交给 `async with` 的调用者（uvicorn）。

---

### 为什么 `runner.start()` 是 pass？懒加载设计

`KimiCLIRunner` 在 lifespan startup 里被创建，但：

```Python
class KimiCLIRunner:
    def __init__(self):
        self._sessions: dict[UUID, SessionProcess] = {}  # 空字典
        self._lock = asyncio.Lock()

    def start(self):
        pass   # 什么都不做！
```

**启动时只建了一个空字典容器**，Worker 子进程不会预先启动。真正创建 Worker 子进程是在 **WebSocket 连接建立时**：

```Python
# sessions.py：session_stream() 里
session_process = await runner.get_or_create_session(session_id)  # 这时候才创建
await session_process.start()   # 这时候才 spawn 子进程
```

这是经典的**懒加载（lazy initialization）**：不在启动时预分配资源，而是在真正需要的时候才创建，节省内存，也加快了服务启动速度。

---

### 一句话总结

`yield` 在 lifespan 里的意思是：**"startup 完成了，我先挂着，你（uvicorn）去干你的事；等你要关闭的时候再叫我，我来执行 finally 清理。"** lifespan 函数会在 `yield` 这行**挂起几小时**，而不是立刻跑到 `finally`。`finally` 只在 uvicorn **主动退出 **`**async with**`** 块时**才触发。

---

## uvicorn 并发模型：真实源码解读

**全部在同一个线程，用事件循环并发处理 N 个请求。** 下面直接看 uvicorn 真实源码。

---

### 第一步：`server.run()` 进入事件循环

```Python
def run(self, sockets: list[socket.socket] | None = None) -> None:
    return asyncio_run(self.serve(sockets=sockets), loop_factory=self.config.get_loop_factory())
```

`asyncio_run()` = Python 标准库的 `asyncio.run()`，**在当前线程新建事件循环并运行**，不新建线程。

---

### 第二步：`_serve()` 的执行顺序

```Python
async def _serve(self, sockets: list[socket.socket] | None = None) -> None:
    ...
    await self.startup(sockets=sockets)   # 1. 启动（绑端口 + lifespan）
    if self.should_exit:
        return
    await self.main_loop()                # 2. 主循环（接受请求）
    await self.shutdown(sockets=sockets)  # 3. 关闭（lifespan shutdown）
```

三步顺序执行，全在同一个事件循环里。

---

### 第三步：`startup()` — 端口绑定是异步的

```Python
async def startup(self, sockets: list[socket.socket] | None = None) -> None:
    await self.lifespan.startup()    # ← 执行 lifespan yield 之前的代码
    ...
    loop = asyncio.get_running_loop()

    server = await loop.create_server(   # ← 绑定 TCP 端口（异步方式）
        create_protocol,
        host=config.host,
        port=config.port,
    )
```

关键是 `loop.create_server(create_protocol, ...)`：

- **绑定端口**是异步操作，不阻塞
- 注册了一个 `**create_protocol**`** 工厂函数**：每次新 TCP 连接来了，事件循环自动调用这个函数创建一个协议处理器
- 所有连接的数据收发都通过事件循环的 IO 多路复用（`select`/`epoll`/`kqueue`）驱动

---

### 第四步：`main_loop()` — 出乎意料的简单

```Python
async def main_loop(self) -> None:
    counter = 0
    should_exit = await self.on_tick(counter)
    while not should_exit:
        counter += 1
        counter = counter % 864000
        await asyncio.sleep(0.1)      # ← 每 0.1 秒让出一次控制权
        should_exit = await self.on_tick(counter)
```

`**main_loop**`** 本身几乎啥都不做！** 只是每 0.1 秒检查一下要不要退出。

**真正处理请求的在哪里？** 在 `await asyncio.sleep(0.1)` 让出控制权的那一刻，事件循环去处理所有已就绪的网络 IO，包括新连接、已有连接的数据读写。

---

### 多个请求同时来：并发原理全景

```
时间轴（单线程，同一个事件循环）

t=0ms   main_loop: await asyncio.sleep(0.1) 让出控制权
        │
        事件循环 IO 检查：发现 TCP 端口有新连接！
        │
t=0ms   浏览器A 连接 → 事件循环调用 create_protocol() 创建 ProtocolA
        浏览器B 连接 → 事件循环调用 create_protocol() 创建 ProtocolB
        │
t=1ms   ProtocolA 收到 HTTP 请求数据
        事件循环创建 asyncio.Task 处理 A 的请求（TaskA）
        │
t=1ms   ProtocolB 收到 WebSocket 升级请求
        事件循环创建 asyncio.Task 处理 B 的请求（TaskB）
        │
t=2ms   TaskA 执行：FastAPI 路由匹配，调用 list_sessions()
        list_sessions() 需要读文件：await asyncio.to_thread(...)
        TaskA 让出控制权
        │
t=2ms   TaskB 接着执行：FastAPI WebSocket 握手
        TaskB 等待用户发消息：await websocket.receive_text()
        TaskB 让出控制权
        │
t=5ms   文件读完了，TaskA 继续执行，返回 JSON 响应给浏览器A
        │
t=100ms 浏览器B 用户发消息，TaskB 继续执行，转发给 Worker 子进程
        │
...     [以此类推，N 个连接交替执行，全在一个线程]
```

这就是 `server_state.connections` 和 `server_state.tasks` 的作用：

```Python
class ServerState:
    def __init__(self) -> None:
        self.total_requests = 0
        self.connections: set[Protocols] = set()    # ← 所有活跃连接
        self.tasks: set[asyncio.Task[None]] = set() # ← 所有处理中的任务
        self.default_headers: list[tuple[bytes, bytes]] = []
```

N 个请求 = N 个 `asyncio.Task`，**全在同一个事件循环里，全在同一个线程上交替执行**。

---

### 有没有线程？有，但是另一个地方

`sessions.py` 的 `_read_loop` 里有一行：

```Python
await asyncio.to_thread(wire_file.exists)
```

`asyncio.to_thread()` 是专门用来把**阻塞的同步操作**（读文件、访问数据库等）扔到线程池里执行，避免阻塞事件循环。这时候才会用到线程，但这是**线程池线程**（Python 内置的 `ThreadPoolExecutor`），不是 uvicorn 为每个请求新建的线程。

---

### 一张图总结完整并发架构

```
操作系统进程（Python 主进程）
│
├─ 主线程（事件循环线程）
│    │
│    ├─ asyncio 事件循环 ← 所有 async 代码在这里运行
│    │    ├─ TaskA：处理浏览器A的 HTTP 请求
│    │    ├─ TaskB：处理浏览器B的 WebSocket
│    │    ├─ TaskC：处理浏览器C的 HTTP 请求
│    │    └─ main_loop：每0.1s检查是否退出
│    │
│    └─ 线程池（ThreadPoolExecutor）
│         ├─ 线程1：执行 to_thread(读文件) 等阻塞操作
│         └─ 线程2：备用
│
├─ Worker子进程1（session A 的 KimiCLI）  ← asyncio.create_subprocess_exec
├─ Worker子进程2（session B 的 KimiCLI）
└─ Worker子进程N...
```

**N 个 HTTP/WebSocket 请求 → 1 个线程 + N 个 asyncio.Task，靠 **`**await**`** 切换并发处理。**

---

## 新连接来了 → 代码走到哪里？完整链路追踪

从 uvicorn 源码追到 kimi-cli 代码，完整走一遍。

---

### 第一层：uvicorn 的 `loop.create_server(create_protocol)`

```Python
# uvicorn/server.py startup() 里
server = await loop.create_server(
    create_protocol,   # ← 工厂函数
    host="127.0.0.1",
    port=5494,
)
```

`loop.create_server()` 是 asyncio 的底层 API，它做了一件事：**告诉操作系统"在 5494 端口监听，每来一个新 TCP 连接，就调用 **`**create_protocol()**`** 创建一个处理器"**。

之后 uvicorn 进入 `main_loop()`，每 0.1 秒 `await asyncio.sleep(0.1)` 让出控制权。**在让出的间隙，事件循环检查 IO，发现有新连接就自动调用 **`**create_protocol()**`，完全不需要 `main_loop()` 主动去 accept。

---

### 第二层：HTTP 请求 vs WebSocket，走不同的路

**HTTP 请求（如 GET /api/sessions）：**

```
浏览器发出 HTTP 请求 GET /api/sessions
         ↓
asyncio 事件循环检测到新 TCP 连接 + 数据
         ↓
create_protocol() → H11Protocol（HTTP 解析器）
         ↓
H11Protocol 解析出 HTTP 请求
         ↓
创建 asyncio.Task，调用 FastAPI 的 ASGI 入口
         ↓
FastAPI 路由匹配 /api/sessions → list_sessions()
         ↓
list_sessions() 执行，返回 JSON
```

**WebSocket 连接（如 GET /api/sessions/{id}/stream）：**

```
浏览器发出 WebSocket 升级请求
GET /api/sessions/{id}/stream，带 Upgrade: websocket
         ↓
asyncio 事件循环检测到新 TCP 连接
         ↓
create_protocol() → H11Protocol 先解析 HTTP 握手
         ↓
检测到 Upgrade: websocket，切换到 WebSocket 协议
         ↓
创建 asyncio.Task，调用 FastAPI 路由
         ↓
路由匹配到 @router.websocket("/{session_id}/stream")
         ↓
session_stream() 函数开始执行
```

---

### 第三层：`session_stream()` 完整流程

**阶段1：鉴权**

```Python
expected_token = getattr(websocket.app.state, "session_token", None)
...
if expected_token:
    token = websocket.query_params.get("token")
    if not verify_token(token, expected_token):
        await websocket.close(code=4401, reason="Auth required")
        return

await websocket.accept()   # ← 通过鉴权，正式建立 WebSocket 连接
```

**阶段2：历史回放**

```Python
wire_file = session_dir / "wire.jsonl"
has_history = await asyncio.to_thread(wire_file.exists)   # 异步检查文件

if has_history:
    await session_process.add_websocket_and_begin_replay(websocket)  # 进入缓冲模式
    await replay_history(websocket, session_dir)  # 把历史消息逐条发给浏览器
```

**阶段3：启动 Worker 子进程**

```Python
await session_process.end_replay(websocket)   # 结束历史回放，刷新缓冲
await session_process.start()                 # ← 关键：spawn Worker 子进程
await session_process.send_status_snapshot(websocket)  # 发送当前状态给浏览器
```

`session_process.start()` 里：

```Python
self._process = await asyncio.create_subprocess_exec(
    *worker_cmd,           # python -m kimi_cli.web.runner.worker {session_id}
    stdin=asyncio.subprocess.PIPE,   # ← 写入 = 发消息给 worker
    stdout=asyncio.subprocess.PIPE,  # ← 读取 = 收 worker 的消息
    stderr=asyncio.subprocess.PIPE,
    limit=16 * 1024 * 1024,          # 16MB 缓冲（支持图片 base64）
)

self._read_task = asyncio.create_task(self._read_loop())  # ← 启动后台读取任务
```

`asyncio.create_task(_read_loop())` 非常关键：这个 Task 在**后台**一直运行，不阻塞 `session_stream()`。

**阶段4：消息转发循环**

```Python
while True:
    try:
        message = await websocket.receive_text()   # ← 等用户发消息（让出控制权）

        if session_process.is_busy:
            # 如果 session 忙，拒绝新 prompt
            ...
            continue

        await session_process.send_message(message)  # ← 把消息写入 Worker stdin
    except WebSocketDisconnect:
        break   # 断开连接，退出循环
```

---

### 第四层：`_read_loop()` — Worker 回复如何回到浏览器

```Python
async def _read_loop(self) -> None:
    while True:
        line = await self._process.stdout.readline()  # ← 等 Worker 输出（让出控制权）
        if not line:
            ...   # EOF 处理

        await self._broadcast(line.decode("utf-8").rstrip("\n"))  # ← 广播给所有 WebSocket

        # 解析消息类型，更新 session 状态
        msg = json.loads(line)
        match msg.get("method"):
            case "event":
                await self._handle_out_message(...)
            case _:
                ...
```

`_broadcast()` 把这行 JSON 发给**所有连着这个 session 的 WebSocket 客户端**（支持多个浏览器标签页同时看同一个 session）。

---

### 完整数据流：用户发消息到收到回复

```
用户在浏览器输入 "帮我写个排序算法" 并发送
         │
         ▼
浏览器 JS 发送 WebSocket 消息：
{"jsonrpc":"2.0","method":"prompt","id":"abc","params":{"user_input":"帮我写个排序算法"}}
         │
         ▼
事件循环检测到 WebSocket 有数据
session_stream() 的 await websocket.receive_text() 解除等待
         │
         ▼
session_process.send_message(message)
  → 解析出是 JSONRPCPromptMessage
  → _in_flight_prompt_ids.add("abc")    # 标记忙碌
  → emit_status("busy")                 # 通知浏览器"正在处理"
  → process.stdin.write(message + "\n") # 写入 Worker 子进程的 stdin
         │
         ▼  跨进程边界（主进程 → Worker 子进程）
         │
Worker 子进程：
  WireServer 从 stdin 读到一行 JSON-RPC prompt
  KimiSoul.run("帮我写个排序算法")
  → 调用 LLM API（流式）
         │
         ▼
LLM 开始返回 token（流式）：

  token "好" → WireServer 写入 stdout：
    {"method":"event","params":{"type":"ContentPart","text":"好"}}

  token "的" → stdout：
    {"method":"event","params":{"type":"ContentPart","text":"的"}}

  ...（每个 token 一行）
         │
         ▼  跨进程边界（Worker 子进程 → 主进程）
         │
_read_loop() 的 await self._process.stdout.readline() 解除等待
  → _broadcast("...ContentPart...")
  → 所有 WebSocket 客户端收到这行 JSON
         │
         ▼
浏览器 JS 收到 WebSocket 消息
  → 解析 ContentPart，追加到对话框
  → 用户看到文字实时出现 "好的，..."
         │
         ▼
KimiSoul 全部 token 生成完毕
Worker stdout：{"jsonrpc":"2.0","id":"abc","result":{}}  # TurnComplete

_read_loop：
  → _handle_out_message(JSONRPCSuccessResponse)
  → _in_flight_prompt_ids.remove("abc")  # 不再忙碌
  → emit_status("idle")                  # 通知浏览器"空闲了"
         │
         ▼
session_stream() 的 while True 循环继续
  await websocket.receive_text()  ← 又回来等用户下一条消息
```

---

### 两个并发 Task 同时运行

`session_stream()` 和 `_read_loop()` 是两个独立的 asyncio.Task，同时跑：

```
事件循环里同时存在：

Task1: session_stream()
  └─ while True:
       await websocket.receive_text()  ← 等用户发消息
       ↑ 挂在这里等的时候，事件循环去跑 Task2

Task2: _read_loop()
  └─ while True:
       await process.stdout.readline() ← 等 Worker 输出
       ↑ 挂在这里等的时候，事件循环去跑 Task1
```

两者都在等 IO，都不阻塞对方，事件循环在两者之间自由调度。这就是为什么**用户可以同时发消息，Worker 也可以同时往回推 token**，互不干扰。

---

## 一个端口同时处理 HTTP 和 WebSocket

整个 kimi web 只绑定一个端口，所有请求（HTTP + WebSocket）都走这一个端口。

---

### 从代码确认

```Python
def run_web_server(
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,   # ← DEFAULT_PORT = 5494
    ...
) -> None:
    ...
    uvicorn.run(
        "kimi_cli.web.app:create_app",
        factory=True,
        host=host,
        port=actual_port,   # ← 就这一个端口
        ...
    )
```

**一个 uvicorn 进程，一个端口，处理所有类型的请求。**

---

### 一个端口怎么同时处理 HTTP 和 WebSocket？

关键在于 **WebSocket 是 HTTP 的升级协议**，不需要单独端口：

```
浏览器发出普通 HTTP 请求：
GET /api/sessions HTTP/1.1
Host: 127.0.0.1:5494
         ↓ 5494 端口接收
         ↓ FastAPI 路由匹配 → list_sessions()
         ↓ 返回 JSON

浏览器发出 WebSocket 升级请求：
GET /api/sessions/{id}/stream HTTP/1.1
Host: 127.0.0.1:5494
Upgrade: websocket           ← 这个 Header 是关键
Connection: Upgrade
         ↓ 同一个 5494 端口接收
         ↓ uvicorn 检测到 Upgrade: websocket
         ↓ 协议从 HTTP 切换为 WebSocket（同一个 TCP 连接升级）
         ↓ FastAPI 路由匹配 → session_stream()
         ↓ 长连接，双向通信
```

WebSocket 握手本质上就是一次特殊的 HTTP 请求，握手完成后这条 TCP 连接"升级"成 WebSocket 连接，继续复用，**不需要换端口**。

---

### 5494 端口上同时跑的所有路由

| 请求类型 | 路径 | 协议 |
| --- | --- | --- |
| 获取 React 页面 | `GET /` | HTTP |
| 获取 session 列表 | `GET /api/sessions` | HTTP |
| 创建 session | `POST /api/sessions` | HTTP |
| **AI 对话** | `WS /api/sessions/{id}/stream` | **WebSocket** |
| 健康检查 | `GET /healthz` | HTTP |

---

## 验证：3 台电脑同时连接

```
电脑A（192.168.1.10） ──WebSocket──┐
电脑B（192.168.1.11） ──WebSocket──┤──→ 127.0.0.1:5494
电脑C（192.168.1.12） ──WebSocket──┘    （同一个 uvicorn 进程）
```

服务器内部，全部在同一个主线程（线程 ID = 12345）的事件循环里：

```
主线程（线程 ID = 12345）
└─ asyncio 事件循环
     │
     ├─ Task: session_stream(session_A)   ← 电脑A 的协程
     │    └─ await websocket.receive_text()  # 挂起，等A发消息
     │
     ├─ Task: _read_loop(session_A)       ← 读 A 的 Worker 输出
     │    └─ await process.stdout.readline()  # 挂起，等LLM返回
     │
     ├─ Task: session_stream(session_B)   ← 电脑B 的协程
     │    └─ await websocket.receive_text()  # 挂起，等B发消息
     │
     ├─ Task: _read_loop(session_B)
     │    └─ await process.stdout.readline()
     │
     ├─ Task: session_stream(session_C)   ← 电脑C 的协程
     │    └─ await websocket.receive_text()
     │
     └─ Task: main_loop()
          └─ await asyncio.sleep(0.1)     # 每0.1s检查要不要退出
```

**全部在线程 12345 上，6 个协程，没有任何新线程。**

---

## Worker 子进程是独立的

虽然"处理 WebSocket 连接"的协程都在主线程，但每个 session 的 **AI 计算（KimiSoul + LLM 调用）** 是在独立的子进程里跑的：

```
主进程（主线程，事件循环）
│  负责：HTTP路由、WebSocket收发、消息转发
│
├─ Worker子进程（电脑A的session）  ← 独立进程，有自己的事件循环
│    KimiSoul → 调用LLM API
│
├─ Worker子进程（电脑B的session）  ← 独立进程
│    KimiSoul → 调用LLM API
│
└─ Worker子进程（电脑C的session）  ← 独立进程
     KimiSoul → 调用LLM API
```

主进程和 Worker 子进程通过 **stdin/stdout 管道**通信（JSON-RPC）。

---

## 完整的并发层次

| 层次 | 并发方式 | 数量 |
| --- | --- | --- |
| WebSocket 连接管理 | asyncio 协程（单线程） | N 个连接 = N 个 Task |
| AI 计算（KimiSoul） | 子进程（独立内存空间） | 每 session 一个进程 |
| 文件/IO 阻塞操作 | 线程池（`to_thread`） | 按需借用 |

---

### 一句话总结

**不同电脑的 WebSocket 连接本质上是同一个线程上的不同协程**，靠 `await` 切换调度，没有线程切换开销。但 AI 计算那部分（KimiSoul）跑在独立的子进程里，一个 session 一个进程，进程之间完全隔离。
