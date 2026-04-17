"""
命令行接口

提供用户交互入口。
"""

import asyncio
import logging
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.logging import RichHandler
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from .config import Config, check_api_key, load_config
from .merger import DocumentValidator, ResultMerger
from .phase1_analyzer import Phase1Analyzer, AnalysisResult
from .phase2_marker import MarkedResult, Phase2Marker, RetryableMarker
from .segmenter import DocumentSegmenter

console = Console()


def setup_logging(level: str, format: str) -> None:
    """配置日志"""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format=format,
        handlers=[RichHandler(console=console, rich_tracebacks=True)],
    )


def get_output_path(input_path: Path, suffix: str | None, overwrite: bool) -> Path:
    """确定输出文件路径"""
    if suffix is None:
        if overwrite:
            return input_path
        else:
            raise click.UsageError("--overwrite 为 false 时，必须指定 --suffix 或使用不同输出路径")

    output_path = input_path.parent / f"{input_path.stem}{suffix}{input_path.suffix}"
    return output_path


async def process_file(
    input_path: Path,
    output_path: Path,
    config: Config,
    dry_run: bool = False,
) -> tuple[bool, AnalysisResult | None, list[MarkedResult]]:
    """
    处理单个文件

    Returns:
        (success, analysis_result, marked_results)
    """
    logger = logging.getLogger(__name__)

    # 读取输入文件
    logger.info(f"读取文件: {input_path}")
    content = input_path.read_text(encoding="utf-8")

    # Phase 1: 分析文档上下文
    console.print("[bold blue]Phase 1:[/] 分析文档上下文...")
    analyzer = Phase1Analyzer(config.llm)

    try:
        analysis = await analyzer.analyze(content)
    except Exception as e:
        console.print(f"[bold red]Phase 1 失败:[/] {e}")
        return False, None, []

    # 显示分析结果
    context_table = Table(title="文档分析结果")
    context_table.add_column("属性", style="cyan")
    context_table.add_column("值", style="green")
    context_table.add_row("领域", analysis.context.domain)
    context_table.add_row("细分领域", analysis.context.subdomain)
    context_table.add_row("文档类型", analysis.context.document_type)
    context_table.add_row("目标读者", analysis.context.target_audience)
    context_table.add_row("复杂度", analysis.context.complexity_level)
    context_table.add_row("主要主题", ", ".join(analysis.context.main_topics[:5]))
    console.print(context_table)

    # Phase 2: 分段标记
    console.print("\n[bold blue]Phase 2:[/] 分段标记...")

    segmenter = DocumentSegmenter(config.segmentation.max_tokens_per_segment)
    segments = segmenter.segment(content)

    logger.info(f"文档分段完成: {len(segments)} 段")

    # 过滤掉不需要标记的段
    segments_to_mark = [
        s for s in segments
        if s.type.value not in ("code_block", "hr", "front_matter")
    ]

    console.print(f"需要标记的段落: {len(segments_to_mark)} / {len(segments)}")

    # 创建进度条
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task("标记中...", total=len(segments_to_mark))

        marker = RetryableMarker(config.llm, config.marking)

        # 创建验证器
        def validator(original: str, marked: str) -> tuple[bool, str]:
            merger = ResultMerger()
            report = merger.validate(original, marked)
            if not report.is_valid:
                return False, report.errors[0] if report.errors else "验证失败"
            return True, ""

        # 并发标记
        semaphore = asyncio.Semaphore(3)  # 限制并发数

        async def mark_one(seg):
            async with semaphore:
                result = await marker.mark_with_retry(seg, analysis.context, validator)
                progress.advance(task)
                return result

        marked_results = await asyncio.gather(*[
            mark_one(seg) for seg in segments_to_mark
        ])

    # 合并结果
    all_results = []
    marked_map = {r.segment_id: r for r in marked_results}

    for seg in segments:
        if seg.id in marked_map:
            all_results.append(marked_map[seg.id])
        else:
            # 未标记的段（代码块等）
            from .phase2_marker import MarkedResult
            all_results.append(MarkedResult(
                segment_id=seg.id,
                original_content=seg.content,
                marked_content=seg.content,
                markers_count=0,
                prompt_tokens=0,
                completion_tokens=0,
                model="",
            ))

    merger = ResultMerger()
    final_content = merger.merge(segments, all_results)

    # 验证最终文档
    console.print("\n[bold blue]验证结果...[/]")
    validator = DocumentValidator()
    report = validator.validate_full_document(content, final_content)

    if report.is_valid:
        console.print("[bold green]验证通过[/]")
    else:
        console.print("[bold yellow]验证警告:[/]")
        for error in report.errors:
            console.print(f"  [red]错误:[/] {error}")
        for warning in report.warnings:
            console.print(f"  [yellow]警告:[/] {warning}")

    # 显示统计
    total_markers = sum(r.markers_count for r in all_results)
    total_prompt_tokens = sum(r.prompt_tokens for r in all_results)
    total_completion_tokens = sum(r.completion_tokens for r in all_results)

    stats_table = Table(title="处理统计")
    stats_table.add_column("指标", style="cyan")
    stats_table.add_column("数值", style="green")
    stats_table.add_row("总段落数", str(len(segments)))
    stats_table.add_row("标记段落数", str(len(segments_to_mark)))
    stats_table.add_row("添加的标记数", str(total_markers))
    stats_table.add_row("Prompt Tokens", str(total_prompt_tokens))
    stats_table.add_row("Completion Tokens", str(total_completion_tokens))
    stats_table.add_row("总 Tokens", str(total_prompt_tokens + total_completion_tokens))
    console.print(stats_table)

    if dry_run:
        console.print("\n[yellow]Dry run 模式，不写入文件[/]")
        console.print("\n[bold]预览（前2000字符）:[/]")
        console.print(final_content[:2000])
        return True, analysis, all_results

    # 备份原文件
    if config.output.backup_original:
        backup_path = input_path.parent / f"{input_path.name}{config.output.backup_suffix}"
        if not backup_path.exists():  # 避免覆盖已有备份
            import shutil
            shutil.copy2(input_path, backup_path)
            logger.info(f"已备份原文件: {backup_path}")

    # 写入输出文件
    output_path.write_text(final_content, encoding="utf-8")
    console.print(f"\n[bold green]已保存到:[/] {output_path}")

    return True, analysis, all_results


@click.command()
@click.argument("input_path", type=click.Path(exists=True, path_type=Path))
@click.option(
    "-o", "--output",
    type=click.Path(path_type=Path),
    help="输出文件路径（默认使用 suffix 生成）"
)
@click.option(
    "--suffix",
    default=".marked",
    help="输出文件后缀（默认: .marked）"
)
@click.option(
    "--overwrite/--no-overwrite",
    default=False,
    help="是否覆盖原文件"
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, path_type=Path),
    help="配置文件路径"
)
@click.option(
    "--provider",
    help="LLM Provider (anthropic/openai/ollama)"
)
@click.option(
    "--model",
    help="LLM 模型名称"
)
@click.option(
    "--api-key",
    help="API 密钥"
)
@click.option(
    "--dry-run",
    is_flag=True,
    help="预览模式，不写入文件"
)
@click.option(
    "-v", "--verbose",
    is_flag=True,
    help="详细日志输出"
)
def main(
    input_path: Path,
    output: Path | None,
    suffix: str,
    overwrite: bool,
    config_path: Path | None,
    provider: str | None,
    model: str | None,
    api_key: str | None,
    dry_run: bool,
    verbose: bool,
) -> None:
    """
    Markdown重点标记工具

    智能识别并标记Markdown文档中的专业术语、关键概念和重要内容。

    示例:
        md-keynoter document.md
        md-keynoter document.md -o output.md
        md-keynoter docs/ -r --suffix .highlighted
    """
    # 加载配置
    config = load_config(config_path)

    # 设置日志级别
    log_level = "DEBUG" if verbose else config.logging.level
    setup_logging(log_level, config.logging.format)
    logger = logging.getLogger(__name__)

    # 命令行参数覆盖配置文件
    if provider:
        config.llm.provider = provider
    if model:
        config.llm.model = model
    if api_key:
        config.llm.api_key = api_key

    # 检查API密钥
    is_configured, message = check_api_key(config.llm)
    if not is_configured:
        console.print("[bold red]错误:[/] API密钥未配置")
        console.print(message)
        sys.exit(1)

    # 确定输出路径
    if output:
        output_path = output
    else:
        output_path = get_output_path(input_path, suffix, overwrite)

    # 检查输出文件是否已存在
    if output_path.exists() and not overwrite and not dry_run:
        if not click.confirm(f"输出文件已存在: {output_path}\n是否覆盖?"):
            console.print("已取消")
            sys.exit(0)

    # 处理文件
    console.print(f"[bold]处理文件:[/] {input_path}")
    console.print(f"[bold]输出到:[/] {output_path}\n")

    try:
        success, analysis, results = asyncio.run(process_file(
            input_path, output_path, config, dry_run
        ))

        if not success:
            sys.exit(1)

    except KeyboardInterrupt:
        console.print("\n[yellow]用户取消[/]")
        sys.exit(130)
    except Exception as e:
        logger.exception("处理失败")
        console.print(f"[bold red]错误:[/] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
