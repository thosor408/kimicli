#!/usr/bin/env python3
"""
详细讲解 create_llm() 函数
展示如何根据不同的 LLM 提供商类型创建对应的客户端
"""

print("=" * 80)
print("create_llm() 函数详解")
print("=" * 80)

print("""
前情提要:
在 KimiCLI.create() 的第6步,需要创建 LLM 客户端:
  llm = create_llm(provider, model, thinking=thinking, session_id=session.id, oauth=oauth)

create_llm() 是一个工厂函数,根据 provider.type 创建对应的客户端。

函数签名:
  def create_llm(
      provider: LLMProvider,        # 提供商配置
      model: LLMModel,               # 模型配置
      *,
      thinking: bool | None = None,  # 是否启用思维链
      session_id: str | None = None, # 会话ID (用于日志追踪)
      oauth: OAuthManager | None = None,  # OAuth 管理器
  ) -> LLM | None:

整体流程:
  1. 验证配置完整性
  2. 解析 API Key (支持 OAuth)
  3. 根据 provider.type 创建对应的 chat_provider
  4. 推导模型能力 (capabilities)
  5. 应用 thinking 模式
  6. 返回 LLM 对象
""")

# ============================================================
# 第1步: 验证配置完整性
# ============================================================

print("\n" + "=" * 80)
print("第1步: 验证配置完整性")
print("=" * 80)

print("""
代码位置: src/kimi_cli/llm.py:116-119

核心逻辑:
  if provider.type not in {"_echo", "_scripted_echo"} and (
      not provider.base_url or not model.model
  ):
      return None

作用:
  检查必需的配置项是否存在,如果缺少则返回 None。

验证内容:
  - provider.base_url: API 端点 URL
  - model.model: 模型名称

为什么 _echo 和 _scripted_echo 例外?
  这两个是测试用的 mock provider,不需要真实的 API 端点。

  - _echo: 简单回显输入,用于测试
  - _scripted_echo: 按脚本返回预设响应,用于自动化测试

返回 None 的场景:
  - 配置文件不完整
  - 环境变量未设置
  - 用户没有配置任何 LLM 提供商

示例:
  # 配置不完整
  provider = LLMProvider(type="openai", base_url="", api_key="")
  model = LLMModel(model="", ...)

  llm = create_llm(provider, model)
  # → 返回 None (base_url 和 model 都是空的)
""")

# 示例演示
print("\n【示例演示】")
print("-" * 80)

class MockProvider:
    """模拟 LLMProvider"""
    def __init__(self, type, base_url):
        self.type = type
        self.base_url = base_url

class MockModel:
    """模拟 LLMModel"""
    def __init__(self, model):
        self.model = model

def validate_config(provider, model):
    """模拟配置验证逻辑"""
    print(f"\n输入:")
    print(f"  provider.type: {provider.type}")
    print(f"  provider.base_url: {provider.base_url or '(空)'}")
    print(f"  model.model: {model.model or '(空)'}")

    if provider.type not in {"_echo", "_scripted_echo"} and (
        not provider.base_url or not model.model
    ):
        print(f"\n❌ 配置不完整,返回 None")
        return None
    else:
        print(f"\n✅ 配置有效,继续创建 LLM 客户端")
        return "LLM客户端"

# 场景1: 正常配置
print("\n场景1: 正常配置")
validate_config(
    MockProvider("openai", "https://api.openai.com/v1"),
    MockModel("gpt-4")
)

# 场景2: 缺少 base_url
print("\n场景2: 缺少 base_url")
validate_config(
    MockProvider("openai", ""),
    MockModel("gpt-4")
)

# 场景3: 测试 provider (例外)
print("\n场景3: 测试 provider (_echo)")
validate_config(
    MockProvider("_echo", ""),
    MockModel("")
)

# ============================================================
# 第2步: 解析 API Key
# ============================================================

print("\n" + "=" * 80)
print("第2步: 解析 API Key (支持 OAuth)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/llm.py:121-125

核心逻辑:
  resolved_api_key = (
      oauth.resolve_api_key(provider.api_key, provider.oauth)
      if oauth and provider.oauth
      else provider.api_key.get_secret_value()
  )

作用:
  解析 API Key,支持两种方式:
    1. 直接使用配置文件中的 API Key
    2. 通过 OAuth 获取访问令牌

决策逻辑:

  if oauth and provider.oauth:
      # 使用 OAuth 认证
      resolved_api_key = oauth.resolve_api_key(provider.api_key, provider.oauth)
  else:
      # 使用静态 API Key
      resolved_api_key = provider.api_key.get_secret_value()

OAuth 场景:
  某些提供商 (如 Kimi Cloud) 使用 OAuth 2.0 认证,需要:
    1. 用户登录授权
    2. 获取访问令牌 (access token)
    3. 令牌可能会过期,需要刷新

  oauth.resolve_api_key() 负责:
    - 检查令牌是否有效
    - 如果过期则自动刷新
    - 返回有效的访问令牌

静态 API Key 场景:
  大多数提供商 (如 OpenAI, Anthropic) 使用静态 API Key:
    - 从配置文件读取: provider.api_key
    - 从环境变量读取: OPENAI_API_KEY
    - 调用 get_secret_value() 获取明文

为什么用 SecretStr?
  provider.api_key 是 pydantic 的 SecretStr 类型,用于:
    - 避免日志中打印明文密钥
    - 避免意外泄露敏感信息

  必须调用 .get_secret_value() 才能获取明文。

示例:
  # 静态 API Key
  provider.api_key = SecretStr("sk-...")
  resolved_api_key = provider.api_key.get_secret_value()
  # → "sk-..."

  # OAuth
  provider.oauth = {"client_id": "...", "client_secret": "..."}
  resolved_api_key = oauth.resolve_api_key(provider.api_key, provider.oauth)
  # → "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9..." (JWT token)
""")

# ============================================================
# 第3步: 根据 provider.type 创建 chat_provider
# ============================================================

print("\n" + "=" * 80)
print("第3步: 根据 provider.type 创建 chat_provider")
print("=" * 80)

print("""
代码位置: src/kimi_cli/llm.py:127-220

这是函数的核心部分,使用 match-case (Python 3.10+) 根据不同的提供商类型
创建对应的 ChatProvider 实例。

支持的提供商类型 (ProviderType):

  1. kimi                 - Kimi (Moonshot) 提供商
  2. openai_legacy        - OpenAI 传统 API
  3. openai_responses     - OpenAI Responses API
  4. anthropic            - Anthropic (Claude)
  5. google_genai/gemini  - Google Gemini
  6. vertexai             - Google Vertex AI
  7. _echo                - 测试用回显 (Echo)
  8. _scripted_echo       - 测试用脚本回显
  9. _chaos               - 测试用混沌工程 (注入错误)

底层框架: kosong
  kimi-cli 使用 kosong 作为 LLM 抽象层,统一不同提供商的 API。

  kosong 提供:
    - 统一的消息格式
    - 统一的工具调用接口
    - 统一的流式处理
    - 提供商适配器

让我们逐个讲解每种提供商...
""")

# ============================================================
# 3.1: Kimi 提供商
# ============================================================

print("\n" + "-" * 80)
print("3.1: Kimi 提供商")
print("-" * 80)

print("""
代码位置: src/kimi_cli/llm.py:127-147

核心逻辑:
  case "kimi":
      from kosong.chat_provider.kimi import Kimi

      chat_provider = Kimi(
          model=model.model,
          base_url=provider.base_url,
          api_key=resolved_api_key,
          default_headers=_kimi_default_headers(provider, oauth),
      )

      # 可选的生成参数 (从环境变量读取)
      gen_kwargs: Kimi.GenerationKwargs = {}
      if session_id:
          gen_kwargs["prompt_cache_key"] = session_id
      if temperature := os.getenv("KIMI_MODEL_TEMPERATURE"):
          gen_kwargs["temperature"] = float(temperature)
      if top_p := os.getenv("KIMI_MODEL_TOP_P"):
          gen_kwargs["top_p"] = float(top_p)
      if max_tokens := os.getenv("KIMI_MODEL_MAX_TOKENS"):
          gen_kwargs["max_tokens"] = int(max_tokens)

      if gen_kwargs:
          chat_provider = chat_provider.with_generation_kwargs(**gen_kwargs)

特点:
  1. 支持 prompt_cache_key (使用 session_id)
     - 相同 session 的请求可以复用缓存
     - 减少响应延迟,节省成本

  2. 支持环境变量配置生成参数
     - KIMI_MODEL_TEMPERATURE: 温度 (0-2,控制随机性)
     - KIMI_MODEL_TOP_P: Top-p 采样 (0-1,控制多样性)
     - KIMI_MODEL_MAX_TOKENS: 最大生成 token 数

  3. 支持自定义 HTTP 头
     - User-Agent: 标识客户端
     - X-Kimi-Session-ID: 会话追踪
     - Authorization: OAuth 令牌

default_headers 示例:
  {
      "User-Agent": "kimi-cli/0.68.0",
      "X-Kimi-Session-ID": "session_abc123",
      "Authorization": "Bearer eyJhbGciOiJSUzI1NiI...",
  }

with_generation_kwargs() 的作用:
  返回一个新的 ChatProvider,在每次请求时自动附加这些参数。

  例如:
    chat_provider = chat_provider.with_generation_kwargs(
        temperature=0.7,
        top_p=0.9,
        max_tokens=2000,
    )

  后续所有请求都会使用这些参数 (除非显式覆盖)。
""")

# ============================================================
# 3.2: OpenAI 提供商
# ============================================================

print("\n" + "-" * 80)
print("3.2: OpenAI 提供商")
print("-" * 80)

print("""
代码位置: src/kimi_cli/llm.py:148-163

支持两种 OpenAI 变体:

【openai_legacy】
  case "openai_legacy":
      from kosong.contrib.chat_provider.openai_legacy import OpenAILegacy

      chat_provider = OpenAILegacy(
          model=model.model,
          base_url=provider.base_url,
          api_key=resolved_api_key,
      )

  用途:
    - 兼容旧版 OpenAI API
    - 支持 Azure OpenAI
    - 支持 OpenAI 兼容的第三方服务

【openai_responses】
  case "openai_responses":
      from kosong.contrib.chat_provider.openai_responses import OpenAIResponses

      chat_provider = OpenAIResponses(
          model=model.model,
          base_url=provider.base_url,
          api_key=resolved_api_key,
      )

  用途:
    - 支持 OpenAI 新的 Responses API
    - 可能有更好的性能或功能

配置示例:
  # ~/.kimi/config.toml
  [providers.openai]
  type = "openai_legacy"
  base_url = "https://api.openai.com/v1"
  api_key = "sk-..."

  [models.gpt-4]
  provider = "openai"
  model = "gpt-4-turbo"
  max_context_size = 128000

环境变量:
  export OPENAI_API_KEY="sk-..."
  export OPENAI_BASE_URL="https://api.openai.com/v1"
""")

# ============================================================
# 3.3: Anthropic 提供商
# ============================================================

print("\n" + "-" * 80)
print("3.3: Anthropic 提供商 (Claude)")
print("-" * 80)

print("""
代码位置: src/kimi_cli/llm.py:164-173

核心逻辑:
  case "anthropic":
      from kosong.contrib.chat_provider.anthropic import Anthropic

      chat_provider = Anthropic(
          model=model.model,
          base_url=provider.base_url,
          api_key=resolved_api_key,
          default_max_tokens=50000,              # 默认最大 token 数
          metadata={"user_id": session_id} if session_id else None,
      )

特点:
  1. default_max_tokens=50000
     - Claude 要求必须指定 max_tokens
     - 设置为 50000 (Claude 3 的最大输出长度)

  2. metadata={"user_id": session_id}
     - Anthropic API 支持 metadata 字段
     - 用于追踪和分析用户行为
     - 可以在 Anthropic 控制台看到请求来源

配置示例:
  # ~/.kimi/config.toml
  [providers.anthropic]
  type = "anthropic"
  base_url = "https://api.anthropic.com"
  api_key = "sk-ant-..."

  [models.claude-3]
  provider = "anthropic"
  model = "claude-3-5-sonnet-20241022"
  max_context_size = 200000

环境变量:
  export ANTHROPIC_API_KEY="sk-ant-..."
""")

# ============================================================
# 3.4: Google 提供商
# ============================================================

print("\n" + "-" * 80)
print("3.4: Google 提供商 (Gemini/Vertex AI)")
print("-" * 80)

print("""
代码位置: src/kimi_cli/llm.py:174-191

支持两种 Google AI 变体:

【google_genai / gemini】
  case "google_genai" | "gemini":
      from kosong.contrib.chat_provider.google_genai import GoogleGenAI

      chat_provider = GoogleGenAI(
          model=model.model,
          base_url=provider.base_url,
          api_key=resolved_api_key,
      )

  用途:
    - Google AI Studio / Generative AI API
    - 直接使用 API Key 认证
    - 适合个人开发者

【vertexai】
  case "vertexai":
      from kosong.contrib.chat_provider.google_genai import GoogleGenAI

      os.environ.update(provider.env or {})  # 注入环境变量
      chat_provider = GoogleGenAI(
          model=model.model,
          base_url=provider.base_url,
          api_key=resolved_api_key,
          vertexai=True,                     # 启用 Vertex AI 模式
      )

  用途:
    - Google Cloud Vertex AI
    - 使用服务账号认证 (GOOGLE_APPLICATION_CREDENTIALS)
    - 适合企业部署

区别:
  - google_genai: API Key 认证,简单直接
  - vertexai: 服务账号认证,更安全,需要配置 GCP 项目

配置示例:
  # Gemini (API Key)
  [providers.gemini]
  type = "gemini"
  base_url = "https://generativelanguage.googleapis.com"
  api_key = "AIza..."

  # Vertex AI (服务账号)
  [providers.vertexai]
  type = "vertexai"
  base_url = "https://us-central1-aiplatform.googleapis.com"
  api_key = ""
  env = { GOOGLE_APPLICATION_CREDENTIALS = "/path/to/service-account.json" }

环境变量:
  # Gemini
  export GOOGLE_API_KEY="AIza..."

  # Vertex AI
  export GOOGLE_APPLICATION_CREDENTIALS="/path/to/service-account.json"
""")

# ============================================================
# 3.5: 测试提供商
# ============================================================

print("\n" + "-" * 80)
print("3.5: 测试提供商 (_echo / _scripted_echo / _chaos)")
print("-" * 80)

print("""
这些是专门用于测试的 mock provider,不会真正调用 LLM API。

【_echo】简单回显
  case "_echo":
      from kosong.chat_provider.echo import EchoChatProvider

      chat_provider = EchoChatProvider()

  行为:
    - 直接回显用户输入
    - 不执行任何工具调用
    - 用于测试基本流程

【_scripted_echo】脚本回显
  case "_scripted_echo":
      from kosong.chat_provider.echo import ScriptedEchoChatProvider

      if provider.env:
          os.environ.update(provider.env)
      scripts = _load_scripted_echo_scripts()
      trace = os.getenv("KIMI_SCRIPTED_ECHO_TRACE", "").lower() in {"1", "true"}
      chat_provider = ScriptedEchoChatProvider(scripts, trace=trace)

  行为:
    - 按预设脚本返回响应
    - 支持模拟工具调用
    - 用于自动化测试

  脚本文件格式:
    # scripts.json
    [
      "First response",
      "Second response with <tool_call>...</tool_call>",
      "Third response"
    ]

    # 或 scripts.txt (用 \\n---\\n 分隔)
    First response
    ---
    Second response
    ---
    Third response

  环境变量:
    export KIMI_SCRIPTED_ECHO_SCRIPTS="/path/to/scripts.json"
    export KIMI_SCRIPTED_ECHO_TRACE="true"  # 打印调试信息

【_chaos】混沌工程
  case "_chaos":
      from kosong.chat_provider.chaos import ChaosChatProvider, ChaosConfig
      from kosong.chat_provider.kimi import Kimi

      chat_provider = ChaosChatProvider(
          provider=Kimi(...),                  # 包装真实的 provider
          chaos_config=ChaosConfig(
              error_probability=0.8,           # 80% 概率注入错误
              error_types=[429, 500, 503],     # 错误类型
          ),
      )

  行为:
    - 包装真实的 provider
    - 随机注入错误 (HTTP 429/500/503)
    - 用于测试错误处理和重试逻辑

  用途:
    - 测试系统的鲁棒性
    - 验证重试机制
    - 验证错误处理

配置示例:
  # 测试模式
  [providers.test]
  type = "_echo"

  # 脚本模式
  [providers.test_scripted]
  type = "_scripted_echo"
  env = { KIMI_SCRIPTED_ECHO_SCRIPTS = "tests/scripts.json" }

  # 混沌模式
  [providers.test_chaos]
  type = "_chaos"
  base_url = "https://api.kimi.moonshot.cn/v1"
  api_key = "..."
""")

# ============================================================
# 第4步: 推导模型能力
# ============================================================

print("\n" + "=" * 80)
print("第4步: 推导模型能力 (capabilities)")
print("=" * 80)

print("""
代码位置: src/kimi_cli/llm.py:222

核心逻辑:
  capabilities = derive_model_capabilities(model)

作用:
  根据模型名称和配置,推导模型支持的能力。

支持的能力 (ModelCapability):

  1. image_in         - 支持图片输入
  2. video_in         - 支持视频输入
  3. thinking         - 支持思维链模式 (可开关)
  4. always_thinking  - 强制思维链模式 (不可关闭)

derive_model_capabilities() 的逻辑:

  def derive_model_capabilities(model: LLMModel) -> set[ModelCapability]:
      capabilities = set(model.capabilities or ())

      # 模型名称包含 "thinking" 或 "reason" → always_thinking
      if "thinking" in model.model.lower() or "reason" in model.model.lower():
          capabilities.update(("thinking", "always_thinking"))

      # Kimi 编码模型 → 支持多种能力
      elif model.model in {"kimi-for-coding", "kimi-code"}:
          capabilities.update(("thinking", "image_in", "video_in"))

      return capabilities

示例:

  # o1 模型 (always_thinking)
  model.model = "o1-preview"
  capabilities = derive_model_capabilities(model)
  # → {"thinking", "always_thinking"}

  # Claude 3.5 Sonnet (reasoning)
  model.model = "claude-3-5-sonnet-reasoning-20250514"
  capabilities = derive_model_capabilities(model)
  # → {"thinking", "always_thinking"}

  # Kimi 编码模型
  model.model = "kimi-for-coding"
  capabilities = derive_model_capabilities(model)
  # → {"thinking", "image_in", "video_in"}

  # 普通模型
  model.model = "gpt-4-turbo"
  model.capabilities = ["image_in"]
  capabilities = derive_model_capabilities(model)
  # → {"image_in"}

为什么需要 capabilities?
  - Agent 可以根据能力决定是否发送图片/视频
  - UI 可以根据能力显示不同的提示
  - 系统可以自动启用/禁用 thinking 模式
""")

# ============================================================
# 第5步: 应用 thinking 模式
# ============================================================

print("\n" + "=" * 80)
print("第5步: 应用 thinking 模式")
print("=" * 80)

print("""
代码位置: src/kimi_cli/llm.py:224-229

核心逻辑:
  # Apply thinking if specified or if model always requires thinking
  if "always_thinking" in capabilities or (thinking is True and "thinking" in capabilities):
      chat_provider = chat_provider.with_thinking("high")
  elif thinking is False:
      chat_provider = chat_provider.with_thinking("off")
  # If thinking is None and model doesn't always think, leave as-is (default behavior)

作用:
  根据用户配置和模型能力,决定是否启用 thinking 模式。

决策表:

  ┌────────────────┬──────────┬──────────┬─────────────────┐
  │ model          │ thinking │ 能力     │ 结果            │
  ├────────────────┼──────────┼──────────┼─────────────────┤
  │ o1-preview     │ (任意)   │ always   │ with_thinking("high") │
  │ claude-reason  │ (任意)   │ always   │ with_thinking("high") │
  │ kimi-code      │ True     │ thinking │ with_thinking("high") │
  │ kimi-code      │ False    │ thinking │ with_thinking("off")  │
  │ kimi-code      │ None     │ thinking │ (保持默认)      │
  │ gpt-4-turbo    │ True     │ (无)     │ (保持默认)      │
  │ gpt-4-turbo    │ False    │ (无)     │ with_thinking("off")  │
  │ gpt-4-turbo    │ None     │ (无)     │ (保持默认)      │
  └────────────────┴──────────┴──────────┴─────────────────┘

逻辑说明:

  1. 模型强制 thinking (always_thinking):
     → 无论用户设置如何,都启用 thinking
     → 例如: o1-preview, claude-reasoning

  2. 用户显式启用 thinking=True 且模型支持:
     → 启用 thinking
     → 例如: kimi-code with --thinking

  3. 用户显式禁用 thinking=False:
     → 禁用 thinking
     → 例如: kimi-code with --no-thinking

  4. 其他情况 (thinking=None):
     → 保持默认行为,不做修改

with_thinking() 的参数:
  - "high": 高质量思维链 (深度推理)
  - "medium": 中等质量思维链
  - "low": 低质量思维链 (快速推理)
  - "off": 禁用思维链

thinking 模式的作用:
  - 让模型先"思考"再回答
  - 提高复杂问题的回答质量
  - 展示推理过程,便于理解
  - 但会增加响应时间和 token 消耗

示例:
  # o1 模型 (强制 thinking)
  chat_provider = Kimi(...)
  if "always_thinking" in capabilities:
      chat_provider = chat_provider.with_thinking("high")
  # → 启用 thinking,用户无法关闭

  # kimi-code (可选 thinking)
  chat_provider = Kimi(...)
  if thinking is True and "thinking" in capabilities:
      chat_provider = chat_provider.with_thinking("high")
  # → 用户通过 --thinking 启用

  elif thinking is False:
      chat_provider = chat_provider.with_thinking("off")
  # → 用户通过 --no-thinking 禁用
""")

# ============================================================
# 第6步: 返回 LLM 对象
# ============================================================

print("\n" + "=" * 80)
print("第6步: 返回 LLM 对象")
print("=" * 80)

print("""
代码位置: src/kimi_cli/llm.py:231-237

核心逻辑:
  return LLM(
      chat_provider=chat_provider,      # ChatProvider 实例
      max_context_size=model.max_context_size,  # 最大上下文长度
      capabilities=capabilities,        # 模型能力集合
      model_config=model,               # 原始模型配置
      provider_config=provider,         # 原始提供商配置
  )

作用:
  将所有组件封装成 LLM 对象,返回给调用者。

LLM 对象结构:

  @dataclass(slots=True)
  class LLM:
      chat_provider: ChatProvider      # 实际的 LLM 客户端
      max_context_size: int            # 最大上下文长度 (tokens)
      capabilities: set[ModelCapability]  # 模型能力
      model_config: LLMModel | None    # 模型配置
      provider_config: LLMProvider | None  # 提供商配置

      @property
      def model_name(self) -> str:
          return self.chat_provider.model_name

LLM 对象的用途:

  1. chat_provider: 调用 LLM API
     - chat_provider.step(messages) → 生成响应
     - chat_provider.stream(messages) → 流式响应

  2. max_context_size: 判断是否需要压缩上下文
     - 如果历史对话过长,需要截断或总结
     - 避免超出模型的上下文窗口

  3. capabilities: 决定 Agent 行为
     - 如果支持 image_in,可以处理图片输入
     - 如果支持 thinking,可以启用推理模式

  4. model_config / provider_config: 保留原始配置
     - 用于日志记录
     - 用于错误诊断
     - 用于统计分析

使用示例:

  # 在 KimiCLI.create() 中
  llm = create_llm(provider, model, thinking=True, session_id=session.id, oauth=oauth)

  # 在 Runtime 中使用
  runtime = await Runtime.create(config, oauth, llm, session, yolo, skills_dir)

  # 在 Agent 中使用
  agent = await load_agent(agent_file, runtime, mcp_configs=mcp_configs)

  # 在 Soul 中调用
  response = await llm.chat_provider.step(messages)
""")

# ============================================================
# 完整流程总结
# ============================================================

print("\n" + "=" * 80)
print("完整流程总结")
print("=" * 80)

summary = """
create_llm() 执行流程:

📋 输入:
  - provider: LLMProvider (提供商配置)
  - model: LLMModel (模型配置)
  - thinking: bool | None (是否启用思维链)
  - session_id: str | None (会话ID)
  - oauth: OAuthManager | None (OAuth 管理器)

🔧 执行步骤:

1. ✅ 验证配置完整性
   ├─ 检查 provider.base_url
   ├─ 检查 model.model
   └─ 如果缺失 → 返回 None

2. 🔑 解析 API Key
   ├─ 如果使用 OAuth → oauth.resolve_api_key()
   └─ 否则 → provider.api_key.get_secret_value()

3. 🏭 根据 provider.type 创建 chat_provider
   ├─ kimi → Kimi(...)
   ├─ openai_legacy → OpenAILegacy(...)
   ├─ openai_responses → OpenAIResponses(...)
   ├─ anthropic → Anthropic(...)
   ├─ google_genai/gemini → GoogleGenAI(...)
   ├─ vertexai → GoogleGenAI(vertexai=True)
   ├─ _echo → EchoChatProvider()
   ├─ _scripted_echo → ScriptedEchoChatProvider(scripts)
   └─ _chaos → ChaosChatProvider(...)

4. 🎯 推导模型能力
   ├─ 从 model.capabilities 读取
   ├─ 根据模型名称推导
   │   ├─ "thinking"/"reason" → always_thinking
   │   └─ "kimi-code" → thinking + image_in + video_in
   └─ 返回 capabilities 集合

5. 🧠 应用 thinking 模式
   ├─ always_thinking → with_thinking("high")
   ├─ thinking=True + 支持 → with_thinking("high")
   ├─ thinking=False → with_thinking("off")
   └─ thinking=None → 保持默认

6. 📦 返回 LLM 对象
   └─ LLM(chat_provider, max_context_size, capabilities, ...)

📤 输出:
  LLM 对象,包含:
    - chat_provider: 实际的 LLM 客户端
    - max_context_size: 最大上下文长度
    - capabilities: 模型能力集合
    - model_config: 模型配置
    - provider_config: 提供商配置

🎯 支持的提供商:

  生产环境:
    ✅ Kimi (Moonshot)         - 美团内部主推
    ✅ OpenAI (GPT-4/3.5)      - 最流行
    ✅ Anthropic (Claude)      - 长上下文专家
    ✅ Google (Gemini)         - 多模态强项
    ✅ Vertex AI               - 企业部署

  测试环境:
    🧪 _echo                   - 简单回显
    🧪 _scripted_echo          - 脚本回显
    🧪 _chaos                  - 混沌工程

🔄 在 KimiCLI.create() 中的位置:

  KimiCLI.create()
    ↓
    1. 加载配置
    2. 创建 OAuth 管理器
    3. 确定模型和提供商
    4. 处理环境变量
    5. 确定运行模式
    6. ★ 创建 LLM 客户端 (create_llm)  ← 我们刚讲的
    7. 创建 Runtime
    8. 加载 Agent 规范
    9. 恢复 Context 并创建 Soul
    10. 返回 KimiCLI 实例

🎨 设计思想:

1. 工厂模式:
   根据 provider.type 动态创建对应的实现。

2. 统一抽象:
   所有提供商都实现 ChatProvider 接口,上层代码无需关心具体实现。

3. 配置灵活:
   支持配置文件、环境变量、OAuth 等多种方式。

4. 能力推导:
   根据模型名称智能推导能力,减少配置负担。

5. 测试友好:
   提供 mock provider (_echo, _scripted_echo, _chaos)。

💡 关键要点:

1. create_llm() 是 LLM 客户端的"工厂"
2. 它根据配置创建对应的 ChatProvider
3. 它推导模型能力并应用 thinking 模式
4. 它封装所有细节,返回统一的 LLM 对象
5. 上层代码通过 LLM 对象调用各种 LLM API
"""

print(summary)

print("\n" + "=" * 80)
print("演示结束 - 希望你现在理解了 create_llm() 函数!")
print("=" * 80)

print("""
🎯 核心价值:

create_llm() 提供了:
  ✅ 统一的 LLM 客户端抽象
  ✅ 支持多种主流 LLM 提供商
  ✅ 灵活的配置方式 (文件/环境变量/OAuth)
  ✅ 智能的能力推导
  ✅ 可插拔的测试 mock

这使得 kimi-cli 可以轻松切换不同的 LLM 提供商,
而不需要修改上层代码! 🚀
""")

