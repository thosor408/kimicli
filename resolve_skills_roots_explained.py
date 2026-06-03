#!/usr/bin/env python3
"""
详细讲解 resolve_skills_roots() 函数 - 技能搜索路径解析机制

功能概述：
resolve_skills_roots() 是 Kimi CLI 中负责解析技能(Skills)搜索路径的核心函数。
它按照优先级顺序返回所有可能包含技能的目录列表。

为什么需要这个函数？
====================
Kimi CLI 支持多层级的技能系统：
1. 内置技能 (Built-in skills)    - 随代码打包分发的技能
2. 用户级技能 (User skills)       - ~/.agents/skills 等用户目录下的技能
3. 项目级技能 (Project skills)    - 项目/.agents/skills 等项目目录下的技能

这些技能可能分散在不同位置，resolve_skills_roots() 负责按优先级找到所有技能目录。
"""

from pathlib import Path
from typing import Optional


# ========== 辅助函数 ==========

def get_builtin_skills_dir() -> Path:
    """
    获取内置技能目录路径

    返回：src/kimi_cli/skills/
    这是代码库中随代码一起分发的技能

    示例：
    /path/to/kimi-cli/src/kimi_cli/skills/
    └── kimi-cli-help/
        └── SKILL.md
    """
    # __file__ 指向当前模块文件 src/kimi_cli/skill/__init__.py
    # .parent.parent 得到 src/kimi_cli/
    # / "skills" 得到 src/kimi_cli/skills/
    return Path(__file__).parent.parent / "skills"


def get_user_skills_dir_candidates() -> tuple:
    """
    获取用户级技能目录候选列表 (按优先级排序)

    返回多个候选路径，实际使用时会选择第一个存在的目录。

    示例路径：
    1. ~/.config/agents/skills/     (XDG 标准)
    2. ~/.agents/skills/            (推荐)
    3. ~/.kimi/skills/              (Kimi 特定)
    4. ~/.claude/skills/            (兼容 Claude Desktop)
    5. ~/.codex/skills/             (兼容其他 Agent)
    """
    return (
        Path.home() / ".config" / "agents" / "skills",
        Path.home() / ".agents" / "skills",
        Path.home() / ".kimi" / "skills",
        Path.home() / ".claude" / "skills",
        Path.home() / ".codex" / "skills",
    )


def get_project_skills_dir_candidates(work_dir: Path) -> tuple:
    """
    获取项目级技能目录候选列表 (按优先级排序)

    参数：
        work_dir: 当前工作目录 (项目根目录)

    返回：
        项目下可能包含技能的目录列表

    示例：
        如果 work_dir = /home/user/my-project/
        则返回：
        1. /home/user/my-project/.agents/skills/
        2. /home/user/my-project/.kimi/skills/
        3. /home/user/my-project/.claude/skills/
        4. /home/user/my-project/.codex/skills/
    """
    return (
        work_dir / ".agents" / "skills",
        work_dir / ".kimi" / "skills",
        work_dir / ".claude" / "skills",
        work_dir / ".codex" / "skills",
    )


def supports_builtin_skills() -> bool:
    """
    检查当前 KAOS 后端是否支持读取内置技能

    KAOS 是 Kimi CLI 的文件系统抽象层，支持：
    - local_kaos:  本地文件系统
    - ssh_kaos:    远程 SSH 文件系统
    - acp:         ACP 协议 (IDE 集成)

    内置技能随代码打包，只有本地和 ACP 模式能访问。
    SSH 模式下无法访问服务端的代码目录，所以不支持。

    返回：
        True  - 当前是 local 或 acp 模式，可以读取内置技能
        False - 当前是 ssh 模式，不支持内置技能
    """
    # 实际代码中会调用 get_current_kaos().name
    current_name = "local"  # 模拟：假设当前是本地模式
    return current_name in ("local", "acp")


async def find_first_existing_dir(candidates: tuple) -> Optional[Path]:
    """
    从候选列表中找到第一个存在的目录

    参数：
        candidates: 候选路径列表

    返回：
        第一个存在的目录路径，如果都不存在则返回 None

    为什么是异步？
        因为 KAOS 可能是远程文件系统 (SSH)，检查目录是否存在
        需要网络 I/O，所以使用 async/await
    """
    for candidate in candidates:
        # 实际代码中：await candidate.is_dir()
        # 这里简化处理，假设只有第一个候选存在
        if candidate.exists():
            return candidate
    return None


async def find_user_skills_dir() -> Optional[Path]:
    """
    查找用户级技能目录

    返回第一个存在的用户级技能目录
    """
    candidates = get_user_skills_dir_candidates()
    return await find_first_existing_dir(candidates)


async def find_project_skills_dir(work_dir: Path) -> Optional[Path]:
    """
    查找项目级技能目录

    参数：
        work_dir: 项目工作目录

    返回：
        第一个存在的项目级技能目录
    """
    candidates = get_project_skills_dir_candidates(work_dir)
    return await find_first_existing_dir(candidates)


# ========== 核心函数：resolve_skills_roots ==========

async def resolve_skills_roots(
    work_dir: Path,
    *,
    skills_dir_override: Optional[Path] = None,
) -> list[Path]:
    """
    解析技能搜索路径的优先级顺序

    这是技能系统的核心函数，负责按优先级返回所有技能目录。

    参数：
        work_dir: 当前工作目录 (项目根目录)
        skills_dir_override: 用户通过 --skills-dir 命令行参数指定的覆盖目录

    返回：
        技能目录列表 (按优先级排序，越靠前优先级越高)


    ===== 执行逻辑详解 =====
    """

    # Step 1: 初始化空的根目录列表
    roots: list[Path] = []


    # Step 2: 如果支持内置技能，首先添加内置技能目录
    # ------------------------------------------------------
    # 内置技能优先级最高！
    # 这样可以确保核心技能总是可用，即使用户目录下有同名技能
    if supports_builtin_skills():
        builtin_dir = get_builtin_skills_dir()
        roots.append(builtin_dir)
        print(f"[1] 添加内置技能目录: {builtin_dir}")


    # Step 3: 如果用户通过 --skills-dir 指定了覆盖目录
    # ---------------------------------------------------
    # 这是一个"强制覆盖"机制：
    # - 如果用户明确指定了技能目录，就只使用这个目录
    # - 不再搜索用户级和项目级目录
    # - 但内置技能目录仍然保留 (如果支持的话)
    #
    # 使用场景：
    # $ kimi --skills-dir /path/to/custom/skills chat
    #
    # 结果：
    # roots = [
    #     "/path/to/kimi-cli/src/kimi_cli/skills",  # 内置
    #     "/path/to/custom/skills"                   # 用户指定
    # ]
    if skills_dir_override is not None:
        roots.append(skills_dir_override)
        print(f"[2] 添加覆盖技能目录: {skills_dir_override}")
        print(f"[!] 因为指定了覆盖目录，跳过用户级和项目级搜索")
        return roots  # 立即返回，不再搜索其他目录


    # Step 4: 搜索用户级技能目录
    # ---------------------------
    # 从多个候选路径中找到第一个存在的目录
    # 候选路径：
    #   ~/.config/agents/skills/
    #   ~/.agents/skills/          <- 通常使用这个
    #   ~/.kimi/skills/
    #   ~/.claude/skills/
    #   ~/.codex/skills/
    #
    # 海象运算符 := 的作用：
    #   1. 调用 find_user_skills_dir() 获取结果
    #   2. 将结果赋值给 user_dir
    #   3. 如果结果不是 None，执行 if 块
    if user_dir := await find_user_skills_dir():
        roots.append(user_dir)
        print(f"[3] 添加用户级技能目录: {user_dir}")


    # Step 5: 搜索项目级技能目录
    # ---------------------------
    # 从项目的多个候选路径中找到第一个存在的目录
    # 候选路径 (假设 work_dir = /home/user/my-project)：
    #   /home/user/my-project/.agents/skills/   <- 推荐使用
    #   /home/user/my-project/.kimi/skills/
    #   /home/user/my-project/.claude/skills/
    #   /home/user/my-project/.codex/skills/
    if project_dir := await find_project_skills_dir(work_dir):
        roots.append(project_dir)
        print(f"[4] 添加项目级技能目录: {project_dir}")


    # Step 6: 返回所有技能根目录
    # ---------------------------
    print(f"\n最终技能搜索路径 (按优先级):")
    for i, root in enumerate(roots, 1):
        print(f"  {i}. {root}")

    return roots


# ========== 优先级覆盖规则 ==========

def explain_priority():
    """
    讲解技能的优先级覆盖规则

    当多个目录下有同名技能时，优先级高的会覆盖优先级低的。
    """
    print("\n" + "="*60)
    print("技能优先级覆盖规则")
    print("="*60)

    print("\n假设有以下技能目录结构：")
    print("""
    内置技能:
      src/kimi_cli/skills/
        └── my-skill/SKILL.md   (版本: 1.0, 内置)

    用户级技能:
      ~/.agents/skills/
        └── my-skill/SKILL.md   (版本: 2.0, 用户自定义)

    项目级技能:
      ./my-project/.agents/skills/
        └── my-skill/SKILL.md   (版本: 3.0, 项目特定)
    """)

    print("当用户运行 `/skill:my-skill` 时：")
    print("\n优先级顺序 (从高到低):")
    print("  1. 内置技能     (版本 1.0) ← 实际加载这个!")
    print("  2. 用户级技能   (版本 2.0)")
    print("  3. 项目级技能   (版本 3.0)")

    print("\n为什么内置技能优先级最高？")
    print("  - 确保核心功能的稳定性")
    print("  - 避免用户不小心覆盖重要的系统技能")
    print("  - 如果用户想自定义，可以用不同的名字")

    print("\n如果没有内置同名技能，则：")
    print("  1. 用户级技能   (版本 2.0) ← 加载这个")
    print("  2. 项目级技能   (版本 3.0)")

    print("\n如果只有项目级技能：")
    print("  1. 项目级技能   (版本 3.0) ← 加载这个")


# ========== 实际使用场景 ==========

async def scenario_normal_case():
    """
    场景1: 正常情况 - 扫描所有层级
    """
    print("\n" + "="*60)
    print("场景1: 正常启动，扫描所有技能目录")
    print("="*60)
    print("\n命令: $ kimi chat")
    print("\n执行:")

    work_dir = Path("/home/user/my-project")
    roots = await resolve_skills_roots(work_dir)

    print(f"\n结果: 找到 {len(roots)} 个技能目录")
    return roots


async def scenario_override_case():
    """
    场景2: 用户指定覆盖目录
    """
    print("\n" + "="*60)
    print("场景2: 用户通过 --skills-dir 指定自定义技能目录")
    print("="*60)
    print("\n命令: $ kimi --skills-dir /tmp/my-skills chat")
    print("\n执行:")

    work_dir = Path("/home/user/my-project")
    override_dir = Path("/tmp/my-skills")
    roots = await resolve_skills_roots(work_dir, skills_dir_override=override_dir)

    print(f"\n结果: 只使用内置 + 覆盖目录，共 {len(roots)} 个")
    return roots


async def scenario_ssh_case():
    """
    场景3: SSH 模式 - 不支持内置技能
    """
    print("\n" + "="*60)
    print("场景3: SSH 模式下的技能搜索")
    print("="*60)
    print("\n命令: $ kimi --ssh user@remote:/path/to/project chat")
    print("\n说明:")
    print("  - 远程机器上的 kimi-cli 代码可能版本不同")
    print("  - 无法访问本地的内置技能目录")
    print("  - 只能使用远程机器上的用户级和项目级技能")
    print("\n执行:")
    print("  _supports_builtin_skills() 返回 False")
    print("  跳过内置技能目录")

    # 模拟 SSH 模式
    # 在实际代码中，supports_builtin_skills() 会检测到 KAOS backend 是 ssh
    # 这里简化处理
    print("\n  搜索远程用户目录: /home/user/.agents/skills/")
    print("  搜索远程项目目录: /path/to/project/.agents/skills/")


# ========== 关键技术点 ==========

def explain_key_points():
    """
    讲解关键技术点
    """
    print("\n" + "="*60)
    print("关键技术点总结")
    print("="*60)

    print("\n1. 为什么是异步函数 (async)?")
    print("   - KAOS 抽象层支持远程文件系统 (SSH)")
    print("   - 检查目录是否存在需要网络 I/O")
    print("   - 使用 async/await 避免阻塞")

    print("\n2. KaosPath vs Path:")
    print("   - Path:     标准库 pathlib.Path, 只支持本地")
    print("   - KaosPath: Kimi CLI 自定义类型，支持本地+远程")
    print("   - KaosPath.unsafe_from_local_path() 将 Path 转换为 KaosPath")

    print("\n3. 海象运算符 := (Python 3.8+)")
    print("   传统写法:")
    print("     user_dir = await find_user_skills_dir()")
    print("     if user_dir:")
    print("         roots.append(user_dir)")
    print()
    print("   海象运算符简化:")
    print("     if user_dir := await find_user_skills_dir():")
    print("         roots.append(user_dir)")
    print()
    print("   优势: 赋值 + 条件判断一步完成，更简洁")

    print("\n4. 早返回 (Early Return) 模式:")
    print("   if skills_dir_override is not None:")
    print("       roots.append(skills_dir_override)")
    print("       return roots  # 立即返回，不执行后续代码")
    print()
    print("   好处: 避免嵌套的 if-else，逻辑更清晰")

    print("\n5. 分层技能系统的设计哲学:")
    print("   - 内置技能:   保证核心功能可用")
    print("   - 用户级技能: 用户全局自定义")
    print("   - 项目级技能: 项目特定需求")
    print("   - 类似 Python 的模块搜索路径 (sys.path)")


# ========== 调用流程追踪 ==========

def explain_call_chain():
    """
    讲解函数调用链
    """
    print("\n" + "="*60)
    print("函数调用链追踪")
    print("="*60)

    print("\n从 KimiCLI 启动到加载技能的完整流程：")
    print("""
    1. cli.py: main()
       └─> _run()
           └─> KimiCLI.create()
               └─> Runtime.create()
                   ├─> resolve_skills_roots()         # ← 我们正在讲的函数
                   │   ├─> _supports_builtin_skills()
                   │   ├─> get_builtin_skills_dir()
                   │   ├─> find_user_skills_dir()
                   │   │   └─> find_first_existing_dir()
                   │   │       └─> get_user_skills_dir_candidates()
                   │   └─> find_project_skills_dir()
                   │       └─> find_first_existing_dir()
                   │           └─> get_project_skills_dir_candidates()
                   │
                   └─> discover_skills_from_roots()   # 下一步：扫描技能
                       └─> 遍历每个 root 目录
                           └─> 查找 SKILL.md 文件
                               └─> 解析技能元数据
                                   └─> 注册到技能注册表
    """)

    print("\n关键数据流:")
    print("  resolve_skills_roots()  返回 →  [内置, 用户, 项目] 目录列表")
    print("  discover_skills_from_roots()  扫描 →  技能对象列表")
    print("  index_skills()  索引 →  {skill_name: Skill} 字典")
    print("  Runtime.skills  存储 →  供 Agent 使用")


# ========== 主函数 ==========

async def main():
    """
    主函数：运行所有演示场景
    """
    print("="*60)
    print("resolve_skills_roots() 详细讲解")
    print("="*60)

    # 讲解优先级规则
    explain_priority()

    # 场景1: 正常扫描
    await scenario_normal_case()

    # 场景2: 覆盖目录
    await scenario_override_case()

    # 场景3: SSH 模式
    await scenario_ssh_case()

    # 关键技术点
    explain_key_points()

    # 调用链
    explain_call_chain()

    print("\n" + "="*60)
    print("总结")
    print("="*60)
    print("""
resolve_skills_roots() 的核心职责：
1. 按优先级返回所有技能搜索路径
2. 支持内置、用户、项目三层技能体系
3. 支持 --skills-dir 覆盖机制
4. 兼容远程文件系统 (SSH)
5. 为后续的技能发现和加载提供基础

这个函数是 Kimi CLI 技能系统的"路径发现器"，
就像 Python 的 sys.path 为模块导入提供搜索路径一样。
    """)


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())

