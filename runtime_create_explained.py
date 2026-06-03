#!/usr/bin/env python3
"""
详细讲解 Runtime.create() 的创建过程
展示 Agent 运行时环境的初始化流程
"""

print("=" * 80)
print("Runtime.create() 详解")
print("=" * 80)

print("""
前情提要:
在 KimiCLI.create() 的第7步,需要创建 Runtime 环境:
  runtime = await Runtime.create(config, oauth, llm, session, yolo, skills_dir)

Runtime 是什么?
  Runtime 是 Agent 的运行时环境,包含了 Agent 执行所需的所有上下文信息。

整体流程 (7个步骤):
  1. 并发收集基础信息 (目录列表、AGENTS.md、环境信息)
  2. 发现和格式化技能 (Skills)
  3. 恢复和验证额外目录 (Additional Dirs)
  4. 格式化额外目录信息
  5. 合并批准模式配置 (Approval)
  6. 构建内置参数 (Builtin Args)
  7. 返回 Runtime 实例
""")

# ============================================================
# 第1步: 并发收集基础信息
# ============================================================

print("\n" + "=" * 80)
print("第1步: 并发收集基础信息")
print("=" * 80)

print("""
代码位置: src/kimi_cli/soul/agent.py:82-86

核心逻辑:
  ls_output, agents_md, environment = await asyncio.gather(
      list_directory(session.work_dir),
      load_agents_md(session.work_dir),
      Environment.detect(),
  )

作用:
  使用 asyncio.gather() 并发执行三个异步任务,提高效率。

【任务1】list_directory(session.work_dir)
  目的: 列出工作目录的文件和子目录

  返回: 类似 `ls` 命令的输出字符串

  示例:
    /Users/thosor/project
    ├── src/
    ├── tests/
    ├── README.md
    └── pyproject.toml

  用途:
    - 注入到系统提示 (KIMI_WORK_DIR_LS)
    - 让 Agent 了解项目结构
    - 方便 Agent 找到相关文件

【任务2】load_agents_md(session.work_dir)
  目的: 加载项目根目录的 AGENTS.md 文件

  查找顺序:
    1. AGENTS.md (大写)
    2. agents.md (小写)

  AGENTS.md 是什么?
    - 项目级的 Agent 使用指南
    - 包含项目特定的规则、约定、技巧
    - 类似 README 但专门给 Agent 看的

  示例内容:
    # Agent 使用指南

    ## 项目结构
    - src/ - 源代码
    - tests/ - 测试代码

    ## 编码规范
    - 使用 Black 格式化
    - 最大行长 100

    ## 测试命令
    - make test
    - make lint

  用途:
    - 注入到系统提示 (KIMI_AGENTS_MD)
    - 让 Agent 遵守项目特定规则
    - 提供项目上下文

【任务3】Environment.detect()
  目的: 检测当前运行环境

  检测内容:
    - 操作系统 (macOS/Linux/Windows)
    - Shell 类型 (bash/zsh/fish)
    - Python 版本
    - 工作目录路径
    - 用户信息

  返回: Environment 对象

  用途:
    - 供工具函数使用 (如 shell 工具需要知道 shell 类型)
    - 记录日志和诊断
    - 适配不同平台的行为

为什么用 asyncio.gather()?
  三个任务可以并发执行,不互相依赖:
    - list_directory: 读取文件系统
    - load_agents_md: 读取文件
    - Environment.detect: 检测环境

  并发执行可以节省时间:
    顺序执行: t1 + t2 + t3 = 0.5 + 0.3 + 0.2 = 1.0 秒
    并发执行: max(t1, t2, t3) = max(0.5, 0.3, 0.2) = 0.5 秒
""")

# 示例演示
print("\n【示例演示】")
print("-" * 80)

import asyncio

async def simulate_gather():
    """模拟 asyncio.gather() 的并发执行"""

    async def task1():
        print("  [Task 1] list_directory 开始...")
        await asyncio.sleep(0.5)  # 模拟 I/O
        print("  [Task 1] list_directory 完成")
        return "src/\ntests/\nREADME.md"

    async def task2():
        print("  [Task 2] load_agents_md 开始...")
        await asyncio.sleep(0.3)  # 模拟 I/O
        print("  [Task 2] load_agents_md 完成")
        return "# Agent Guide\n..."

    async def task3():
        print("  [Task 3] Environment.detect 开始...")
        await asyncio.sleep(0.2)  # 模拟 I/O
        print("  [Task 3] Environment.detect 完成")
        return "macOS"

    print("\n并发执行三个任务:")
    import time
    start = time.time()

    results = await asyncio.gather(task1(), task2(), task3())

    elapsed = time.time() - start
    print(f"\n总耗时: {elapsed:.2f} 秒")
    print(f"返回结果: {len(results)} 个")
    print("\n注意: 三个任务几乎同时开始,总耗时 ≈ max(0.5, 0.3, 0.2) = 0.5 秒")

asyncio.run(simulate_gather())

# ============================================================
# 第2步: 发现和格式化技能 (Skills)
# ============================================================

print("\n" + "=" * 80)
print("第2步: 发现和格式化技能 (Skills)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/soul/agent.py:88-100

核心逻辑:
  # 解析技能目录路径
  skills_roots = await resolve_skills_roots(session.work_dir, skills_dir_override=skills_dir)

  # 从目录中发现技能
  skills = await discover_skills_from_roots(skills_roots)

  # 按名称索引技能
  skills_by_name = index_skills(skills)

  logger.info("Discovered {count} skill(s)", count=len(skills))

  # 格式化技能信息
  skills_formatted = "\\n".join(
      (
          f"- {skill.name}\\n"
          f"  - Path: {skill.skill_md_file}\\n"
          f"  - Description: {skill.description}"
      )
      for skill in skills
  )

Skills (技能) 是什么?
  技能是可复用的 Agent 任务脚本,类似"插件"或"宏"。

技能的结构:
  .agents/skills/
  ├── gen-docs/
  │   ├── SKILL.md         ← 技能定义和执行逻辑
  │   └── template.md      ← 可选的模板文件
  ├── gen-rust/
  │   └── SKILL.md
  └── pull-request/
      └── SKILL.md

SKILL.md 示例:
  # 生成文档技能

  当用户请求 "更新文档" 时,执行以下步骤:

  1. 读取 src/ 目录的所有 Python 文件
  2. 提取 docstring
  3. 生成 Markdown 文档
  4. 保存到 docs/ 目录

技能发现流程:

  1. resolve_skills_roots() - 确定技能搜索路径
     ├─ 优先: skills_dir (命令行指定)
     ├─ 其次: .agents/skills/ (项目级)
     └─ 最后: ~/.kimi/skills/ (全局)

  2. discover_skills_from_roots() - 扫描目录
     ├─ 遍历所有根目录
     ├─ 查找 SKILL.md 文件
     ├─ 解析技能元数据 (名称、描述)
     └─ 返回 Skill 对象列表

  3. index_skills() - 建立索引
     ├─ 将 list[Skill] 转为 dict[str, Skill]
     └─ 方便通过名称快速查找

格式化后的 skills_formatted 示例:
  - gen-docs
    - Path: .agents/skills/gen-docs/SKILL.md
    - Description: Update Kimi Code CLI user documentation.

  - gen-rust
    - Path: .agents/skills/gen-rust/SKILL.md
    - Description: Sync Rust implementation with Python changes.

  - pull-request
    - Path: .agents/skills/pull-request/SKILL.md
    - Description: Create and submit a GitHub Pull Request.

用途:
  - 注入到系统提示 (KIMI_SKILLS)
  - Agent 可以看到可用的技能列表
  - 用户可以通过 /skill:xxx 命令调用技能
""")

# ============================================================
# 第3步: 恢复和验证额外目录
# ============================================================

print("\n" + "=" * 80)
print("第3步: 恢复和验证额外目录 (Additional Dirs)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/soul/agent.py:102-119

核心逻辑:
  additional_dirs: list[KaosPath] = []
  pruned = False
  valid_dir_strs: list[str] = []

  # 遍历 session 中保存的额外目录
  for dir_str in session.state.additional_dirs:
      d = KaosPath(dir_str).canonical()

      # 验证目录是否仍然存在
      if await d.is_dir():
          additional_dirs.append(d)
          valid_dir_strs.append(dir_str)
      else:
          logger.warning("Additional directory no longer exists, removing from state: {dir}")
          pruned = True

  # 如果有失效目录,更新 session 状态
  if pruned:
      session.state.additional_dirs = valid_dir_strs
      session.save_state()

Additional Dirs (额外目录) 是什么?
  通过 --add-dir 参数添加的工作目录之外的其他目录。

为什么需要额外目录?
  有时 Agent 需要访问多个目录:
    - 前端代码在 /project/frontend
    - 后端代码在 /project/backend
    - 共享库在 /project/shared

  可以通过 --add-dir 让 Agent 同时访问多个目录:
    kimi --work-dir /project/backend \\
         --add-dir /project/frontend \\
         --add-dir /project/shared

验证流程:

  1. 从 session.state.additional_dirs 读取保存的目录列表

  2. 逐个验证目录是否仍然存在:
     ✅ 存在 → 添加到 additional_dirs
     ❌ 不存在 → 记录警告,标记为 pruned

  3. 如果有失效目录 (pruned=True):
     - 更新 session.state.additional_dirs (移除失效的)
     - 调用 session.save_state() 持久化

为什么要验证?
  - 目录可能被删除 (用户手动删除、挂载失效等)
  - 避免 Agent 尝试访问不存在的目录
  - 保持 session 状态的准确性

canonical() 的作用:
  将路径规范化,消除 .. 和符号链接:
    /project/../project/dir  → /project/dir
    /project/link            → /project/real_dir

示例场景:
  # 第1次运行
  kimi --work-dir /project \\
       --add-dir /mnt/external

  # external 目录被保存到 session.state.additional_dirs
  session.state.additional_dirs = ["/mnt/external"]

  # 第2次运行 (挂载已卸载)
  kimi --continue

  # 验证时发现 /mnt/external 不存在
  logger.warning("Additional directory no longer exists: /mnt/external")

  # 从 session 状态中移除
  session.state.additional_dirs = []
  session.save_state()
""")

# ============================================================
# 第4步: 格式化额外目录信息
# ============================================================

print("\n" + "=" * 80)
print("第4步: 格式化额外目录信息")
print("=" * 80)

print("""
代码位置: src/kimi_cli/soul/agent.py:121-134

核心逻辑:
  additional_dirs_info = ""

  if additional_dirs:
      parts: list[str] = []

      for d in additional_dirs:
          try:
              # 列出目录内容
              dir_ls = await list_directory(d)
          except OSError:
              logger.warning("Cannot list additional directory, skipping listing: {dir}")
              dir_ls = "[directory not readable]"

          # 格式化为 Markdown
          parts.append(f"### `{d}`\\n\\n```\\n{dir_ls}\\n```")

      additional_dirs_info = "\\n\\n".join(parts)

作用:
  将额外目录及其内容格式化为 Markdown,注入到系统提示。

格式化示例:
  ### `/project/frontend`

  ```
  src/
  ├── components/
  ├── pages/
  └── App.tsx
  public/
  package.json
  ```

  ### `/project/shared`

  ```
  utils/
  types/
  constants.ts
  ```

为什么要列出目录内容?
  - 让 Agent 了解额外目录的结构
  - 方便 Agent 找到相关文件
  - 提供上下文信息

错误处理:
  如果目录不可读 (权限问题等):
    - 捕获 OSError
    - 记录警告
    - 显示 "[directory not readable]"
    - 继续处理其他目录

用途:
  注入到系统提示 (KIMI_ADDITIONAL_DIRS_INFO)
""")

# ============================================================
# 第5步: 合并批准模式配置
# ============================================================

print("\n" + "=" * 80)
print("第5步: 合并批准模式配置 (Approval)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/soul/agent.py:136-151

核心逻辑:
  # 合并 CLI 标志和 session 状态
  effective_yolo = yolo or session.state.approval.yolo
  saved_actions = set(session.state.approval.auto_approve_actions)

  # 定义状态变化回调
  def _on_approval_change() -> None:
      session.state.approval.yolo = approval_state.yolo
      session.state.approval.auto_approve_actions = set(approval_state.auto_approve_actions)
      session.save_state()

  # 创建 ApprovalState
  approval_state = ApprovalState(
      yolo=effective_yolo,
      auto_approve_actions=saved_actions,
      on_change=_on_approval_change,
  )

Approval (批准机制) 是什么?
  控制 Agent 执行工具调用时是否需要用户批准。

两种模式:

  1. yolo (You Only Live Once)
     - True: 自动批准所有工具调用
     - False: 需要用户逐个批准

  2. auto_approve_actions (白名单)
     - 列出自动批准的特定操作
     - 例如: {"read_file", "list_directory"}
     - 其他操作仍需批准

配置来源优先级:

  effective_yolo = yolo or session.state.approval.yolo
                   ↑                ↑
                   CLI 参数        Session 状态

  规则: CLI 参数 > Session 状态

  示例:
    # CLI 没有指定 --yolo
    kimi --continue
    → 使用 session.state.approval.yolo (上次的设置)

    # CLI 指定了 --yolo
    kimi --continue --yolo
    → 强制启用 yolo (覆盖 session 状态)

状态持久化:

  _on_approval_change() 回调函数:
    - 在 approval_state 变化时自动调用
    - 将新状态写回 session.state.approval
    - 调用 session.save_state() 持久化

  触发时机:
    - 用户在运行时切换 yolo 模式 (如通过 /yolo 命令)
    - 用户添加某个操作到白名单 (如 /approve-always read_file)

ApprovalState 结构:
  @dataclass
  class ApprovalState:
      yolo: bool                        # 是否自动批准所有操作
      auto_approve_actions: set[str]    # 自动批准的操作白名单
      on_change: Callable[[], None]     # 状态变化回调

用途:
  - 传递给 Approval 对象
  - 在执行工具调用时检查是否需要批准
  - 支持运行时动态修改
""")

# ============================================================
# 第6步: 构建内置参数
# ============================================================

print("\n" + "=" * 80)
print("第6步: 构建内置参数 (Builtin Args)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/soul/agent.py:153-165

核心逻辑:
  return Runtime(
      config=config,
      oauth=oauth,
      llm=llm,
      session=session,
      builtin_args=BuiltinSystemPromptArgs(
          KIMI_NOW=datetime.now().astimezone().isoformat(),
          KIMI_WORK_DIR=session.work_dir,
          KIMI_WORK_DIR_LS=ls_output,
          KIMI_AGENTS_MD=agents_md or "",
          KIMI_SKILLS=skills_formatted or "No skills found.",
          KIMI_ADDITIONAL_DIRS_INFO=additional_dirs_info,
      ),
      denwa_renji=DenwaRenji(),
      approval=Approval(state=approval_state),
      labor_market=LaborMarket(),
      environment=environment,
      skills=skills_by_name,
      additional_dirs=additional_dirs,
  )

BuiltinSystemPromptArgs 是什么?
  内置的系统提示参数,会被注入到 Agent 的系统提示中。

各个参数的含义:

  KIMI_NOW: str
    - 当前时间 (ISO 8601 格式)
    - 例如: "2025-05-14T10:30:45+08:00"
    - 用途: Agent 知道当前时间,可以处理时间相关任务

  KIMI_WORK_DIR: KaosPath
    - 工作目录的绝对路径
    - 例如: /Users/thosor/project
    - 用途: Agent 知道工作目录,所有相对路径基于此

  KIMI_WORK_DIR_LS: str
    - 工作目录的文件列表 (ls 输出)
    - 例如:
        src/
        tests/
        README.md
        pyproject.toml
    - 用途: Agent 了解项目结构

  KIMI_AGENTS_MD: str
    - AGENTS.md 文件的内容
    - 例如: "# Agent Guide\\n## Rules\\n..."
    - 用途: 项目特定的规则和指南

  KIMI_SKILLS: str
    - 可用技能的格式化列表
    - 例如:
        - gen-docs
          - Path: .agents/skills/gen-docs/SKILL.md
          - Description: Update documentation.
        - pull-request
          - Path: .agents/skills/pull-request/SKILL.md
          - Description: Create PR.
    - 用途: Agent 知道可以使用哪些技能

  KIMI_ADDITIONAL_DIRS_INFO: str
    - 额外目录的格式化信息
    - 例如:
        ### `/project/frontend`
        ```
        src/
        public/
        ```
    - 用途: Agent 了解额外目录的结构

这些参数如何使用?
  在加载 Agent 规范时,系统提示模板会使用这些参数:

  # system_prompt.jinja2
  You are an AI coding assistant.

  Current time: {{ KIMI_NOW }}
  Working directory: {{ KIMI_WORK_DIR }}

  ## Project Structure
  ```
  {{ KIMI_WORK_DIR_LS }}
  ```

  ## Available Skills
  {{ KIMI_SKILLS }}

  {% if KIMI_AGENTS_MD %}
  ## Project Guidelines
  {{ KIMI_AGENTS_MD }}
  {% endif %}

其他 Runtime 组件:

  denwa_renji: DenwaRenji()
    - "电话连接" (日语)
    - 用于 DMail (Direct Message) 功能
    - 支持 Agent 间通信

  approval: Approval(state=approval_state)
    - 批准机制
    - 控制工具调用的审批流程

  labor_market: LaborMarket()
    - "劳动力市场"
    - 管理子 Agent
    - 支持 Task 工具调用

  environment: Environment
    - 环境信息 (OS, Shell, Python 版本等)
    - 供工具函数使用

  skills: dict[str, Skill]
    - 技能索引
    - 按名称查找技能

  additional_dirs: list[KaosPath]
    - 额外目录列表
    - 供文件操作工具使用
""")

# ============================================================
# 完整流程总结
# ============================================================

print("\n" + "=" * 80)
print("完整流程总结")
print("=" * 80)

summary = """
Runtime.create() 执行流程:

📋 输入:
  - config: 用户配置
  - oauth: OAuth 管理器
  - llm: LLM 客户端
  - session: 会话对象
  - yolo: 自动批准模式
  - skills_dir: 技能目录 (可选)

🔧 执行步骤:

1. 📂 并发收集基础信息
   ├─ list_directory() → 工作目录文件列表
   ├─ load_agents_md() → AGENTS.md 内容
   └─ Environment.detect() → 环境信息
   └─ 并发执行,节省时间

2. 🎯 发现和格式化技能
   ├─ resolve_skills_roots() → 确定搜索路径
   ├─ discover_skills_from_roots() → 扫描 SKILL.md
   ├─ index_skills() → 建立索引 (dict)
   └─ 格式化为 Markdown

3. 📁 恢复和验证额外目录
   ├─ 从 session.state.additional_dirs 读取
   ├─ 逐个验证目录是否存在
   ├─ 移除失效的目录 (pruned)
   └─ 更新 session 状态

4. 📝 格式化额外目录信息
   ├─ 列出每个额外目录的内容
   ├─ 格式化为 Markdown
   └─ 错误处理 (不可读的目录)

5. ✅ 合并批准模式配置
   ├─ effective_yolo = CLI 参数 or Session 状态
   ├─ 读取 auto_approve_actions 白名单
   ├─ 创建 ApprovalState
   └─ 注册 on_change 回调 (持久化)

6. 🏗️  构建 Runtime 实例
   ├─ 组装 BuiltinSystemPromptArgs
   │   ├─ KIMI_NOW (当前时间)
   │   ├─ KIMI_WORK_DIR (工作目录)
   │   ├─ KIMI_WORK_DIR_LS (目录列表)
   │   ├─ KIMI_AGENTS_MD (项目指南)
   │   ├─ KIMI_SKILLS (技能列表)
   │   └─ KIMI_ADDITIONAL_DIRS_INFO (额外目录)
   ├─ 创建其他组件
   │   ├─ DenwaRenji (DMail 通信)
   │   ├─ Approval (批准机制)
   │   ├─ LaborMarket (子 Agent 管理)
   │   └─ Environment (环境信息)
   └─ 返回 Runtime 实例

📤 输出:
  Runtime 对象,包含:
    - config: 配置
    - oauth: OAuth 管理器
    - llm: LLM 客户端
    - session: 会话
    - builtin_args: 内置参数 (注入系统提示)
    - denwa_renji: DMail 通信
    - approval: 批准机制
    - labor_market: 子 Agent 管理
    - environment: 环境信息
    - skills: 技能索引
    - additional_dirs: 额外目录

🎯 Runtime 的作用:

Runtime 就像一个"背包",包含了 Agent 运行所需的所有工具和信息:

  ┌─────────────────────────────────────┐
  │          Runtime (背包)              │
  ├─────────────────────────────────────┤
  │ 🔧 config       - 用户配置          │
  │ 🔑 oauth        - 认证管理          │
  │ 🤖 llm          - LLM 客户端        │
  │ 📁 session      - 会话状态          │
  │ 📝 builtin_args - 内置参数          │
  │ 📞 denwa_renji  - DMail 通信        │
  │ ✅ approval     - 批准机制          │
  │ 👥 labor_market - 子 Agent 管理     │
  │ 🌍 environment  - 环境信息          │
  │ 🎯 skills       - 技能索引          │
  │ 📂 additional_dirs - 额外目录       │
  └─────────────────────────────────────┘

在后续流程中:
  - 加载 Agent 规范时使用 builtin_args
  - 执行工具调用时使用 approval
  - 调用子 Agent 时使用 labor_market
  - 执行 Shell 命令时使用 environment

🔄 在 KimiCLI.create() 中的位置:

  KimiCLI.create()
    ↓
    1. 加载配置
    2. 创建 OAuth 管理器
    3. 确定模型和提供商
    4. 处理环境变量
    5. 确定运行模式
    6. 创建 LLM 客户端
    7. ★ 创建 Runtime (Runtime.create)  ← 我们刚讲的
    8. 加载 Agent 规范
    9. 恢复 Context 并创建 Soul
    10. 返回 KimiCLI 实例

🎨 设计思想:

1. 并发优化:
   使用 asyncio.gather() 并发收集信息,提高效率。

2. 状态持久化:
   - 额外目录保存到 session
   - 批准模式保存到 session
   - 支持会话继续 (--continue)

3. 容错处理:
   - 验证额外目录是否存在
   - 处理不可读的目录
   - 优雅降级 (失败时使用默认值)

4. 可扩展性:
   - 技能系统支持用户自定义
   - 额外目录支持多项目协作
   - 批准机制支持白名单

5. 上下文丰富:
   - 注入当前时间
   - 注入项目结构
   - 注入项目指南
   - 注入可用技能
"""

print(summary)

print("\n" + "=" * 80)
print("演示结束 - 希望你现在理解了 Runtime.create() 的创建过程!")
print("=" * 80)

print("""
💡 核心要点:

1. Runtime 是 Agent 的"运行时环境"
2. 它包含了 Agent 执行所需的所有上下文信息
3. 创建过程分为 6 个步骤,逐步组装各个组件
4. builtin_args 会被注入到系统提示,让 Agent 了解环境
5. 支持技能、额外目录、批准机制等高级功能

🎯 下一步:
  如果你想深入了解某个组件,可以查看:
  - Skill 系统 (discover_skills_from_roots)
  - Approval 机制 (ApprovalState)
  - LaborMarket (子 Agent 管理)
  - DenwaRenji (DMail 通信)
""")

