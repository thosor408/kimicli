#!/usr/bin/env python3
"""
演示 Typer 装饰器的工作原理
重点讲解 @cli.callback(invoke_without_command=True)
"""

import typer

print("=" * 70)
print("第1部分: 基础 - Typer 装饰器如何工作")
print("=" * 70)

# 创建 Typer 应用
app = typer.Typer()

print("\n1. 创建 Typer 应用:")
print("   app = typer.Typer()")
print(f"   类型: {type(app)}")
print(f"   app 对象: {app}")

# ============================================================
# 装饰器的本质
# ============================================================

print("\n" + "=" * 70)
print("第2部分: 装饰器的本质 (Python 基础)")
print("=" * 70)

# 装饰器是一个函数,接收函数作为参数,返回新函数
def my_decorator(func):
    """自定义装饰器示例"""
    print(f"  装饰器被调用,接收函数: {func.__name__}")

    def wrapper(*args, **kwargs):
        print(f"  [wrapper] 调用前")
        result = func(*args, **kwargs)
        print(f"  [wrapper] 调用后")
        return result

    return wrapper


print("\n使用装饰器:")

@my_decorator
def hello(name):
    print(f"  Hello, {name}!")
    return f"greeting_{name}"


print("\n调用被装饰的函数:")
result = hello("World")
print(f"返回值: {result}")

print("\n等价于:")
print("""
def hello(name):
    print(f"Hello, {name}!")
    return f"greeting_{name}"

hello = my_decorator(hello)  # ← 装饰器的本质!
""")

# ============================================================
# Typer 的 callback 装饰器
# ============================================================

print("\n" + "=" * 70)
print("第3部分: Typer 的 @cli.callback() 工作原理")
print("=" * 70)

# 模拟 Typer 内部实现
class SimplifiedTyper:
    """简化版 Typer,演示装饰器原理"""

    def __init__(self):
        self._callback_func = None
        self._commands = {}

    def callback(self, invoke_without_command=False):
        """
        装饰器工厂 (返回装饰器的函数)

        Args:
            invoke_without_command: 是否在没有子命令时调用
        """
        print(f"\n  📌 callback() 被调用,参数: invoke_without_command={invoke_without_command}")

        def decorator(func):
            """实际的装饰器"""
            print(f"  📌 装饰器接收函数: {func.__name__}")
            print(f"  📌 注册为回调函数")

            # 保存回调函数
            self._callback_func = func
            self._invoke_without_command = invoke_without_command

            return func  # 返回原函数 (不修改)

        return decorator  # 返回装饰器

    def command(self, name=None):
        """注册子命令"""
        def decorator(func):
            cmd_name = name or func.__name__
            print(f"  📌 注册子命令: {cmd_name}")
            self._commands[cmd_name] = func
            return func
        return decorator

    def __call__(self, *args):
        """当 CLI 被调用时执行"""
        print(f"\n  🚀 CLI 被调用,参数: {args}")

        # 检查是否有子命令
        if args and args[0] in self._commands:
            cmd_name = args[0]
            print(f"  ✓ 找到子命令: {cmd_name}")
            return self._commands[cmd_name]()

        # 没有子命令
        if self._invoke_without_command:
            print(f"  ✓ 没有子命令,调用回调函数")
            return self._callback_func() if self._callback_func else None
        else:
            print(f"  ✗ 没有子命令且 invoke_without_command=False,不执行")
            return None


print("\n演示装饰器注册过程:")
print("-" * 70)

# 创建 CLI 应用
demo_app = SimplifiedTyper()

# 使用装饰器
print("\n执行装饰器代码:")
print("@demo_app.callback(invoke_without_command=True)")
print("def main_command():")
print("    ...")

@demo_app.callback(invoke_without_command=True)
def main_command():
    print("    → 主命令执行!")
    return "main_result"


print("\n注册子命令:")
@demo_app.command()
def subcommand():
    print("    → 子命令执行!")
    return "sub_result"


print("\n" + "-" * 70)
print("测试调用:")
print("-" * 70)

print("\n1. 调用 CLI (无参数):")
demo_app()

print("\n2. 调用 CLI (有子命令):")
demo_app("subcommand")

# ============================================================
# 真实 Typer 的行为
# ============================================================

print("\n" + "=" * 70)
print("第4部分: 真实 Typer 的行为对比")
print("=" * 70)

# 场景1: invoke_without_command=True (默认命令)
print("\n场景1: invoke_without_command=True")
print("-" * 70)

app1 = typer.Typer()

@app1.callback(invoke_without_command=True)
def main1():
    """主命令 (默认执行)"""
    print("  → 主命令执行!")

@app1.command()
def sub1():
    """子命令"""
    print("  → 子命令执行!")

print("\n测试:")
print("$ python script.py          # 无参数")
print("  → 会执行 main1() ✅")
print("\n$ python script.py sub1     # 有子命令")
print("  → 会执行 sub1() ✅")

# 场景2: invoke_without_command=False (不是默认命令)
print("\n\n场景2: invoke_without_command=False")
print("-" * 70)

app2 = typer.Typer()

@app2.callback(invoke_without_command=False)  # 或者不传参数
def main2():
    """回调函数 (仅在子命令前执行)"""
    print("  → 回调函数执行! (子命令前)")

@app2.command()
def sub2():
    """子命令"""
    print("  → 子命令执行!")

print("\n测试:")
print("$ python script.py          # 无参数")
print("  → 不会执行任何命令,显示帮助 ⚠️")
print("\n$ python script.py sub2     # 有子命令")
print("  → 先执行 main2(),再执行 sub2() ✅")

# ============================================================
# kimi-cli 中的实际应用
# ============================================================

print("\n" + "=" * 70)
print("第5部分: kimi-cli 中的实际应用")
print("=" * 70)

print("""
在 src/kimi_cli/cli/__init__.py 中:

# 1. 创建 CLI 应用
cli = typer.Typer(
    help="Kimi, your next CLI agent.",
)

# 2. 注册默认命令 (主命令)
@cli.callback(invoke_without_command=True)
def kimi(
    ctx: typer.Context,
    print_mode: bool = False,
    yolo: bool = False,
    # ... 大量参数 ...
):
    '''Kimi, your next CLI agent.'''

    # 检查是否有子命令
    if ctx.invoked_subcommand is not None:
        return  # 有子命令,跳过主逻辑

    # 主逻辑: 启动 Agent
    asyncio.run(_reload_loop(session_id))

# 3. 注册子命令
@cli.command()
def login():
    '''Login to your Kimi account.'''
    # 登录逻辑
    ...

@cli.command()
def logout():
    '''Logout from your Kimi account.'''
    # 登出逻辑
    ...

cli.add_typer(mcp_cli, name="mcp")  # 添加子命令组
cli.add_typer(web_cli, name="web")  # 添加子命令组


实际使用:

$ kimi "你好"                    # 调用 kimi() 主命令 ✅
$ kimi --print "列出文件"        # 调用 kimi() 主命令 ✅
$ kimi login                     # 调用 login() 子命令 ✅
$ kimi mcp install filesystem    # 调用 mcp 子命令组 ✅
""")

# ============================================================
# 装饰器执行时机
# ============================================================

print("\n" + "=" * 70)
print("第6部分: 装饰器执行时机")
print("=" * 70)

print("""
装饰器在**模块加载时**执行,不是在调用时!

时间线:

T0: import kimi_cli.cli
    ↓
T1: 执行模块顶层代码
    ↓
    cli = typer.Typer(...)  # 创建 CLI 对象
    ↓
T2: 遇到装饰器
    ↓
    @cli.callback(invoke_without_command=True)
    # ↑ 立即执行! 返回装饰器函数
    ↓
T3: 装饰器接收函数
    ↓
    def kimi(...):
        ...
    # ↑ 函数定义完成后,立即被装饰器处理
    ↓
T4: 装饰器注册函数
    ↓
    cli._callback_func = kimi  # 保存到 CLI 对象
    ↓
T5: 模块加载完成
    ↓
    [此时 kimi() 函数已经注册,但还没有执行]
    ↓
T6: 用户调用 CLI
    ↓
    exit_code = cli()  # 这时才真正调用 kimi() 函数
    ↓
T7: Typer 内部逻辑
    ↓
    - 解析参数
    - 检查是否有子命令
    - 调用 cli._callback_func() (即 kimi 函数)
""")

# ============================================================
# 手动模拟完整流程
# ============================================================

print("\n" + "=" * 70)
print("第7部分: 手动模拟完整流程")
print("=" * 70)

class DetailedTyper:
    """详细的 Typer 模拟,展示完整流程"""

    def __init__(self):
        print("  [Typer] 初始化")
        self._callback_func = None
        self._invoke_without_command = False
        self._commands = {}

    def callback(self, invoke_without_command=False):
        """装饰器工厂"""
        print(f"  [Typer] callback() 被调用 (模块加载时)")
        print(f"         参数: invoke_without_command={invoke_without_command}")

        def decorator(func):
            print(f"  [Typer] 装饰器接收函数: {func.__name__}")
            print(f"  [Typer] 注册为回调函数")
            self._callback_func = func
            self._invoke_without_command = invoke_without_command
            return func

        return decorator

    def command(self, name=None):
        """注册子命令"""
        def decorator(func):
            cmd_name = name or func.__name__
            print(f"  [Typer] 注册子命令: {cmd_name}")
            self._commands[cmd_name] = func
            return func
        return decorator

    def __call__(self, args=None):
        """CLI 被调用"""
        print(f"\n  [Typer] CLI 被调用")
        print(f"         参数: {args}")

        # 检查子命令
        if args and args in self._commands:
            print(f"  [Typer] 找到子命令: {args}")
            print(f"  [Typer] 执行子命令函数")
            return self._commands[args]()

        # 检查回调
        if not args and self._invoke_without_command:
            print(f"  [Typer] 没有子命令,执行回调函数")
            return self._callback_func()

        print(f"  [Typer] 没有匹配的命令")
        return None


print("\n模拟模块加载:")
print("-" * 70)

# 模拟 kimi_cli/cli/__init__.py
print("\n# 模块顶层代码开始执行")
detailed_app = DetailedTyper()

print("\n# 遇到装饰器")
@detailed_app.callback(invoke_without_command=True)
def kimi_main():
    print("    → kimi_main() 执行!")
    return 0

print("\n# 注册子命令")
@detailed_app.command()
def login():
    print("    → login() 执行!")

print("\n# 模块加载完成")
print("-" * 70)

print("\n\n用户调用:")
print("-" * 70)

print("\n1. 调用: kimi")
detailed_app(args=None)

print("\n2. 调用: kimi login")
detailed_app(args="login")

# ============================================================
# 核心要点总结
# ============================================================

print("\n" + "=" * 70)
print("核心要点总结")
print("=" * 70)

summary = """
1. **装饰器的本质**
   @decorator
   def func():
       pass

   等价于:
   func = decorator(func)

2. **装饰器工厂**
   @cli.callback(invoke_without_command=True)

   等价于:
   decorator = cli.callback(invoke_without_command=True)
   kimi = decorator(kimi)

3. **执行时机**
   - 装饰器在**模块加载时**执行 (import 时)
   - 被装饰的函数在**调用时**执行 (cli() 时)

4. **invoke_without_command 参数**
   - True: 没有子命令时执行回调函数 (默认命令)
   - False: 只在子命令前执行回调函数 (前置钩子)

5. **kimi-cli 中的应用**
   @cli.callback(invoke_without_command=True)
   def kimi(...):
       if ctx.invoked_subcommand is not None:
           return  # 有子命令,跳过
       # 主逻辑
       asyncio.run(_reload_loop(...))

6. **完整流程**
   模块加载 → 装饰器注册函数 → 用户调用 cli() → Typer 路由 → 执行函数

7. **类比理解**
   - Flask: @app.route("/")
   - FastAPI: @app.get("/")
   - Typer: @cli.callback()

   都是在模块加载时注册路由/命令
"""

print(summary)

print("\n" + "=" * 70)
print("演示结束")
print("=" * 70)

