"""
分段器测试
"""

import pytest

from md_keynoter.segmenter import DocumentSegmenter, SegmentType


class TestDocumentSegmenter:
    """测试文档分段器"""

    def test_simple_paragraph(self):
        """测试简单段落分段"""
        content = "# 标题\n\n这是一个段落。\n\n这是另一个段落。"
        segmenter = DocumentSegmenter(max_tokens_per_segment=1000)
        segments = segmenter.segment(content)

        assert len(segments) == 3
        assert segments[0].type == SegmentType.HEADING
        assert segments[1].type == SegmentType.PARAGRAPH
        assert segments[2].type == SegmentType.PARAGRAPH

    def test_code_block_preserved(self):
        """测试代码块保持完整"""
        content = """# 代码示例

```python
def hello():
    print("hello")
    print("world")
```

正文段落。
"""
        segmenter = DocumentSegmenter()
        segments = segmenter.segment(content)

        code_segments = [s for s in segments if s.type == SegmentType.CODE_BLOCK]
        assert len(code_segments) == 1
        assert "def hello()" in code_segments[0].content

    def test_heading_context(self):
        """测试标题上下文跟踪"""
        content = """# 第一章

## 1.1 小节

内容

## 1.2 小节

更多内容
"""
        segmenter = DocumentSegmenter()
        segments = segmenter.segment(content)

        # 找到段落段
        para_segments = [s for s in segments if s.type == SegmentType.PARAGRAPH]

        # 第一个段落应该在 "第一章 > 1.1 小节" 下
        assert "第一章" in para_segments[0].context_path
        assert "1.1 小节" in para_segments[0].context_path

    def test_long_paragraph_split(self):
        """测试长段落分割"""
        # 创建一个很长的段落（超过token限制）
        long_text = "这是一个句子。" * 500
        content = f"# 标题\n\n{long_text}"

        segmenter = DocumentSegmenter(max_tokens_per_segment=100)  # 很小的限制
        segments = segmenter.segment(content)

        para_segments = [s for s in segments if s.type == SegmentType.PARAGRAPH]
        assert len(para_segments) > 1  # 应该被分割成多个段


class TestDocumentContext:
    """测试文档上下文"""

    def test_to_dict(self):
        """测试转换为字典"""
        from md_keynoter.segmenter import DocumentContext

        ctx = DocumentContext(
            domain="计算机科学",
            subdomain="机器学习",
            main_topics=["深度学习", "神经网络"],
        )

        d = ctx.to_dict()
        assert d["domain"] == "计算机科学"
        assert d["subdomain"] == "机器学习"
        assert "深度学习" in d["main_topics"]
