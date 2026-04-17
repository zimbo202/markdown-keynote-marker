"""
文档分段模块

智能分段算法，确保：
1. 优先在段落边界分割
2. 代码块、表格作为独立单元
3. 保持上下文关联（章节路径）
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from .parser import MarkdownParser, ParseNode


class SegmentType(Enum):
    """分段类型"""
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    CODE_BLOCK = "code_block"
    TABLE = "table"
    LIST = "list"
    QUOTE = "quote"
    HORIZONTAL_RULE = "hr"
    FRONT_MATTER = "front_matter"


@dataclass
class Segment:
    """文档分段"""
    id: str  # 唯一标识
    type: SegmentType
    content: str  # 原始markdown内容
    context_path: list[str] = field(default_factory=list)  # 章节路径
    level: int = 0  # 标题层级（仅heading类型）
    info: str = ""  # 附加信息（如代码块语言）
    line_start: Optional[int] = None
    line_end: Optional[int] = None

    def __post_init__(self):
        # 确保ID唯一
        if not self.id:
            import hashlib
            content_hash = hashlib.md5(self.content.encode()).hexdigest()[:8]
            self.id = f"{self.type.value}_{content_hash}"


@dataclass
class DocumentContext:
    """文档上下文（Phase 1输出）"""
    domain: str = ""
    subdomain: str = ""
    document_type: str = ""
    target_audience: str = ""
    main_topics: list[str] = field(default_factory=list)
    key_entity_types: list[str] = field(default_factory=list)
    naming_patterns: list[str] = field(default_factory=list)
    complexity_level: str = ""

    def to_dict(self) -> dict:
        return {
            "domain": self.domain,
            "subdomain": self.subdomain,
            "document_type": self.document_type,
            "target_audience": self.target_audience,
            "main_topics": self.main_topics,
            "key_entity_types": self.key_entity_types,
            "naming_patterns": self.naming_patterns,
            "complexity_level": self.complexity_level,
        }


class DocumentSegmenter:
    """文档分段器"""

    # 估算token数（中文字符约1-2 token，英文约1 token per word）
    AVG_TOKENS_PER_CHAR = 1.5

    def __init__(self, max_tokens_per_segment: int = 2000):
        self.max_tokens = max_tokens_per_segment
        self.parser = MarkdownParser()

    def segment(self, content: str) -> list[Segment]:
        """
        将文档分割为多个段

        Returns:
            分段列表
        """
        # 提取front matter
        front_matter, remaining = self.parser.extract_front_matter(content)

        segments = []

        # 如果有front matter，作为第一段
        if front_matter:
            import yaml
            fm_content = yaml.dump(front_matter, allow_unicode=True, default_flow_style=False)
            segments.append(Segment(
                id="front_matter",
                type=SegmentType.FRONT_MATTER,
                content=f"---\n{fm_content}---",
                context_path=[],
            ))

        # 解析剩余内容
        nodes = self.parser.parse(remaining)

        # 跟踪章节路径
        heading_stack: list[tuple[int, str]] = []  # (level, text)

        for node in nodes:
            if node.type == "heading":
                # 更新章节路径
                level = node.level
                text = node.content

                # 弹出比当前级别低或相等的标题
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()

                heading_stack.append((level, text))

                # 创建标题段
                prefix = "#" * level
                context = [h[1] for h in heading_stack[:-1]]

                segments.append(Segment(
                    id=f"h{level}_{text[:20]}",
                    type=SegmentType.HEADING,
                    content=f"{prefix} {text}",
                    context_path=context.copy(),
                    level=level,
                ))

            elif node.type == "paragraph":
                context = [h[1] for h in heading_stack]
                text = node.content

                # 检查是否需要分割
                sub_segments = self._split_text_if_needed(
                    text, context, SegmentType.PARAGRAPH
                )
                segments.extend(sub_segments)

            elif node.type == "code_block":
                context = [h[1] for h in heading_stack]

                # 代码块作为独立单元
                fence = "```"
                lang = node.info or ""
                code_content = node.content

                segment_content = f"{fence}{lang}\n{code_content}{fence}"

                segments.append(Segment(
                    id=f"code_{len(segments)}",
                    type=SegmentType.CODE_BLOCK,
                    content=segment_content,
                    context_path=context,
                    info=node.info,
                ))

            elif node.type in ("bullet_list", "ordered_list"):
                context = [h[1] for h in heading_stack]

                # 列表作为整体，但如果太长可能需要分割
                list_text = node.content

                if self._estimate_tokens(list_text) > self.max_tokens:
                    # 列表太长，简单分割（每N项一段）
                    sub_segments = self._split_list(list_text, context)
                    segments.extend(sub_segments)
                else:
                    segments.append(Segment(
                        id=f"list_{len(segments)}",
                        type=SegmentType.LIST,
                        content=list_text,
                        context_path=context,
                    ))

            elif node.type == "blockquote":
                context = [h[1] for h in heading_stack]
                quote_text = node.content

                # 引用块如果太长也需要分割
                sub_segments = self._split_text_if_needed(
                    quote_text, context, SegmentType.QUOTE
                )
                segments.extend(sub_segments)

            elif node.type == "table":
                context = [h[1] for h in heading_stack]

                # 表格作为独立单元
                segments.append(Segment(
                    id=f"table_{len(segments)}",
                    type=SegmentType.TABLE,
                    content=node.content,
                    context_path=context,
                ))

            elif node.type == "hr":
                context = [h[1] for h in heading_stack]
                segments.append(Segment(
                    id=f"hr_{len(segments)}",
                    type=SegmentType.HORIZONTAL_RULE,
                    content="---",
                    context_path=context,
                ))

        return segments

    def _estimate_tokens(self, text: str) -> int:
        """估算文本的token数"""
        return int(len(text) * self.AVG_TOKENS_PER_CHAR)

    def _split_text_if_needed(
        self, text: str, context: list[str], seg_type: SegmentType
    ) -> list[Segment]:
        """
        如果文本超过token限制，则在句子边界分割
        """
        if self._estimate_tokens(text) <= self.max_tokens:
            return [Segment(
                id=f"{seg_type.value}_{hash(text) & 0xFFFFFF:06x}",
                type=seg_type,
                content=text,
                context_path=context,
            )]

        # 需要分割，按句子边界
        segments = []
        sentences = self._split_into_sentences(text)

        current_chunk = []
        current_tokens = 0

        for sentence in sentences:
            sentence_tokens = self._estimate_tokens(sentence)

            if current_tokens + sentence_tokens > self.max_tokens and current_chunk:
                # 保存当前块
                chunk_text = " ".join(current_chunk)
                segments.append(Segment(
                    id=f"{seg_type.value}_{len(segments)}",
                    type=seg_type,
                    content=chunk_text,
                    context_path=context,
                ))
                current_chunk = []
                current_tokens = 0

            current_chunk.append(sentence)
            current_tokens += sentence_tokens

        # 处理剩余内容
        if current_chunk:
            chunk_text = " ".join(current_chunk)
            segments.append(Segment(
                id=f"{seg_type.value}_{len(segments)}",
                type=seg_type,
                content=chunk_text,
                context_path=context,
            ))

        return segments

    def _split_into_sentences(self, text: str) -> list[str]:
        """
        将文本分割为句子

        支持中英文句子边界
        """
        # 中文句子结束符：。！？
        # 英文句子结束符：.!?
        # 但需要处理缩写如 Dr. Mr. 等

        pattern = r'([^。！？.!?]+[。！？.!?]+)'
        sentences = re.findall(pattern, text)

        # 处理剩余文本（如果没有结束符）
        remaining = re.sub(pattern, '', text).strip()
        if remaining:
            sentences.append(remaining)

        return [s.strip() for s in sentences if s.strip()]

    def _split_list(self, list_text: str, context: list[str]) -> list[Segment]:
        """分割长列表"""
        # 按列表项分割
        lines = list_text.split('\n')
        items = []
        current_item = []

        for line in lines:
            if re.match(r'^\s*[-*+]|^\s*\d+[.)]', line):
                if current_item:
                    items.append('\n'.join(current_item))
                    current_item = []
            current_item.append(line)

        if current_item:
            items.append('\n'.join(current_item))

        # 将列表项分组为段
        segments = []
        current_group = []
        current_tokens = 0

        for item in items:
            item_tokens = self._estimate_tokens(item)

            if current_tokens + item_tokens > self.max_tokens and current_group:
                segment = Segment(
                    id=f"list_part_{len(segments)}",
                    type=SegmentType.LIST,
                    content='\n'.join(current_group),
                    context_path=context,
                )
                segments.append(segment)
                current_group = []
                current_tokens = 0

            current_group.append(item)
            current_tokens += item_tokens

        if current_group:
            segment = Segment(
                id=f"list_part_{len(segments)}",
                type=SegmentType.LIST,
                content='\n'.join(current_group),
                context_path=context,
            )
            segments.append(segment)

        return segments

    def get_sample_for_analysis(self, content: str, max_chars: int = 3000) -> str:
        """
        获取文档样本用于Phase 1分析

        策略：取开头（标题+前N段）+结尾（最后N段）
        """
        nodes = self.parser.parse(content)

        sample_parts = []
        total_chars = 0

        # 取开头
        for node in nodes:
            text = node.content
            if total_chars + len(text) > max_chars // 2:
                break
            sample_parts.append(text)
            total_chars += len(text)

        # 取结尾
        remaining = max_chars - total_chars
        end_parts = []
        for node in reversed(nodes):
            text = node.content
            if len(text) > remaining:
                break
            end_parts.insert(0, text)
            remaining -= len(text)

        sample = '\n\n'.join(sample_parts)
        if end_parts and sample_parts:
            sample += '\n\n...\n\n'
        sample += '\n\n'.join(end_parts)

        return sample[:max_chars]
