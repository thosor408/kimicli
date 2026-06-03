#!/usr/bin/env python3
"""
详细讲解 _run 函数在创建 session 之后的剩余部分
展示执行流程和各个组件的作用
"""

print("=" * 80)
print("_run 函数后半部分详解")
print("=" * 80)

print("""
前情提要:
前面我们讲解了 Session.create() 创建会话,现在继续讲解后面的流程。

整体结构:
  1. 处理额外目录 (--add-dir)
  2. 创建 KimiCLI 实例
  3. 重定向 stderr 到日志
  4. 根据 UI 模式运行
  5. 处理热重载异常
  6. 返回结果
""")

# ============================================================
# 第1部分: 处理额外目录 (--add-dir)
# ============================================================

print("\n" + "=" * 80)
print("第1部分: 处理额外目录 (--add-dir 参数)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/cli/__init__.py:502-522

核心逻辑:
  if local_add_dirs:                                    # 如果用户提供了 --add-dir
      from kimi_cli.utils.path import is_within_directory

      canonical_work_dir = work_dir.canonical()         # 获取工作目录的规范路径
      changed = False

      for d in local_add_dirs:                          # 遍历每个额外目录
          dir_path = KaosPath.unsafe_from_local_path(d).canonical()
          dir_str = str(dir_path)

          # 跳过已经在 work_dir 内的目录 (无需额外添加)
          if is_within_directory(dir_path, canonical_work_dir):
              logger.info("Skipping --add-dir {dir}: already within working directory")
              continue

          # 如果这个目录还没添加过,则添加
          if dir_str not in session.state.additional_dirs:
              session.state.additional_dirs.append(dir_str)
              changed = True

      # 如果有变化,保存 session 状态
      if changed:
          session.save_state()

作用:
  允许用户通过 --add-dir 参数让 Agent 访问工作目录之外的其他目录。

  例如:
    kimi --work-dir /project/backend \\
         --add-dir /project/frontend \\
         --add-dir /project/shared

  这样 Agent 就可以同时访问:
    - /project/backend (工作目录)
    - /project/frontend (额外目录1)
    - /project/shared (额外目录2)

为什么要跳过 work_dir 内的目录?
  因为 work_dir 内的所有内容本身就可以访问,无需重复添加。

  例如:
    --work-dir /project
    --add-dir /project/subdir  ← 跳过! 已经在 work_dir 内

为什么要 canonical()?
  将路径规范化,避免重复添加:
    /project/dir  和  /project/../project/dir  是同一个路径
  canonical() 会统一处理为规范形式。

为什么只有 changed 才 save_state()?
  避免不必要的磁盘写入,优化性能。
""")

# 示例演示
print("\n【示例演示】")
print("-" * 80)

class MockSession:
    """模拟 Session 对象"""
    class State:
        def __init__(self):
            self.additional_dirs = []

    def __init__(self):
        self.state = self.State()
        self.save_count = 0

    def save_state(self):
        self.save_count += 1
        print(f"  📁 保存 session 状态 (第 {self.save_count} 次)")

def simulate_add_dirs(session, local_add_dirs, work_dir="/project"):
    """模拟添加目录的逻辑"""
    print(f"\n输入:")
    print(f"  work_dir: {work_dir}")
    print(f"  local_add_dirs: {local_add_dirs}")
    print(f"  当前 additional_dirs: {session.state.additional_dirs}")

    changed = False

    for d in local_add_dirs:
        # 简化版逻辑 (实际代码更复杂)
        if d.startswith(work_dir + "/"):
            print(f"  ⏭️  跳过 {d} (已在 work_dir 内)")
            continue

        if d not in session.state.additional_dirs:
            print(f"  ✅ 添加 {d}")
            session.state.additional_dirs.append(d)
            changed = True
        else:
            print(f"  ⏭️  跳过 {d} (已存在)")

    if changed:
        session.save_state()
    else:
        print("  ℹ️  无变化,不保存")

    print(f"\n输出:")
    print(f"  最终 additional_dirs: {session.state.additional_dirs}")

# 场景1: 添加有效目录
print("\n场景1: 添加有效的额外目录")
session1 = MockSession()
simulate_add_dirs(session1, ["/other/dir1", "/other/dir2"])

# 场景2: 跳过 work_dir 内的目录
print("\n场景2: 跳过 work_dir 内的目录")
session2 = MockSession()
simulate_add_dirs(session2, ["/project/subdir", "/other/dir"])

# 场景3: 重复添加 (幂等性)
print("\n场景3: 重复添加同一目录")
session3 = MockSession()
simulate_add_dirs(session3, ["/other/dir"])
simulate_add_dirs(session3, ["/other/dir"])  # 第二次添加

# ============================================================
# 第2部分: 创建 KimiCLI 实例
# ============================================================

print("\n" + "=" * 80)
print("第2部分: 创建 KimiCLI 实例")
print("=" * 80)

print("""
代码位置: src/kimi_cli/cli/__init__.py:524-536

核心逻辑:
  instance = await KimiCLI.create(
      session,                              # 传入刚创建的 session
      config=config,                        # 用户配置
      model_name=model_name,                # 模型名称 (如 "gpt-4")
      thinking=thinking,                    # 是否启用思维链
      yolo=yolo or (ui == "print"),         # 自动批准模式
      agent_file=agent_file,                # Agent 配置文件
      mcp_configs=mcp_configs,              # MCP 工具配置
      skills_dir=skills_dir,                # 技能目录
      max_steps_per_turn=max_steps_per_turn,         # 每轮最大步数
      max_retries_per_step=max_retries_per_step,     # 每步最大重试次数
      max_ralph_iterations=max_ralph_iterations,     # Ralph 最大迭代次数
  )

作用:
  KimiCLI.create() 是一个异步工厂方法,负责初始化整个 Agent 系统:

  1. 加载配置 (config)
  2. 初始化 LLM 提供商 (model_name)
  3. 构建 Runtime 环境
  4. 加载 Agent 规范 (agent_file)
  5. 恢复 Context (从 session)
  6. 初始化 Toolset (包括 MCP 工具)
  7. 构建 KimiSoul (Agent 核心逻辑)
  8. 返回 KimiCLI 实例

关键参数说明:

  session:
    - 包含工作目录、会话ID、上下文文件等
    - KimiSoul 会从 session.context_file 恢复历史对话

  yolo or (ui == "print"):
    - yolo: 自动批准所有工具调用 (危险操作需谨慎!)
    - print 模式自动启用 yolo (因为是非交互式的)

  agent_file:
    - 指定 Agent 的配置文件 (YAML)
    - 默认使用 src/kimi_cli/agents/default/agent.yaml

  mcp_configs:
    - MCP (Model Context Protocol) 工具配置
    - 支持加载外部工具扩展

  max_steps_per_turn:
    - 单轮对话中 Agent 最多执行多少步
    - 防止无限循环

  max_retries_per_step:
    - 单个步骤失败后最多重试几次
    - 提高鲁棒性

为什么用 await?
  因为 KimiCLI.create() 内部有大量异步操作:
    - 读取配置文件
    - 初始化 LLM 客户端 (网络请求)
    - 加载 Agent 规范
    - 恢复 Context (文件 I/O)
""")

# ============================================================
# 第3部分: 重定向 stderr
# ============================================================

print("\n" + "=" * 80)
print("第3部分: 重定向 stderr 到日志")
print("=" * 80)

print("""
代码位置: src/kimi_cli/cli/__init__.py:537-539

核心逻辑:
  # Install stderr redirection only after initialization succeeded, so runtime
  # stderr noise is captured into logs without hiding startup failures.
  redirect_stderr_to_logger()

作用:
  将标准错误 (stderr) 重定向到日志系统,这样:
    - 运行时的错误/警告会被记录到日志文件
    - 不会污染终端输出
    - 方便调试和问题排查

为什么在 KimiCLI.create() 之后才重定向?
  关键注释已经说明了:
    "只在初始化成功后才重定向,这样启动失败时的错误不会被隐藏"

  时间线:
    1. KimiCLI.create() 前: stderr 正常输出到终端
       → 如果初始化失败,用户能直接看到错误信息

    2. KimiCLI.create() 后: stderr 重定向到日志
       → 运行时的噪音被捕获,不影响终端体验

示例:
  初始化阶段 (重定向前):
    Error: Cannot load config file ~/.kimi/config.toml
    ↑ 直接输出到终端,用户立即看到

  运行时阶段 (重定向后):
    DeprecationWarning: use new API instead
    ↑ 被捕获到日志文件,不干扰用户
""")

# ============================================================
# 第4部分: 根据 UI 模式运行
# ============================================================

print("\n" + "=" * 80)
print("第4部分: 根据 UI 模式运行")
print("=" * 80)

print("""
代码位置: src/kimi_cli/cli/__init__.py:540-560

核心逻辑:
  try:
      match ui:
          case "shell":
              succeeded = await instance.run_shell(prompt)

          case "print":
              succeeded = await instance.run_print(
                  input_format or "text",
                  output_format or "text",
                  prompt,
                  final_only=final_message_only,
              )

          case "acp":
              if prompt is not None:
                  logger.warning("ACP server ignores prompt argument")
              await instance.run_acp()
              succeeded = True

          case "wire":
              if prompt is not None:
                  logger.warning("Wire server ignores prompt argument")
              await instance.run_wire_stdio()
              succeeded = True

作用:
  根据用户选择的 UI 模式,启动相应的界面:

  ┌──────────┬─────────────────────────────────────────┐
  │ UI 模式  │ 说明                                    │
  ├──────────┼─────────────────────────────────────────┤
  │ shell    │ 交互式终端 (默认)                      │
  │          │ - TUI 界面                              │
  │          │ - 支持 Slash 命令                       │
  │          │ - 实时流式输出                          │
  ├──────────┼─────────────────────────────────────────┤
  │ print    │ 非交互式打印模式                        │
  │          │ - 适合脚本/管道                         │
  │          │ - 支持格式化输入/输出                   │
  │          │ - 自动启用 yolo                         │
  ├──────────┼─────────────────────────────────────────┤
  │ acp      │ ACP (Agent Communication Protocol) 服务 │
  │          │ - 用于 IDE 集成                         │
  │          │ - 长期运行的服务器                      │
  │          │ - 忽略 prompt 参数                      │
  ├──────────┼─────────────────────────────────────────┤
  │ wire     │ Wire 协议 stdio 服务                    │
  │          │ - 用于进程间通信                        │
  │          │ - 基于 JSON Lines                       │
  │          │ - 忽略 prompt 参数                      │
  └──────────┴─────────────────────────────────────────┘

详细说明:

【shell 模式】
  succeeded = await instance.run_shell(prompt)

  - 默认模式,启动交互式 TUI
  - prompt 是初始提示词 (可选)
  - 用户可以输入多轮对话
  - 支持 Slash 命令: /help, /reset, /skill:xxx 等
  - succeeded 表示是否成功执行

【print 模式】
  succeeded = await instance.run_print(
      input_format or "text",      # 输入格式: text/json
      output_format or "text",     # 输出格式: text/json/markdown
      prompt,                      # 用户提示词
      final_only=final_message_only,  # 只输出最终消息
  )

  - 非交互式,执行一次后退出
  - 适合 CI/CD 管道: kimi --print "Fix the bug" | tee result.txt
  - 自动启用 yolo (不需要用户批准)
  - 支持格式化输入/输出 (便于脚本处理)

【acp 模式】
  await instance.run_acp()
  succeeded = True

  - 启动 ACP 服务器 (用于 IDE 集成)
  - 长期运行,不会主动退出
  - 通过网络协议与 IDE 通信
  - 忽略 prompt 参数 (因为 IDE 会发送消息)

【wire 模式】
  await instance.run_wire_stdio()
  succeeded = True

  - 启动 Wire 协议 stdio 服务
  - 通过标准输入/输出通信 (JSON Lines)
  - 用于进程间通信 (IPC)
  - 忽略 prompt 参数 (从 stdin 读取)

为什么 acp/wire 忽略 prompt?
  因为这两种模式是服务器模式,prompt 由客户端 (IDE 或其他进程) 提供,
  不应该从命令行参数读取。
""")

# ============================================================
# 第5部分: 处理热重载异常
# ============================================================

print("\n" + "=" * 80)
print("第5部分: 处理热重载异常 (Reload)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/cli/__init__.py:561-564

核心逻辑:
  except Reload as e:
      if e.session_id is None:
          raise Reload(session_id=session.id) from e
      raise

作用:
  处理热重载请求,支持在运行时切换 session 或重新加载配置。

什么是 Reload 异常?
  一个特殊的异常,用于触发配置/session 的重新加载。

  定义 (简化版):
    class Reload(Exception):
        def __init__(self, session_id: str | None = None):
            self.session_id = session_id

异常流向:
  instance.run_shell()
      ↓ 用户执行某个触发重载的操作 (如 /reload)
  raise Reload(session_id=new_session_id)
      ↓ 捕获
  except Reload as e:
      ↓ 补充 session_id (如果没有)
  if e.session_id is None:
      raise Reload(session_id=session.id)
      ↓ 重新抛出
  raise
      ↓ 被外层 _reload_loop 捕获
  except Reload as e:
      session_id = e.session_id
      continue  # 重新执行 _run(session_id)

为什么要检查 e.session_id is None?
  确保异常中包含 session_id 信息,方便外层 _reload_loop 知道要重载哪个 session。

  场景:
    - 如果异常已经包含 session_id,直接抛出
    - 如果异常不包含 session_id,补充当前 session 的 ID 再抛出

完整流程示意:

  _reload_loop()
    ↓
  while True:
      try:
          _run(session_id)  ← 执行
            ↓
          instance.run_shell()  ← 运行
            ↓
          用户输入 /reload
            ↓
          raise Reload(session_id="new_session")  ← 抛出异常
            ↓
      except Reload as e:
          session_id = e.session_id  ← 捕获异常
          continue  ← 重新循环,用新 session_id 执行 _run()
""")

# 模拟演示
print("\n【示例演示】")
print("-" * 80)

class Reload(Exception):
    """模拟 Reload 异常"""
    def __init__(self, session_id=None):
        self.session_id = session_id

def simulate_reload_handling(current_session_id, exception_session_id):
    """模拟 Reload 异常处理"""
    print(f"\n当前 session_id: {current_session_id}")
    print(f"异常中的 session_id: {exception_session_id}")

    try:
        # 模拟抛出 Reload 异常
        raise Reload(session_id=exception_session_id)
    except Reload as e:
        print(f"\n捕获到 Reload 异常")

        if e.session_id is None:
            print(f"  ℹ️  异常没有 session_id,补充为当前 session: {current_session_id}")
            raise Reload(session_id=current_session_id) from e
        else:
            print(f"  ✅ 异常已包含 session_id: {e.session_id}")
            raise

# 场景1: 异常已包含 session_id
print("\n场景1: 异常已包含 session_id")
try:
    simulate_reload_handling("session_123", "session_456")
except Reload as e:
    print(f"外层捕获: session_id={e.session_id}")

# 场景2: 异常没有 session_id
print("\n场景2: 异常没有 session_id")
try:
    simulate_reload_handling("session_123", None)
except Reload as e:
    print(f"外层捕获: session_id={e.session_id}")

# ============================================================
# 第6部分: 返回结果
# ============================================================

print("\n" + "=" * 80)
print("第6部分: 返回结果")
print("=" * 80)

print("""
代码位置: src/kimi_cli/cli/__init__.py:566

核心逻辑:
  return session, succeeded

作用:
  返回执行结果给调用者 (_reload_loop)。

返回值:
  - session: Session 对象,包含本次运行的所有上下文
  - succeeded: bool,表示是否成功执行
    * True: 正常完成
    * False: 遇到错误或用户中断

_reload_loop 如何使用返回值?

  last_session, succeeded = await _run(session_id)

  await _post_run(last_session, succeeded)
    ↓
  if not succeeded:
      return  # 失败,不更新元数据

  if last_session.is_empty():
      await last_session.delete()  # 删除空 session
  else:
      work_dir_meta.last_session_id = last_session.id  # 更新最后使用的 session

关键点:
  - session 用于后续处理 (更新元数据、清理空 session)
  - succeeded 决定是否更新元数据 (失败则不更新)
""")

# ============================================================
# 完整流程总结
# ============================================================

print("\n" + "=" * 80)
print("完整流程总结")
print("=" * 80)

summary = """
_run 函数执行流程 (后半部分):

1. 📁 处理额外目录 (--add-dir)
   ├─ 规范化路径
   ├─ 跳过 work_dir 内的目录
   ├─ 添加到 session.state.additional_dirs
   └─ 如有变化则保存状态

2. 🏗️  创建 KimiCLI 实例
   ├─ 加载配置和模型
   ├─ 构建 Runtime 和 Agent
   ├─ 初始化 Toolset (含 MCP)
   ├─ 恢复 Context (从 session)
   └─ 返回 KimiCLI 实例

3. 📝 重定向 stderr 到日志
   └─ 捕获运行时噪音,不污染终端

4. 🚀 根据 UI 模式运行
   ├─ shell:  交互式 TUI (默认)
   ├─ print:  非交互式打印 (脚本友好)
   ├─ acp:    ACP 服务器 (IDE 集成)
   └─ wire:   Wire stdio 服务 (IPC)

5. 🔄 处理热重载异常
   ├─ 捕获 Reload 异常
   ├─ 补充 session_id (如果需要)
   └─ 重新抛出给外层 _reload_loop

6. ✅ 返回结果
   └─ (session, succeeded) → _reload_loop → _post_run

调用链总览:

  cli()
    ↓
  kimi()
    ↓
  asyncio.run(_reload_loop(session_id))
    ↓
  while True:
      _run(session_id)  ← 我们刚讲解的部分
        ↓
        1. Session.create/find/continue_
        2. 处理 --add-dir
        3. KimiCLI.create()
        4. redirect_stderr_to_logger()
        5. instance.run_shell/print/acp/wire()  ← Agent 核心循环
        6. 返回 (session, succeeded)
        ↓
      如果没有 Reload 异常,break
        ↓
  _post_run(last_session, succeeded)
    ↓
  返回是否切换到 Web UI

关键设计思想:

1. 异步架构:
   整个流程都是异步的,保证不阻塞事件循环。

2. 热重载:
   通过异常机制支持运行时重载配置/session。

3. 多 UI 模式:
   统一底层逻辑,支持多种前端 (shell/print/acp/wire)。

4. 状态持久化:
   Session 状态 (additional_dirs) 会持久化到磁盘。

5. 错误处理:
   分离初始化错误 (直接输出) 和运行时错误 (记录日志)。
"""

print(summary)

print("\n" + "=" * 80)
print("演示结束 - 希望你现在理解了 _run 函数的后半部分!")
print("=" * 80)

