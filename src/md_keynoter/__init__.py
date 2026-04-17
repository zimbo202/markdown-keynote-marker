"""
md-keynoter: 智能Markdown重点标记工具

使用LLM自动识别并标记Markdown文档中的专业术语、关键概念和重要内容。
"""

__version__ = "0.1.0"
__author__ = "Developer"

from .config import Config, load_config
from .parser import MarkdownParser
from .segmenter import DocumentSegmenter, Segment, SegmentType
from .phase1_analyzer import Phase1Analyzer, DocumentContext
from .phase2_marker import Phase2Marker, MarkedResult
from .merger import ResultMerger, ValidationReport
from .llm_client import LLMClient, create_llm_client

__all__ = [
    "Config",
    "load_config",
    "MarkdownParser",
    "DocumentSegmenter",
    "Segment",
    "SegmentType",
    "Phase1Analyzer",
    "DocumentContext",
    "Phase2Marker",
    "MarkedResult",
    "ResultMerger",
    "ValidationReport",
    "LLMClient",
    "create_llm_client",
]
