"""
Phase 1: 文档上下文分析器

提取文档的领域、主题、受众等总体信息。
"""

import json
import logging
import re
from dataclasses import dataclass

from .config import LLMConfig
from .llm_client import LLMClient, LLMResponse
from .prompts import render_prompt, get_prompt
from .segmenter import DocumentContext, DocumentSegmenter

logger = logging.getLogger(__name__)


@dataclass
class AnalysisResult:
    """分析结果"""
    context: DocumentContext
    raw_response: str
    prompt_tokens: int
    completion_tokens: int
    model: str


class Phase1Analyzer:
    """Phase 1分析器"""

    def __init__(
        self,
        llm_config: LLMConfig,
    ):
        self.config = llm_config
        self.llm_client = LLMClient(llm_config)
        self.segmenter = DocumentSegmenter()

    async def analyze(self, content: str) -> AnalysisResult:
        """
        分析文档，提取上下文信息

        Args:
            content: 完整文档内容

        Returns:
            AnalysisResult对象
        """
        # 获取文档样本
        sample = self.segmenter.get_sample_for_analysis(content)
        logger.info(f"Phase 1: 分析文档样本 ({len(sample)} 字符)")

        # 渲染prompt
        prompt = render_prompt(
            get_prompt("phase1_context_extraction"),
            document_sample=sample
        )

        # 调用LLM
        try:
            response = await self.llm_client.complete_with_fallback(prompt)
        except Exception as e:
            logger.error(f"Phase 1 LLM调用失败: {e}")
            raise

        # 解析JSON响应
        context = self._parse_response(response.content)

        logger.info(f"Phase 1完成: 领域={context.domain}, 类型={context.document_type}")

        return AnalysisResult(
            context=context,
            raw_response=response.content,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            model=response.model,
        )

    def _parse_response(self, content: str) -> DocumentContext:
        """
        解析LLM的JSON响应

        处理可能的格式问题（如markdown代码块包裹）
        """
        # 尝试提取JSON（可能被 ```json 包裹）
        json_pattern = r'```(?:json)?\s*\n?(.*?)\n?```'
        match = re.search(json_pattern, content, re.DOTALL)

        if match:
            json_str = match.group(1).strip()
        else:
            json_str = content.strip()

        # 清理可能的额外字符
        # 找到第一个 { 和最后一个 }
        start = json_str.find('{')
        end = json_str.rfind('}')

        if start != -1 and end != -1 and end > start:
            json_str = json_str[start:end+1]

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            logger.warning(f"JSON解析失败，尝试修复: {e}")
            # 尝试修复常见的JSON格式问题
            json_str = self._fix_json(json_str)
            data = json.loads(json_str)

        return DocumentContext(
            domain=data.get("domain", ""),
            subdomain=data.get("subdomain", ""),
            document_type=data.get("document_type", ""),
            target_audience=data.get("target_audience", ""),
            main_topics=data.get("main_topics", []),
            key_entity_types=data.get("key_entity_types", []),
            naming_patterns=data.get("naming_patterns", []),
            complexity_level=data.get("complexity_level", ""),
        )

    def _fix_json(self, json_str: str) -> str:
        """
        尝试修复常见的JSON格式问题
        """
        # 移除尾部逗号
        json_str = re.sub(r',(\s*[}\]])', r'\1', json_str)

        # 修复单引号（应该使用双引号）
        # 简单处理：将未转义的单引号替换为双引号
        # 注意：这可能导致问题，但通常有效
        json_str = re.sub(r"(?<!\\)'", '"', json_str)

        return json_str


# 同步包装器（便于CLI使用）
def analyze_document(
    content: str,
    llm_config: LLMConfig,
) -> DocumentContext:
    """
    同步接口：分析文档
    """
    import asyncio

    analyzer = Phase1Analyzer(llm_config)
    result = asyncio.run(analyzer.analyze(content))
    return result.context
