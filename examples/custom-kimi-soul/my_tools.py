"""我的自定义工具实现 - 用于简历展示"""

from pathlib import Path
from typing import override

from kaos.path import KaosPath
from kosong.tooling import CallableTool2, ToolError, ToolOk, ToolReturnValue
from pydantic import BaseModel, Field

from kimi_cli.soul.agent import Runtime


class CountLinesParams(BaseModel):
    """统计代码行数的参数"""

    directory: str = Field(description="要统计的目录路径")
    extension: str = Field(default=".py", description="文件扩展名，默认 .py")


class CountLinesTool(CallableTool2[CountLinesParams]):
    """统计指定目录下特定类型文件的总行数"""

    name: str = "CountLines"
    params: type[CountLinesParams] = CountLinesParams

    def __init__(self, runtime: Runtime):
        description = (
            "统计指定目录下所有特定扩展名文件的代码行数。\n"
            "返回总行数、文件数量和每个文件的详细信息。"
        )
        super().__init__(description=description)
        self._work_dir = runtime.builtin_args.KIMI_WORK_DIR

    @override
    async def __call__(self, params: CountLinesParams) -> ToolReturnValue:
        try:
            target_dir = KaosPath(params.directory)
            if not target_dir.is_absolute():
                target_dir = self._work_dir / target_dir

            if not await target_dir.exists():
                return ToolError(
                    message=f"目录不存在: {target_dir}",
                    brief="Directory not found",
                )

            if not await target_dir.is_dir():
                return ToolError(
                    message=f"不是有效的目录: {target_dir}",
                    brief="Invalid directory",
                )

            # 统计逻辑
            total_lines = 0
            file_count = 0
            file_stats: list[dict[str, str | int]] = []

            # 递归查找文件
            async for file_path in target_dir.rglob(f"*{params.extension}"):
                if await file_path.is_file():
                    try:
                        content = await file_path.read_text()
                        lines = len(content.splitlines())
                        total_lines += lines
                        file_count += 1
                        file_stats.append(
                            {
                                "path": str(file_path.relative_to(target_dir)),
                                "lines": lines,
                            }
                        )
                    except Exception:
                        # 跳过无法读取的文件
                        continue

            # 格式化输出
            output_lines = [f"📊 统计结果: {params.extension} 文件\n"]
            output_lines.append(f"总行数: {total_lines:,}")
            output_lines.append(f"文件数: {file_count}\n")

            if file_stats:
                output_lines.append("详细信息:")
                # 按行数降序排列
                file_stats.sort(key=lambda x: x["lines"], reverse=True)
                for stat in file_stats[:10]:  # 只显示前10个
                    output_lines.append(f"  {stat['path']}: {stat['lines']} 行")
                if len(file_stats) > 10:
                    output_lines.append(f"  ... 还有 {len(file_stats) - 10} 个文件")

            return ToolOk(
                output="\n".join(output_lines),
                message=f"成功统计 {file_count} 个文件，共 {total_lines} 行代码",
            )

        except Exception as e:
            return ToolError(
                message=f"统计失败: {str(e)}",
                brief="Count failed",
            )


# === 简历可写的技术点 ===
# 1. 实现了 CallableTool2 协议，遵循 Kimi CLI 工具开发规范
# 2. 使用 Pydantic 进行参数验证和类型安全
# 3. 利用 KaosPath 实现跨平台文件系统抽象
# 4. 采用异步 I/O 处理文件读取，提升性能
# 5. 遵循 ToolOk/ToolError 返回模式，保证错误处理的一致性
# 6. 通过 Runtime 依赖注入获取工作目录等上下文信息

