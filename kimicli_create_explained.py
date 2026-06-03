#!/usr/bin/env python3
"""
详细讲解 KimiCLI.create() 的创建过程
展示整个 Agent 系统的初始化流程和各个组件的组装
"""

print("=" * 80)
print("KimiCLI.create() 详解")
print("=" * 80)

print("""
前情提要:
在 _run 函数中,Session 创建完成后,接下来的关键步骤就是:
  instance = await KimiCLI.create(session, ...)

这是整个 Agent 系统的核心初始化方法,负责组装所有组件。

整体流程 (9个步骤):
  1. 加载和合并配置
  2. 创建 OAuth 管理器
  3. 确定 LLM 模型和提供商
  4. 处理环境变量覆盖
  5. 确定运行模式 (thinking/yolo)
  6. 创建 LLM 客户端
  7. 创建 Runtime 环境
  8. 加载 Agent 规范
  9. 恢复 Context 并创建 Soul
  10. 返回 KimiCLI 实例
""")

# ============================================================
# 第1步: 加载和合并配置
# ============================================================

print("\n" + "=" * 80)
print("第1步: 加载和合并配置")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:107-114

核心逻辑:
  config = config if isinstance(config, Config) else load_config(config)

  # 允许命令行参数覆盖配置文件
  if max_steps_per_turn is not None:
      config.loop_control.max_steps_per_turn = max_steps_per_turn
  if max_retries_per_step is not None:
      config.loop_control.max_retries_per_step = max_retries_per_step
  if max_ralph_iterations is not None:
      config.loop_control.max_ralph_iterations = max_ralph_iterations

  logger.info("Loaded config: {config}", config=config)

作用:
  加载用户配置,并允许命令行参数覆盖配置文件中的设置。

配置来源优先级:
  命令行参数 > 配置文件 > 默认值

配置文件位置:
  ~/.kimi/config.toml

配置内容示例:
  [loop_control]
  max_steps_per_turn = 100        # 每轮最多执行 100 步
  max_retries_per_step = 3        # 每步最多重试 3 次
  max_ralph_iterations = 5        # Ralph 模式最多 5 轮

  [models.gpt-4]
  provider = "openai"
  model = "gpt-4"
  max_context_size = 128000

  [providers.openai]
  type = "openai"
  base_url = "https://api.openai.com/v1"
  api_key = "sk-..."

为什么支持命令行覆盖?
  方便临时调整参数,不需要修改配置文件:
    kimi --max-steps 200 "复杂任务"

  这会临时将 max_steps_per_turn 设置为 200,但不修改 config.toml
""")

# 示例演示
print("\n【示例演示】")
print("-" * 80)

class MockConfig:
    """模拟 Config 对象"""
    class LoopControl:
        def __init__(self):
            self.max_steps_per_turn = 100
            self.max_retries_per_step = 3
            self.max_ralph_iterations = 5

    def __init__(self):
        self.loop_control = self.LoopControl()

    def __repr__(self):
        return (f"Config(max_steps={self.loop_control.max_steps_per_turn}, "
                f"max_retries={self.loop_control.max_retries_per_step})")

def simulate_config_merge(config, max_steps_per_turn=None, max_retries_per_step=None):
    """模拟配置合并逻辑"""
    print(f"配置文件: {config}")

    if max_steps_per_turn is not None:
        print(f"命令行覆盖: max_steps_per_turn = {max_steps_per_turn}")
        config.loop_control.max_steps_per_turn = max_steps_per_turn

    if max_retries_per_step is not None:
        print(f"命令行覆盖: max_retries_per_step = {max_retries_per_step}")
        config.loop_control.max_retries_per_step = max_retries_per_step

    print(f"最终配置: {config}")

# 场景1: 使用配置文件默认值
print("\n场景1: 使用配置文件默认值")
config1 = MockConfig()
simulate_config_merge(config1)

# 场景2: 命令行覆盖部分参数
print("\n场景2: 命令行覆盖部分参数")
config2 = MockConfig()
simulate_config_merge(config2, max_steps_per_turn=200)

# ============================================================
# 第2步: 创建 OAuth 管理器
# ============================================================

print("\n" + "=" * 80)
print("第2步: 创建 OAuth 管理器")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:116

核心逻辑:
  oauth = OAuthManager(config)

作用:
  管理 OAuth 认证流程,用于访问需要授权的 LLM 提供商。

支持的场景:
  - Kimi Cloud (美团内部)
  - 其他需要 OAuth 的提供商

OAuthManager 的职责:
  1. 存储和管理访问令牌 (access token)
  2. 处理令牌刷新 (token refresh)
  3. 处理授权流程 (authorization flow)
  4. 在请求时自动注入认证信息

为什么需要 OAuth?
  某些 LLM 提供商 (如 Kimi Cloud) 使用 OAuth 2.0 进行认证,
  而不是简单的 API Key。OAuth 管理器负责处理这些复杂的认证流程。

工作流程:
  1. 用户首次使用: oauth.login() → 打开浏览器授权
  2. 获取令牌: oauth.get_token() → 返回有效令牌
  3. 令牌过期: oauth.refresh_token() → 自动刷新
  4. LLM 调用: 自动在请求头中注入令牌
""")

# ============================================================
# 第3步: 确定 LLM 模型和提供商
# ============================================================

print("\n" + "=" * 80)
print("第3步: 确定 LLM 模型和提供商")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:118-133

核心逻辑:
  model: LLMModel | None = None
  provider: LLMProvider | None = None

  # 尝试从配置文件读取
  if not model_name and config.default_model:
      # 没有指定 --model 且配置文件有默认模型
      model = config.models[config.default_model]
      provider = config.providers[model.provider]

  if model_name and model_name in config.models:
      # 指定了 --model 且在配置文件中找到
      model = config.models[model_name]
      provider = config.providers[model.provider]

  # 如果仍然没有找到,使用默认值
  if not model:
      model = LLMModel(provider="", model="", max_context_size=100_000)
      provider = LLMProvider(type="kimi", base_url="", api_key=SecretStr(""))

作用:
  根据用户输入和配置文件,确定要使用的 LLM 模型和提供商。

决策流程:

  1. 用户指定了 --model 参数?
     ├─ 是: 在配置文件中查找该模型
     │   ├─ 找到: 使用该模型
     │   └─ 未找到: 继续到步骤3
     └─ 否: 继续到步骤2

  2. 配置文件有 default_model?
     ├─ 是: 使用默认模型
     └─ 否: 继续到步骤3

  3. 使用内置默认值 (Kimi)

配置示例:

  # ~/.kimi/config.toml
  default_model = "gpt-4"

  [models.gpt-4]
  provider = "openai"
  model = "gpt-4-turbo"
  max_context_size = 128000

  [models.kimi]
  provider = "kimi-cloud"
  model = "moonshot-v1"
  max_context_size = 200000

  [providers.openai]
  type = "openai"
  base_url = "https://api.openai.com/v1"
  api_key = "sk-..."

  [providers.kimi-cloud]
  type = "kimi"
  base_url = "https://kimi.moonshot.cn/v1"
  api_key = ""  # 使用 OAuth

使用场景:

  # 场景1: 使用默认模型
  kimi "帮我写代码"
  → 使用 config.default_model (gpt-4)

  # 场景2: 指定模型
  kimi --model kimi "帮我写代码"
  → 使用 models.kimi (moonshot-v1)

  # 场景3: 没有配置
  kimi "帮我写代码"
  → 使用内置默认值 (Kimi)

LLMModel 结构:
  - provider: 提供商名称 (如 "openai", "kimi-cloud")
  - model: 模型名称 (如 "gpt-4-turbo", "moonshot-v1")
  - max_context_size: 最大上下文长度 (tokens)

LLMProvider 结构:
  - type: 提供商类型 (如 "openai", "kimi", "anthropic")
  - base_url: API 基础 URL
  - api_key: API 密钥 (可能为空,使用 OAuth)
""")

# 示例演示
print("\n【示例演示】")
print("-" * 80)

class LLMModel:
    """模拟 LLMModel"""
    def __init__(self, provider, model, max_context_size):
        self.provider = provider
        self.model = model
        self.max_context_size = max_context_size

    def __repr__(self):
        return f"LLMModel(provider={self.provider}, model={self.model})"

class LLMProvider:
    """模拟 LLMProvider"""
    def __init__(self, type, base_url):
        self.type = type
        self.base_url = base_url

    def __repr__(self):
        return f"LLMProvider(type={self.type})"

class ConfigWithModels:
    """模拟带模型配置的 Config"""
    def __init__(self):
        self.default_model = "gpt-4"
        self.models = {
            "gpt-4": LLMModel("openai", "gpt-4-turbo", 128000),
            "kimi": LLMModel("kimi-cloud", "moonshot-v1", 200000),
        }
        self.providers = {
            "openai": LLMProvider("openai", "https://api.openai.com/v1"),
            "kimi-cloud": LLMProvider("kimi", "https://kimi.moonshot.cn/v1"),
        }

def determine_model(config, model_name=None):
    """模拟模型确定逻辑"""
    print(f"\n输入:")
    print(f"  model_name: {model_name or '(未指定)'}")
    print(f"  config.default_model: {config.default_model}")

    model = None
    provider = None

    # 尝试从配置文件读取
    if not model_name and config.default_model:
        print(f"\n使用默认模型: {config.default_model}")
        model = config.models[config.default_model]
        provider = config.providers[model.provider]

    if model_name and model_name in config.models:
        print(f"\n使用指定模型: {model_name}")
        model = config.models[model_name]
        provider = config.providers[model.provider]

    if not model:
        print(f"\n未找到模型,使用内置默认值")
        model = LLMModel("", "kimi-default", 100000)
        provider = LLMProvider("kimi", "")

    print(f"\n输出:")
    print(f"  model: {model}")
    print(f"  provider: {provider}")

config = ConfigWithModels()

# 场景1: 使用默认模型
print("\n场景1: 使用默认模型")
determine_model(config)

# 场景2: 指定模型
print("\n场景2: 指定模型")
determine_model(config, "kimi")

# 场景3: 指定的模型不存在
print("\n场景3: 指定的模型不存在")
config_no_default = ConfigWithModels()
config_no_default.default_model = None
determine_model(config_no_default, "claude")

# ============================================================
# 第4步: 处理环境变量覆盖
# ============================================================

print("\n" + "=" * 80)
print("第4步: 处理环境变量覆盖")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:135-138

核心逻辑:
  assert provider is not None
  assert model is not None
  env_overrides = augment_provider_with_env_vars(provider, model)

作用:
  允许通过环境变量覆盖配置文件中的 LLM 提供商设置。

支持的环境变量:
  - OPENAI_API_KEY: OpenAI API 密钥
  - OPENAI_BASE_URL: OpenAI API 基础 URL
  - ANTHROPIC_API_KEY: Anthropic API 密钥
  - KIMI_API_KEY: Kimi API 密钥
  - ... (其他提供商)

为什么需要环境变量覆盖?
  1. 安全性: 避免在配置文件中明文存储 API Key
  2. 灵活性: 不同环境使用不同的配置 (开发/测试/生产)
  3. CI/CD: 通过环境变量注入密钥

优先级:
  环境变量 > 配置文件 > 默认值

示例:
  # 配置文件中没有 API Key
  [providers.openai]
  type = "openai"
  base_url = "https://api.openai.com/v1"
  api_key = ""

  # 通过环境变量提供
  export OPENAI_API_KEY="sk-..."
  kimi "帮我写代码"

  → API Key 从环境变量 OPENAI_API_KEY 读取

返回值 env_overrides:
  记录哪些配置被环境变量覆盖了,用于后续显示给用户。

  例如: {"OPENAI_API_KEY": "sk-..."}
""")

# ============================================================
# 第5步: 确定运行模式
# ============================================================

print("\n" + "=" * 80)
print("第5步: 确定运行模式 (thinking/yolo)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:140-144

核心逻辑:
  # determine thinking mode
  thinking = config.default_thinking if thinking is None else thinking

  # determine yolo mode
  yolo = yolo if yolo else config.default_yolo

作用:
  确定两个关键的运行模式开关。

【thinking 模式】
  启用后,LLM 会先"思考"再回答 (类似 o1 模型的推理过程)。

  优点:
    - 提高复杂问题的回答质量
    - 展示推理过程,便于理解

  缺点:
    - 响应速度较慢
    - 消耗更多 tokens

  配置:
    - 配置文件: default_thinking = true
    - 命令行: --thinking / --no-thinking

【yolo 模式】
  YOLO = "You Only Live Once"
  启用后,自动批准所有工具调用,不需要用户确认。

  优点:
    - 全自动执行,无需人工干预
    - 适合脚本/CI/CD

  缺点:
    - 危险操作可能自动执行 (如删除文件)
    - 需要谨慎使用

  配置:
    - 配置文件: default_yolo = false
    - 命令行: --yolo
    - print 模式: 自动启用 (非交互式)

  安全提示:
    ⚠️ 谨慎使用 yolo 模式!
    ⚠️ 建议只在可信任的环境中启用!

决策逻辑:

  thinking:
    命令行参数 > 配置文件 > false (默认)

  yolo:
    print 模式: 强制 true (非交互式,必须自动批准)
    其他模式: 命令行参数 > 配置文件 > false (默认)
""")

# 示例演示
print("\n【示例演示】")
print("-" * 80)

class ModeConfig:
    """模拟模式配置"""
    def __init__(self):
        self.default_thinking = False
        self.default_yolo = False

def determine_modes(config, thinking=None, yolo=False, ui="shell"):
    """模拟模式确定逻辑"""
    print(f"\n输入:")
    print(f"  命令行 thinking: {thinking}")
    print(f"  命令行 yolo: {yolo}")
    print(f"  UI 模式: {ui}")
    print(f"  配置文件 default_thinking: {config.default_thinking}")
    print(f"  配置文件 default_yolo: {config.default_yolo}")

    # determine thinking
    final_thinking = config.default_thinking if thinking is None else thinking

    # determine yolo (print 模式强制启用)
    final_yolo = yolo if yolo else config.default_yolo
    if ui == "print":
        final_yolo = True

    print(f"\n输出:")
    print(f"  thinking: {final_thinking}")
    print(f"  yolo: {final_yolo}")

    if final_yolo:
        print("  ⚠️  YOLO 模式已启用,将自动批准所有操作!")

config = ModeConfig()

# 场景1: 使用默认配置
print("\n场景1: 使用默认配置")
determine_modes(config)

# 场景2: 命令行启用 thinking
print("\n场景2: 命令行启用 thinking")
determine_modes(config, thinking=True)

# 场景3: print 模式 (自动启用 yolo)
print("\n场景3: print 模式 (自动启用 yolo)")
determine_modes(config, ui="print")

# ============================================================
# 第6步: 创建 LLM 客户端
# ============================================================

print("\n" + "=" * 80)
print("第6步: 创建 LLM 客户端")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:146-156

核心逻辑:
  llm = create_llm(
      provider,
      model,
      thinking=thinking,
      session_id=session.id,
      oauth=oauth,
  )

  if llm is not None:
      logger.info("Using LLM provider: {provider}", provider=provider)
      logger.info("Using LLM model: {model}", model=model)
      logger.info("Thinking mode: {thinking}", thinking=thinking)

作用:
  创建 LLM 客户端,负责与大模型 API 通信。

create_llm() 的职责:
  1. 根据 provider.type 选择对应的客户端实现
     - openai → OpenAI 客户端
     - kimi → Kimi 客户端
     - anthropic → Anthropic 客户端
     - ...

  2. 初始化客户端配置
     - base_url: API 端点
     - api_key: 认证密钥
     - thinking: 是否启用思维链
     - session_id: 会话 ID (用于日志追踪)

  3. 注入 OAuth 认证 (如果需要)
     - oauth.get_token() → 获取访问令牌
     - 在请求头中自动注入认证信息

LLM 客户端的作用:
  - 发送聊天请求 (chat completion)
  - 处理流式响应 (streaming)
  - 处理工具调用 (function calling)
  - 处理错误和重试
  - 计算 token 使用量

底层框架:
  kimi-cli 使用 kosong 库作为 LLM 抽象层,统一不同提供商的 API。

  kosong 提供:
    - 统一的消息格式
    - 统一的工具调用接口
    - 统一的流式处理
    - 提供商适配器

为什么 llm 可能是 None?
  在某些测试场景或离线模式下,可能不需要真实的 LLM 客户端。
  但在正常使用时,llm 不应该是 None。
""")

# ============================================================
# 第7步: 创建 Runtime 环境
# ============================================================

print("\n" + "=" * 80)
print("第7步: 创建 Runtime 环境")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:158

核心逻辑:
  runtime = await Runtime.create(config, oauth, llm, session, yolo, skills_dir)

作用:
  创建 Runtime 环境,包含 Agent 运行所需的所有上下文信息。

Runtime 包含什么?

  1. 配置 (config)
     - loop_control: 循环控制参数
     - tool_configs: 工具配置
     - ... (其他配置)

  2. OAuth 管理器 (oauth)
     - 用于访问需要授权的服务

  3. LLM 客户端 (llm)
     - 用于调用大模型

  4. 会话 (session)
     - work_dir: 工作目录
     - context_file: 上下文文件
     - wire_file: Wire 消息文件
     - state: 会话状态

  5. 运行模式 (yolo)
     - 是否自动批准工具调用

  6. 技能目录 (skills_dir)
     - 额外的技能脚本路径

  7. 内置参数 (builtins)
     - KIMI_NOW: 当前时间
     - KIMI_WORK_DIR: 工作目录
     - KIMI_WORK_DIR_LS: 工作目录文件列表
     - KIMI_AGENTS_MD: Agent 文档
     - KIMI_SKILLS: 技能文档

Runtime.create() 的内部流程:

  1. 初始化 KAOS 环境
     - 设置工作目录访问权限
     - 处理 additional_dirs

  2. 发现和加载技能 (skills)
     - 扫描 skills_dir
     - 加载技能元数据
     - 注册技能命令

  3. 构建内置参数 (builtins)
     - 生成 KIMI_NOW (当前时间字符串)
     - 生成 KIMI_WORK_DIR (工作目录路径)
     - 生成 KIMI_WORK_DIR_LS (ls 输出)
     - 生成 KIMI_AGENTS_MD (AGENTS.md 内容)
     - 生成 KIMI_SKILLS (技能文档)

  4. 返回 Runtime 对象

为什么是异步方法 (await)?
  因为内部需要:
    - 读取文件 (I/O)
    - 扫描目录 (I/O)
    - 可能的网络请求

Runtime 的作用:
  Runtime 就像一个"背包",包含了 Agent 运行所需的所有工具和信息。
  在后续的工具调用、Prompt 生成等过程中,都会用到 Runtime 提供的上下文。
""")

# ============================================================
# 第8步: 加载 Agent 规范
# ============================================================

print("\n" + "=" * 80)
print("第8步: 加载 Agent 规范")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:160-162

核心逻辑:
  if agent_file is None:
      agent_file = DEFAULT_AGENT_FILE
  agent = await load_agent(agent_file, runtime, mcp_configs=mcp_configs or [])

作用:
  加载 Agent 的配置文件 (YAML),定义 Agent 的行为和能力。

Agent 文件路径:
  默认: src/kimi_cli/agents/default/agent.yaml
  可通过 --agent-file 参数指定自定义 Agent

Agent 规范包含什么?

  1. 基础信息
     - name: Agent 名称
     - version: 版本号
     - description: 描述

  2. 系统提示 (system_prompt)
     - 定义 Agent 的角色和能力
     - 引用 system_prompt.jinja2 模板

  3. 工具集 (tools)
     - 列出 Agent 可以使用的工具
     - 例如: kimi_cli.tools.shell, kimi_cli.tools.file, ...

  4. 固定子 Agent (fixed_subagents)
     - 可选的专门化子 Agent
     - 例如: general-agent, explorer-agent

  5. 扩展配置
     - extend: 继承其他 Agent 的配置
     - mcp_tools: MCP 工具配置

Agent YAML 示例:

  # src/kimi_cli/agents/default/agent.yaml
  name: kimi-default
  version: 1.0.0
  system_prompt: system_prompt.jinja2

  tools:
    - kimi_cli.tools.shell
    - kimi_cli.tools.file
    - kimi_cli.tools.web
    - kimi_cli.tools.multiagent

  fixed_subagents:
    general-agent:
      agent_file: agents/general/agent.yaml
      description: "General-purpose sub-agent"

load_agent() 的内部流程:

  1. 读取 YAML 文件
     - 解析 agent.yaml
     - 验证格式

  2. 处理继承 (extend)
     - 如果有 extend 字段,先加载父 Agent
     - 合并配置 (子覆盖父)

  3. 加载系统提示模板
     - 读取 system_prompt.jinja2
     - 注入内置参数 (builtins)
     - 渲染 Jinja2 模板

  4. 加载工具集
     - 根据 tools 列表动态导入工具模块
     - 注册工具函数
     - 注入依赖 (runtime, session, ...)

  5. 加载 MCP 工具
     - 连接 MCP 服务器
     - 获取工具列表
     - 注册 MCP 工具

  6. 构建子 Agent 市场 (LaborMarket)
     - 注册固定子 Agent
     - 准备动态子 Agent 的创建能力

  7. 返回 Agent 对象

Agent 对象包含:
  - system_prompt: 渲染后的系统提示
  - toolset: 工具集
  - labor_market: 子 Agent 市场

为什么是异步方法 (await)?
  因为内部需要:
    - 读取文件 (agent.yaml, system_prompt.jinja2)
    - 动态导入模块 (tools)
    - 连接 MCP 服务器 (网络请求)
""")

# ============================================================
# 第9步: 恢复 Context 并创建 Soul
# ============================================================

print("\n" + "=" * 80)
print("第9步: 恢复 Context 并创建 Soul")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:164-167

核心逻辑:
  context = Context(session.context_file)
  await context.restore()

  soul = KimiSoul(agent, context=context)

作用:
  恢复历史对话上下文,并创建 Agent 的"灵魂" (KimiSoul)。

【Context 上下文】

  Context 是什么?
    - 存储历史对话的消息列表
    - 持久化到 session.context_file (JSONL 文件)
    - 支持检查点 (checkpoint) 机制

  context.restore() 做什么?
    - 从 context.jsonl 读取历史消息
    - 反序列化为 Message 对象
    - 构建内存中的消息列表

  Context 文件示例:
    # context.jsonl (每行一个 JSON 对象)
    {"role": "user", "content": "帮我写一个排序函数"}
    {"role": "assistant", "content": "好的,我来帮你写..."}
    {"role": "tool_call", "name": "write_file", "args": {...}}
    {"role": "tool_result", "content": "文件已创建"}

  为什么需要恢复 Context?
    - 支持会话继续 (kimi --continue)
    - Agent 可以看到之前的对话历史
    - 保持上下文连贯性

【KimiSoul 灵魂】

  KimiSoul 是什么?
    - Agent 的核心执行引擎
    - 负责处理用户输入、调用 LLM、执行工具
    - 管理对话循环 (turn → step → tool → ...)

  KimiSoul 的职责:
    1. 接收用户输入
    2. 追加到 Context
    3. 调用 LLM (通过 agent)
    4. 解析 LLM 响应 (文本 / 工具调用)
    5. 执行工具调用 (通过 toolset)
    6. 处理工具结果
    7. 继续循环直到完成
    8. 发送 Wire 消息 (通知 UI)

  KimiSoul(agent, context) 构造:
    - agent: 提供系统提示、工具集、LLM 客户端
    - context: 提供历史对话

  KimiSoul 的核心方法:
    - run(): 主循环入口
    - _turn(): 处理一轮对话
    - _agent_loop(): Agent 循环 (多步)
    - _step(): 执行一步 (调用 LLM)
    - _execute_tool_calls(): 执行工具调用

为什么叫 "Soul"?
  "Soul" (灵魂) 象征 Agent 的核心逻辑和执行能力。
  它是 Agent 的"大脑",负责思考、决策和行动。
""")

# ============================================================
# 第10步: 返回 KimiCLI 实例
# ============================================================

print("\n" + "=" * 80)
print("第10步: 返回 KimiCLI 实例")
print("=" * 80)

print("""
代码位置: src/kimi_cli/app.py:168

核心逻辑:
  return KimiCLI(soul, runtime, env_overrides)

作用:
  将所有组件组装成最终的 KimiCLI 实例。

KimiCLI 对象结构:

  class KimiCLI:
      _soul: KimiSoul           # Agent 核心引擎
      _runtime: Runtime         # 运行时环境
      _env_overrides: dict      # 环境变量覆盖记录

  KimiCLI 提供的方法:
    - run_shell(prompt): 启动交互式 Shell
    - run_print(format, prompt): 运行 Print 模式
    - run_acp(): 启动 ACP 服务器
    - run_wire_stdio(): 启动 Wire stdio 服务

  KimiCLI 的职责:
    - 封装 Soul 和 Runtime
    - 提供不同 UI 模式的入口
    - 管理 Agent 的生命周期

KimiCLI 实例的使用:

  # 在 _run 函数中
  instance = await KimiCLI.create(session, ...)

  # 根据 UI 模式运行
  match ui:
      case "shell":
          succeeded = await instance.run_shell(prompt)
      case "print":
          succeeded = await instance.run_print(...)
      case "acp":
          await instance.run_acp()
      case "wire":
          await instance.run_wire_stdio()

为什么要封装成 KimiCLI?
  - 职责分离: Soul 专注核心逻辑,KimiCLI 处理 UI 交互
  - 扩展性: 可以轻松添加新的 UI 模式
  - 一致性: 统一的接口,方便测试和维护
""")

# ============================================================
# 完整流程总结
# ============================================================

print("\n" + "=" * 80)
print("完整流程总结")
print("=" * 80)

summary = """
KimiCLI.create() 执行流程:

📋 输入:
  - session: 会话对象 (包含工作目录、上下文文件等)
  - config: 配置文件路径或对象
  - model_name: 模型名称
  - thinking: 是否启用思维链
  - yolo: 是否自动批准
  - agent_file: Agent 配置文件
  - mcp_configs: MCP 工具配置
  - skills_dir: 技能目录
  - max_steps_per_turn, max_retries_per_step, max_ralph_iterations: 循环控制

🔧 执行步骤:

1. ⚙️  加载和合并配置
   ├─ 读取配置文件 (~/.kimi/config.toml)
   ├─ 允许命令行参数覆盖
   └─ 记录日志

2. 🔐 创建 OAuth 管理器
   └─ 管理 OAuth 认证流程 (Kimi Cloud 等)

3. 🤖 确定 LLM 模型和提供商
   ├─ 优先级: 命令行 > 配置文件 > 默认值
   ├─ 查找 model 和 provider 配置
   └─ 兜底: 使用内置默认值

4. 🌍 处理环境变量覆盖
   ├─ 从环境变量读取 API Key (OPENAI_API_KEY 等)
   ├─ 覆盖配置文件中的值
   └─ 记录覆盖信息

5. 🎛️  确定运行模式
   ├─ thinking: 是否启用思维链
   └─ yolo: 是否自动批准 (print 模式强制启用)

6. 🔌 创建 LLM 客户端
   ├─ 根据 provider.type 选择客户端 (OpenAI/Kimi/Anthropic/...)
   ├─ 初始化连接参数
   └─ 注入 OAuth 认证

7. 🏗️  创建 Runtime 环境
   ├─ 初始化 KAOS 环境 (文件系统访问)
   ├─ 发现和加载技能 (skills)
   ├─ 构建内置参数 (KIMI_NOW, KIMI_WORK_DIR, ...)
   └─ 返回 Runtime 对象

8. 📜 加载 Agent 规范
   ├─ 读取 agent.yaml
   ├─ 处理继承 (extend)
   ├─ 加载系统提示模板 (system_prompt.jinja2)
   ├─ 加载工具集 (动态导入)
   ├─ 连接 MCP 服务器 (加载 MCP 工具)
   ├─ 构建子 Agent 市场 (LaborMarket)
   └─ 返回 Agent 对象

9. 🧠 恢复 Context 并创建 Soul
   ├─ 从 context.jsonl 恢复历史对话
   ├─ 创建 KimiSoul (Agent 核心引擎)
   └─ 注入 agent 和 context

10. ✅ 返回 KimiCLI 实例
    └─ 封装 soul, runtime, env_overrides

📤 输出:
  KimiCLI 实例,包含:
    - _soul: KimiSoul (Agent 核心引擎)
    - _runtime: Runtime (运行时环境)
    - _env_overrides: dict (环境变量覆盖记录)

🎯 关键组件关系:

  KimiCLI
    ├─ KimiSoul (核心引擎)
    │   ├─ Agent (系统提示 + 工具集 + LLM)
    │   │   ├─ system_prompt (渲染后的提示)
    │   │   ├─ toolset (工具集合)
    │   │   │   ├─ shell 工具
    │   │   │   ├─ file 工具
    │   │   │   ├─ web 工具
    │   │   │   ├─ multiagent 工具
    │   │   │   └─ MCP 工具
    │   │   └─ labor_market (子 Agent 市场)
    │   └─ Context (历史对话)
    │       └─ messages (消息列表)
    └─ Runtime (运行时环境)
        ├─ config (配置)
        ├─ oauth (OAuth 管理器)
        ├─ llm (LLM 客户端)
        ├─ session (会话)
        ├─ yolo (自动批准模式)
        ├─ skills_dir (技能目录)
        └─ builtins (内置参数)

🔄 后续流程:

  KimiCLI.create()
    ↓
  instance = KimiCLI(...)
    ↓
  match ui:
      case "shell": instance.run_shell(prompt)
      case "print": instance.run_print(...)
      case "acp": instance.run_acp()
      case "wire": instance.run_wire_stdio()
    ↓
  run_soul(instance._soul, ...)
    ↓
  soul.run(prompt)
    ↓
  _turn() → _agent_loop() → _step() → kosong.step() → LLM API
    ↓
  执行工具调用 → 获取结果 → 继续循环
    ↓
  返回成功/失败状态

🎨 设计思想:

1. 组件化架构:
   每个组件职责单一,松耦合,易于测试和扩展。

2. 配置优先级:
   命令行参数 > 环境变量 > 配置文件 > 默认值
   提供最大的灵活性。

3. 异步贯穿:
   所有 I/O 操作 (文件读取、网络请求) 都是异步的,
   保证不阻塞事件循环。

4. 依赖注入:
   通过 Runtime 统一管理依赖,方便测试和替换。

5. 可扩展性:
   - 支持自定义 Agent (agent_file)
   - 支持 MCP 工具扩展 (mcp_configs)
   - 支持自定义技能 (skills_dir)
   - 支持多种 UI 模式
"""

print(summary)

print("\n" + "=" * 80)
print("演示结束 - 希望你现在理解了 KimiCLI.create() 的创建过程!")
print("=" * 80)

print("""
💡 关键要点:

1. KimiCLI.create() 是整个 Agent 系统的"组装车间"
2. 它协调了配置、LLM、工具、上下文等所有组件
3. 最终产出一个完整可用的 KimiCLI 实例
4. 这个实例可以运行在不同的 UI 模式下 (shell/print/acp/wire)

🎯 下一步:
  如果你想深入了解某个组件,可以查看:
  - Runtime.create() - 运行时环境创建
  - load_agent() - Agent 规范加载
  - Context.restore() - 上下文恢复
  - KimiSoul.run() - Agent 核心循环
""")

