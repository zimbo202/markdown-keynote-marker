#!/usr/bin/env python3
"""
Markdown重点标记工具 - 直接执行脚本

用法:
    python run_markdown.py <input_file> [output_file]
    python run_markdown.py deep-research-report.md
    python run_markdown.py deep-research-report.md output.md
"""

import asyncio
import sys
from pathlib import Path

# 添加src到路径
sys.path.insert(0, str(Path(__file__).parent / "src"))

from md_keynoter.config import load_config, check_api_key
from md_keynoter.segmenter import DocumentSegmenter
from md_keynoter.phase1_analyzer import Phase1Analyzer
from md_keynoter.phase2_marker import RetryableMarker
from md_keynoter.merger import ResultMerger, DocumentValidator
from md_keynoter.phase2_marker import MarkedResult


async def process_markdown(input_path: Path, output_path: Path = None) -> bool:
    """
    处理Markdown文件并添加重点标记

    Args:
        input_path: 输入文件路径
        output_path: 输出文件路径（可选，默认生成 .marked.md）

    Returns:
        是否成功
    """
    # 加载配置
    config = load_config()

    # 检查API密钥
    is_configured, message = check_api_key(config.llm)
    if not is_configured:
        print(message)
        return False

    # 读取输入文件
    print(f"📄 读取文件: {input_path}")
    content = input_path.read_text(encoding="utf-8")

    # Phase 1: 分析文档上下文
    print("\n🔍 Phase 1: 分析文档上下文...")
    analyzer = Phase1Analyzer(config.llm)

    try:
        analysis = await analyzer.analyze(content)
    except Exception as e:
        print(f"❌ Phase 1 失败: {e}")
        return False

    # 显示分析结果
    print(f"✓ 领域: {analysis.context.domain}")
    print(f"✓ 子领域: {analysis.context.subdomain}")
    print(f"✓ 文档类型: {analysis.context.document_type}")
    print(f"✓ 主要主题: {', '.join(analysis.context.main_topics[:3])}")

    # Phase 2: 分段标记
    print("\n✏️ Phase 2: 分段标记...")

    segmenter = DocumentSegmenter(config.segmentation.max_tokens_per_segment)
    segments = segmenter.segment(content)

    print(f"✓ 文档分段完成: {len(segments)} 段")

    # 过滤掉不需要标记的段
    segments_to_mark = [
        s for s in segments
        if s.type.value not in ("code_block", "hr", "front_matter")
    ]
    print(f"✓ 需要标记的段落: {len(segments_to_mark)} / {len(segments)}")

    # 创建标记器
    marker = RetryableMarker(config.llm, config.marking)

    # 创建验证器
    def validator(original: str, marked: str) -> tuple[bool, str]:
        merger = ResultMerger()
        report = merger.validate(original, marked)
        if not report.is_valid:
            return False, report.errors[0] if report.errors else "验证失败"
        return True, ""

    # 并发标记
    from rich.progress import Progress, SpinnerColumn, TextColumn

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        transient=True,
    ) as progress:
        task = progress.add_task("标记中...", total=len(segments_to_mark))

        semaphore = asyncio.Semaphore(3)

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
            from md_keynoter.phase2_marker import MarkedResult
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
    print("\n🔎 验证结果...")
    doc_validator = DocumentValidator()
    report = doc_validator.validate_full_document(content, final_content)

    if report.is_valid:
        print("✓ 验证通过")
    else:
        print("⚠️ 验证警告:")
        for warning in report.warnings:
            print(f"  - {warning}")

    # 显示统计
    total_markers = sum(r.markers_count for r in all_results)
    total_prompt_tokens = sum(r.prompt_tokens for r in all_results)
    total_completion_tokens = sum(r.completion_tokens for r in all_results)

    print(f"\n📊 统计:")
    print(f"  - 添加的标记数: {total_markers}")
    print(f"  - Prompt Tokens: {total_prompt_tokens}")
    print(f"  - Completion Tokens: {total_completion_tokens}")
    print(f"  - 总 Tokens: {total_prompt_tokens + total_completion_tokens}")

    # 确定输出路径
    if output_path is None:
        output_path = input_path.parent / f"{input_path.stem}.marked{input_path.suffix}"

    # 写入输出文件
    output_path.write_text(final_content, encoding="utf-8")
    print(f"\n✅ 已保存到: {output_path}")

    return True


def main():
    """主函数"""
    # 解析命令行参数
    if len(sys.argv) < 2:
        print("用法: python run_markdown.py <input_file> [output_file]")
        print("示例:")
        print("  python run_markdown.py report.md")
        print("  python run_markdown.py report.md output.md")
        sys.exit(1)

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2]) if len(sys.argv) > 2 else None

    # 检查输入文件
    if not input_path.exists():
        print(f"错误: 文件不存在: {input_path}")
        sys.exit(1)

    # 运行处理
    try:
        success = asyncio.run(process_markdown(input_path, output_path))
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\n用户取消")
        sys.exit(130)
    except Exception as e:
        print(f"\n❌ 处理失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
