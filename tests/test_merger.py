"""
合并与验证测试
"""

import pytest

from md_keynoter.merger import ResultMerger, ValidationReport
from md_keynoter.phase2_marker import MarkedResult
from md_keynoter.segmenter import Segment, SegmentType


class TestResultMerger:
    """测试结果合并器"""

    def test_simple_merge(self):
        """测试简单合并"""
        segments = [
            Segment(id="s1", type=SegmentType.HEADING, content="# 标题"),
            Segment(id="s2", type=SegmentType.PARAGRAPH, content="原文"),
        ]

        results = [
            MarkedResult(
                segment_id="s1",
                original_content="# 标题",
                marked_content="# **标题**",
                markers_count=1,
                prompt_tokens=10,
                completion_tokens=5,
                model="test",
            ),
            MarkedResult(
                segment_id="s2",
                original_content="原文",
                marked_content="**原文**",
                markers_count=1,
                prompt_tokens=10,
                completion_tokens=5,
                model="test",
            ),
        ]

        merger = ResultMerger()
        merged = merger.merge(segments, results)

        assert "# **标题**" in merged
        assert "**原文**" in merged

    def test_validate_unchanged_content(self):
        """测试内容不变性验证"""
        merger = ResultMerger()

        original = "这是原文内容。"
        marked = "这是**原文**内容。"

        report = merger.validate(original, marked)
        assert report.is_valid

    def test_validate_modified_content(self):
        """测试检测内容被修改的情况"""
        merger = ResultMerger()

        original = "这是原文内容。"
        marked = "这是**修改后**的内容。"  # 原文被修改了

        report = merger.validate(original, marked)
        assert not report.is_valid
        assert any("不一致" in e for e in report.errors)

    def test_validate_unclosed_markers(self):
        """测试未闭合标记检测"""
        merger = ResultMerger()

        original = "文本"
        marked = "**文本"  # 未闭合

        report = merger.validate(original, marked)
        assert not report.is_valid
        assert any("未闭合" in e for e in report.errors)

    def test_calculate_marker_ratio(self):
        """测试标记比例计算"""
        merger = ResultMerger()

        text = "这是**标记**的**文本**内容。"
        ratio = merger._calculate_marker_ratio(text)

        assert ratio > 0
        assert ratio < 1
