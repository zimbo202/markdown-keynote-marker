"""
结果合并与验证模块

合并所有标记结果，并验证标记的正确性。
"""

import re
from dataclasses import dataclass, field
from typing import Optional

from .segmenter import Segment
from .phase2_marker import MarkedResult


@dataclass
class ValidationReport:
    """验证报告"""
    is_valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def add_error(self, message: str):
        self.errors.append(message)
        self.is_valid = False

    def add_warning(self, message: str):
        self.warnings.append(message)


class ResultMerger:
    """结果合并器"""

    def __init__(self):
        pass

    def merge(self, segments: list[Segment], results: list[MarkedResult]) -> str:
        """
        合并所有标记结果为完整文档

        Args:
            segments: 原始分段列表
            results: 标记结果列表（与segments顺序对应）

        Returns:
            完整的标记后文档
        """
        # 按segment_id映射结果
        result_map = {r.segment_id: r for r in results}

        # 按原始顺序合并
        merged_parts = []
        for segment in segments:
            result = result_map.get(segment.id)
            if result:
                merged_parts.append(result.marked_content)
            else:
                # 没有找到结果，使用原始内容
                merged_parts.append(segment.content)

        return "\n\n".join(merged_parts)

    def validate(
        self, original: str, marked: str, strict: bool = True
    ) -> ValidationReport:
        """
        验证标记结果的正确性

        Args:
            original: 原始内容
            marked: 标记后的内容
            strict: 是否使用严格模式

        Returns:
            ValidationReport对象
        """
        report = ValidationReport(is_valid=True)

        # 1. 验证去除标记后内容一致
        original_normalized = self._normalize(original)
        marked_normalized = self._normalize(marked)

        if original_normalized != marked_normalized:
            report.add_error("标记后的内容与原文不一致（去除标记后）")
            # 找出差异（前100字符）
            diff = self._find_diff(original_normalized, marked_normalized)
            report.add_error(f"差异位置: ...{diff}...")

        # 2. 检查未闭合的标记
        unclosed = self._check_unclosed_markers(marked)
        if unclosed:
            report.add_error(f"存在未闭合的粗体标记: {unclosed}")

        # 3. 检查嵌套标记
        nested = self._check_nested_markers(marked)
        if nested:
            report.add_warning(f"可能存在嵌套标记: {nested}")

        # 4. 检查代码块内的标记（如果不是注释）
        code_markers = self._check_code_block_markers(marked)
        if code_markers:
            report.add_warning(f"代码块内存在标记（可能违反约束）: {code_markers}")

        # 5. 检查URL内的标记
        url_markers = self._check_url_markers(marked)
        if url_markers:
            report.add_warning(f"URL内存在标记: {url_markers}")

        # 6. 检查标记比例
        ratio = self._calculate_marker_ratio(marked)
        if ratio > 0.5:
            report.add_warning(f"标记比例过高 ({ratio:.1%})，可能影响可读性")

        return report

    def _normalize(self, text: str) -> str:
        """
        规范化文本以便比较

        移除：
        - 粗体标记 ** **
        - 斜体标记 * * 或 _ _
        - 行首行尾空白
        - 连续空行合并为单个空行

        保留：
        - 段落内部换行（如列表项、引用块内的换行）
        """
        # 移除粗体和斜体标记
        normalized = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
        normalized = re.sub(r'\*([^*]+)\*', r'\1', normalized)
        normalized = re.sub(r'__([^_]+)__', r'\1', normalized)
        normalized = re.sub(r'_([^_]+)_', r'\1', normalized)

        # 按行处理，保留结构
        lines = normalized.split('\n')
        result_lines = []
        prev_empty = False

        for line in lines:
            # 去除行首行尾空白
            stripped = line.strip()

            # 跳过连续空行（合并为单个）
            if not stripped:
                if not prev_empty:
                    result_lines.append('')
                    prev_empty = True
                continue

            result_lines.append(stripped)
            prev_empty = False

        return '\n'.join(result_lines)

    def _find_diff(self, original: str, marked: str, context_lines: int = 3) -> str:
        """找出两个文本的第一个差异位置（按行比较）"""
        orig_lines = original.split('\n')
        marked_lines = marked.split('\n')

        # 逐行比较
        for i, (o_line, m_line) in enumerate(zip(orig_lines, marked_lines)):
            if o_line != m_line:
                start = max(0, i - context_lines)
                end = min(len(orig_lines), i + context_lines + 1)
                context = '\n'.join([
                    f"  {j}: {orig_lines[j] if j < len(orig_lines) else '(缺失)'}"
                    for j in range(start, end)
                ])
                return f"第{i+1}行不同:\n原文:\n  {o_line}\n标记后:\n  {m_line}\n上下文:\n{context}"

        # 行数不同
        if len(orig_lines) != len(marked_lines):
            return f"行数不同: {len(orig_lines)} vs {len(marked_lines)}"

        return "无差异"

    def _check_unclosed_markers(self, text: str) -> list[str]:
        """检查未闭合的粗体标记"""
        issues = []

        # 统计 ** 数量
        bold_stars = text.count('**')
        if bold_stars % 2 != 0:
            issues.append(f"** 标记数量为奇数 ({bold_stars})")

        # 检查每对标记是否正确配对
        pattern = r'\*\*'
        positions = [m.start() for m in re.finditer(pattern, text)]

        if len(positions) % 2 != 0:
            issues.append(f"未配对的 ** 标记")

        return issues

    def _check_nested_markers(self, text: str) -> list[str]:
        """检查嵌套标记"""
        issues = []

        # 检查 ** **text** ** 这种嵌套
        nested_pattern = r'\*\*[^*]*\*\*[^*]*\*\*'
        matches = re.findall(nested_pattern, text)

        for match in matches:
            # 统计这一小段中的 ** 数量
            if match.count('**') > 2:
                issues.append(match[:50])

        return issues

    def _check_code_block_markers(self, text: str) -> list[str]:
        """检查代码块内的标记"""
        issues = []

        # 匹配代码块
        code_pattern = r'```[\s\S]*?```'
        code_blocks = re.findall(code_pattern, text)

        for block in code_blocks:
            # 排除注释中的标记（简化处理：只检查明显的非注释行）
            lines = block.split('\n')[1:-1]  # 去掉 ``` 行
            for line in lines:
                # 如果不是注释行但有 **
                stripped = line.strip()
                if not stripped.startswith('#') and not stripped.startswith('//'):
                    if '**' in line:
                        issues.append(line[:50])

        return issues

    def _check_url_markers(self, text: str) -> list[str]:
        """检查URL内的标记"""
        issues = []

        # 匹配Markdown链接 [text](url)
        link_pattern = r'\[([^\]]+)\]\(([^)]+)\)'
        links = re.findall(link_pattern, text)

        for link_text, url in links:
            # 检查URL部分是否有 **
            if '**' in url:
                issues.append(url[:50])

        # 匹配裸URL
        url_pattern = r'https?://[^\s\)]+'
        urls = re.findall(url_pattern, text)

        for url in urls:
            if '**' in url:
                issues.append(url[:50])

        return issues

    def _calculate_marker_ratio(self, text: str) -> float:
        """计算标记内容的比例"""
        if not text:
            return 0.0

        # 统计被标记的内容长度
        marked_pattern = r'\*\*([^*]+)\*\*'
        marked_contents = re.findall(marked_pattern, text)

        marked_length = sum(len(m) for m in marked_contents)
        total_length = len(text)

        return marked_length / total_length if total_length > 0 else 0.0


class DocumentValidator:
    """
    文档级验证器

    对整个文档进行验证
    """

    def __init__(self):
        self.merger = ResultMerger()

    def validate_full_document(
        self,
        original: str,
        marked: str,
    ) -> ValidationReport:
        """
        验证整个标记后的文档

        Args:
            original: 原始文档
            marked: 标记后的文档

        Returns:
            ValidationReport对象
        """
        report = self.merger.validate(original, marked, strict=True)

        # 额外检查：确保front matter未被修改
        original_fm, original_body = self._extract_front_matter(original)
        marked_fm, marked_body = self._extract_front_matter(marked)

        if original_fm != marked_fm:
            report.add_warning("Front matter可能被修改")

        return report

    def _extract_front_matter(self, text: str) -> tuple[str, str]:
        """提取front matter和正文"""
        pattern = r'^(---\s*\n.*?\n---\s*\n)'
        match = re.match(pattern, text, re.DOTALL)

        if match:
            return match.group(1), text[match.end():]

        return "", text
