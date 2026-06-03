# MCP 完整详解

先看一下项目里 MCP 相关的实现：

信息足够了，来系统讲解。

---

## MCP 是什么？

**MCP（Model Context Protocol）** 是 Anthropic 在 2024 年提出的开放协议，目标是：

> 让 AI Agent 能以统一的方式调用外部工具和服务，就像 USB 是设备接口标准一样。

**没有 MCP 之前**：每个 AI 工具都要自己实现工具集成，GitHub 工具、数据库工具、浏览器工具各写各的，重复劳动，且互不兼容。

**有了 MCP 之后**：工具提供方实现一个 MCP Server，任何支持 MCP 的 AI（kimi、Claude、Cursor 等）都能直接接入，一次实现，到处使用。

---

## 架构：三角关系

```
你的问题（自然语言）
        │
        ▼
  kimi-cli（MCP Client）
  ┌─────────────────────────────────┐
  │  KimiSoul → 调用 MCPTool       │
  │  MCPTool → fastmcp.Client       │
  └──────────────┬──────────────────┘
                 │  MCP 协议通信
        ┌────────┴────────┐
        ▼                 ▼
  MCP Server A      MCP Server B
  (GitHub)          (数据库)
  提供工具：         提供工具：
  - list_repos      - query
  - create_issue    - insert
  - get_pr          - update

```

kimi 是 **MCP Client**（消费工具），外部服务是 **MCP Server**（提供工具）。协议本身只定义了「如何列出工具」「如何调用工具」「如何返回结果」，不关心工具内部实现。

---

## 两种传输方式

### stdio 方式（本地进程）

```JSON
{
  "mcpServers": {
    "chrome-devtools": {
      "command": "npx",
      "args": ["chrome-devtools-mcp@latest"]
    }
  }
}

```

kimi 启动一个子进程 `npx chrome-devtools-mcp@latest`，通过该子进程的 **stdin/stdout** 通信（和 kimi worker 与父进程的通信方式一模一样！）。

适合：本地安装的命令行工具。

### HTTP 方式（远程服务）

```JSON
{
  "mcpServers": {
    "context7": {
      "url": "https://mcp.context7.com/mcp",
      "transport": "http"
    }
  }
}

```

kimi 通过 HTTP 请求与远程 MCP Server 通信。支持 OAuth 认证（`"auth": "oauth"`）。

适合：SaaS 服务提供的 MCP 接口。

---

## 在 kimi-cli 里的完整生命周期

### 第一步：用户注册 MCP Server

```Shell
kimi mcp add --transport http context7 https://mcp.context7.com/mcp

```

写入 `~/.kimi/mcp.json`：

```JSON
{
  "mcpServers": {
    "context7": {
      "url": "https://mcp.context7.com/mcp",
      "transport": "http"
    }
  }
}

```

### 第二步：worker 启动时加载配置

```Python
# worker.py
default_mcp_file = get_global_mcp_config_file()   # ~/.kimi/mcp.json
mcp_configs = [json.loads(raw)]                    # 解析 JSON

kimi_cli = await KimiCLI.create(session, mcp_configs=mcp_configs)

```

### 第三步：`load_agent` 调用 `load_mcp_tools`

```Python
# soul/agent.py
if mcp_configs:
    await toolset.load_mcp_tools(validated_mcp_configs, runtime)

```

### 第四步：`load_mcp_tools` 连接服务器，发现工具

```Python
# soul/toolset.py
async def _connect_server(server_name, server_info):
    async with server_info.client as client:
        for tool in await client.list_tools():    # ← 向 MCP Server 查询可用工具列表
            server_info.tools.append(MCPTool(server_name, tool, client, ...))
    
    for tool in server_info.tools:
        self.add(tool)    # ← 注册进 toolset，LLM 可以调用这些工具了

```

`in_background=True`（默认）意味着连接是**后台异步进行**的，不阻塞 worker 启动。启动时在前端看到「Loading MCP tools...」提示就是这个机制。

### 第五步：LLM 决定调用 MCP 工具

```Python
# MCPTool.__call__
async def __call__(self, **kwargs):
    # 先请求用户审批（除非 yolo 模式）
    if not await self._runtime.approval.request(...):
        return ToolRejectedError()
    
    # 调用远程 MCP Server
    async with self._client as client:
        result = await client.call_tool(
            self._mcp_tool.name,
            kwargs,
            timeout=self._timeout,
        )
    return convert_mcp_tool_result(result)

```

---

## `mcp` 命令汇总

```Shell
kimi mcp add    --transport http  name  url       # 添加 HTTP MCP 服务器
kimi mcp add    --transport stdio name -- command # 添加 stdio MCP 服务器
kimi mcp remove name                              # 删除
kimi mcp list                                     # 列出所有已配置的服务器
kimi mcp test   name                              # 测试连接，列出可用工具
kimi mcp auth   name                              # OAuth 授权（浏览器弹窗）
kimi mcp reset-auth name                          # 清除 OAuth token

```

---

## 实际例子

假设你配置了 GitHub MCP Server：

```Shell
kimi mcp add --transport http github https://api.githubcopilot.com/mcp --auth oauth
kimi mcp auth github   # 浏览器授权

```

之后跟 kimi 对话时可以直接说：

> 「帮我看一下 kimi-cli 仓库最近的 PR」

kimi 会自动调用 `github:list_pull_requests` 工具，获取数据后回答你，整个过程对你透明。

---

## 总结一句话

MCP 是「让 AI 能调用外部服务工具的标准接口协议」。`~/.kimi/mcp.json` 是你注册的工具服务器列表，worker 启动时加载它，把服务器提供的工具注册进 toolset，LLM 在需要时就可以调用这些工具，就像调用内置的 Shell/FileRead 工具一样。
