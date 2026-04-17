"""
Phase 2: 流式标记器

根据Phase 1的上下文，分段对文档进行重点标记。
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from rich.progress import Progress, TaskID

from .config import LLMConfig, MarkingConfig
from .llm_client import LLMClient
from .prompts import render_prompt, get_prompt
from .segmenter import DocumentContext, Segment, SegmentType

logger = logging.getLogger(__name__)


@dataclass
class MarkedResult:
    """标记结果"""
    segment_id: str
    original_content: str
    marked_content: str
    markers_count: int
    prompt_tokens: int
    completion_tokens: int
    model: str
    retry_count: int = 0


class Phase2Marker:
    """Phase 2标记器"""

    def __init__(
        self,
        llm_config: LLMConfig,
        marking_config: MarkingConfig,
    ):
        self.llm_config = llm_config
        self.marking_config = marking_config
        self.llm_client = LLMClient(llm_config)

    async def mark_segment(
        self,
        segment: Segment,
        context: DocumentContext,
        use_simple_prompt: bool = False,
    ) -> MarkedResult:
        """
        标记单个段落

        Args:
            segment: 待标记的段落
            context: 文档上下文
            use_simple_prompt: 是否使用简化版prompt（重试时使用）

        Returns:
            MarkedResult对象
        """
        # 某些类型不需要标记
        if segment.type in (
            SegmentType.CODE_BLOCK,
            SegmentType.HORIZONTAL_RULE,
            SegmentType.FRONT_MATTER,
        ):
            return MarkedResult(
                segment_id=segment.id,
                original_content=segment.content,
                marked_content=segment.content,
                markers_count=0,
                prompt_tokens=0,
                completion_tokens=0,
                model="",
            )

        # 渲染prompt
        prompt_name = (
            "phase2_segment_marking_simple"
            if use_simple_prompt
            else "phase2_segment_marking"
        )

        context_path_str = " > ".join(segment.context_path) if segment.context_path else "文档开头"

        prompt = render_prompt(
            get_prompt(prompt_name),
            domain=context.domain,
            subdomain=context.subdomain,
            document_type=context.document_type,
            target_audience=context.target_audience,
            main_topics=context.main_topics,
            key_entity_types=context.key_entity_types,
            naming_patterns=context.naming_patterns,
            segment_context=context_path_str,
            segment_content=segment.content,
        )

        # 调用LLM
        response = await self.llm_client.complete_with_fallback(prompt)

        # 提取标记后的内容
        marked_content = self._extract_content(response.content)

        # 统计标记数量
        markers_count = self._count_markers(marked_content)

        return MarkedResult(
            segment_id=segment.id,
            original_content=segment.content,
            marked_content=marked_content,
            markers_count=markers_count,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            model=response.model,
        )

    async def mark_all(
        self,
        segments: list[Segment],
        context: DocumentContext,
        progress: Optional[Progress] = None,
        task_id: Optional[TaskID] = None,
        max_concurrent: int = 3,
    ) -> list[MarkedResult]:
        """
        标记所有段落（并发处理）

        Args:
            segments: 分段列表
            context: 文档上下文
            progress: 可选的进度条
            task_id: 进度条任务ID
            max_concurrent: 最大并发数

        Returns:
            标记结果列表
        """
        semaphore = asyncio.Semaphore(max_concurrent)
        results = []

        async def mark_with_limit(segment: Segment) -> MarkedResult:
            async with semaphore:
                try:
                    result = await self.mark_segment(segment, context)
                    if progress and task_id is not None:
                        progress.advance(task_id)
                    return result
                except Exception as e:
                    logger.error(f"标记段落失败 {segment.id}: {e}")
                    # 失败时返回原始内容
                    return MarkedResult(
                        segment_id=segment.id,
                        original_content=segment.content,
                        marked_content=segment.content,
                        markers_count=0,
                        prompt_tokens=0,
                        completion_tokens=0,
                        model="",
                    )

        # 并发执行所有标记任务
        tasks = [mark_with_limit(seg) for seg in segments]
        results = await asyncio.gather(*tasks)

        return list(results)

    def _extract_content(self, response: str) -> str:
        """
        从LLM响应中提取标记后的内容

        处理可能的格式问题
        """
        content = response.strip()

        # 移除可能的markdown代码块标记
        if content.startswith("```markdown"):
            content = content[11:]
            if content.endswith("```"):
                content = content[:-3]
        elif content.startswith("```"):
            content = content[3:]
            if content.endswith("```"):
                content = content[:-3]

        return content.strip()

    def _count_markers(self, content: str) -> int:
        """统计粗体标记数量"""
        import re
        # 匹配 **text** 或 __text__
        pattern = r'\*\*[^*]+\*\*|__[^_]+__'
        matches = re.findall(pattern, content)
        return len(matches)


class RetryableMarker:
    """
    支持重试的标记器

    当标记结果验证失败时，自动重试
    """

    def __init__(
        self,
        llm_config: LLMConfig,
        marking_config: MarkingConfig,
    ):
        self.base_marker = Phase2Marker(llm_config, marking_config)
        self.marking_config = marking_config
        self.max_retries = llm_config.max_retries

    async def mark_with_retry(
        self,
        segment: Segment,
        context: DocumentContext,
        validator: Optional[callable] = None,
    ) -> MarkedResult:
        """
        带重试机制的标记

        Args:
            segment: 待标记段落
            context: 文档上下文
            validator: 可选的验证函数

        Returns:
            MarkedResult对象
        """
        for attempt in range(self.max_retries):
            use_simple = attempt > 0

            try:
                result = await self.base_marker.mark_segment(
                    segment, context, use_simple_prompt=use_simple
                )

                # 验证结果
                if validator:
                    is_valid, error_msg = validator(
                        segment.content, result.marked_content
                    )
                    if not is_valid:
                        logger.warning(
                            f"段落 {segment.id} 验证失败 ({attempt+1}/{self.max_retries}): {error_msg}"
                        )
                        if attempt < self.max_retries - 1:
                            import asyncio
                            await asyncio.sleep(2 ** attempt)  # 指数退避
                        continue

                result.retry_count = attempt
                return result

            except Exception as e:
                logger.error(f"标记段落 {segment.id} 失败 ({attempt+1}/{self.max_retries}): {e}")
                if attempt < self.max_retries - 1:
                    import asyncio
                    await asyncio.sleep(2 ** attempt)

        # 所有重试失败，返回原始内容
        logger.error(f"段落 {segment.id} 所有重试均失败，返回原始内容")
        return MarkedResult(
            segment_id=segment.id,
            original_content=segment.content,
            marked_content=segment.content,
            markers_count=0,
            prompt_tokens=0,
            completion_tokens=0,
            model="",
            retry_count=self.max_retries,
        )
