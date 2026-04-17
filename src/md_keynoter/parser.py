"""
Markdown解析模块

基于markdown-it-py解析Markdown文档，提取结构和内容。
"""

import re
from dataclasses import dataclass
from typing import Optional

from markdown_it import MarkdownIt
from markdown_it.token import Token


@dataclass
class ParseNode:
    """解析节点"""
    type: str
    content: str
    level: int = 0  # 标题层级
    info: str = ""  # 代码块语言等信息
    map: Optional[tuple] = None  # 行号范围
    children: list["ParseNode"] = None

    def __post_init__(self):
        if self.children is None:
            self.children = []


class MarkdownParser:
    """Markdown解析器"""

    def __init__(self):
        self.md = MarkdownIt()

    def parse(self, content: str) -> list[ParseNode]:
        """
        解析Markdown内容为节点列表

        Returns:
            顶层节点列表
        """
        tokens = self.md.parse(content)
        nodes = []
        i = 0

        while i < len(tokens):
            token = tokens[i]

            if token.type == "heading_open":
                # 处理标题
                node, i = self._parse_heading(tokens, i, content)
                nodes.append(node)

            elif token.type == "paragraph_open":
                # 处理段落
                node, i = self._parse_paragraph(tokens, i, content)
                nodes.append(node)

            elif token.type == "fence":
                # 处理代码块
                node = self._parse_code_block(token)
                nodes.append(node)
                i += 1

            elif token.type == "bullet_list_open" or token.type == "ordered_list_open":
                # 处理列表
                node, i = self._parse_list(tokens, i, content)
                nodes.append(node)

            elif token.type == "blockquote_open":
                # 处理引用块
                node, i = self._parse_blockquote(tokens, i, content)
                nodes.append(node)

            elif token.type == "hr":
                # 分隔线
                nodes.append(ParseNode(type="hr", content="---"))
                i += 1

            elif token.type == "table_open":
                # 处理表格
                node, i = self._parse_table(tokens, i, content)
                nodes.append(node)

            else:
                i += 1

        return nodes

    def _parse_heading(
        self, tokens: list[Token], start: int, content: str
    ) -> tuple[ParseNode, int]:
        """解析标题"""
        open_token = tokens[start]
        level = int(open_token.tag[1])  # h1 -> 1

        # 找到内容
        content_token = tokens[start + 1]
        if content_token.type == "inline":
            text = content_token.content
        else:
            text = ""

        node = ParseNode(
            type="heading",
            content=text,
            level=level,
            map=open_token.map,
        )

        return node, start + 3  # open + inline + close

    def _parse_paragraph(
        self, tokens: list[Token], start: int, content: str
    ) -> tuple[ParseNode, int]:
        """解析段落"""
        open_token = tokens[start]

        content_token = tokens[start + 1]
        if content_token.type == "inline":
            text = content_token.content
        else:
            text = ""

        node = ParseNode(
            type="paragraph",
            content=text,
            map=open_token.map,
        )

        return node, start + 3  # open + inline + close

    def _parse_code_block(self, token: Token) -> ParseNode:
        """解析代码块"""
        return ParseNode(
            type="code_block",
            content=token.content,
            info=token.info,  # 语言信息
            map=token.map,
        )

    def _parse_list(
        self, tokens: list[Token], start: int, content: str
    ) -> tuple[ParseNode, int]:
        """解析列表"""
        open_token = tokens[start]
        list_type = "bullet_list" if open_token.type == "bullet_list_open" else "ordered_list"

        items = []
        i = start + 1

        while i < len(tokens) and tokens[i].type not in (
            "bullet_list_close",
            "ordered_list_close",
        ):
            if tokens[i].type == "list_item_open":
                # 解析列表项内容
                item_content = []
                i += 1

                while i < len(tokens) and tokens[i].type != "list_item_close":
                    if tokens[i].type in ("paragraph_open", "bullet_list_open", "ordered_list_open"):
                        # 递归解析嵌套内容
                        if tokens[i].type == "paragraph_open":
                            node, i = self._parse_paragraph(tokens, i, content)
                            item_content.append(node)
                        else:
                            node, i = self._parse_list(tokens, i, content)
                            item_content.append(node)
                    else:
                        i += 1

                items.append(item_content)
            else:
                i += 1

        # 重建原始列表文本
        list_text = self._reconstruct_list(tokens, start, i, content)

        node = ParseNode(
            type=list_type,
            content=list_text,
            map=open_token.map,
            children=[item for sublist in items for item in sublist],
        )

        return node, i + 1  # +1 for close token

    def _parse_blockquote(
        self, tokens: list[Token], start: int, content: str
    ) -> tuple[ParseNode, int]:
        """解析引用块"""
        open_token = tokens[start]

        # 收集引用块内的所有内容
        children = []
        i = start + 1

        while i < len(tokens) and tokens[i].type != "blockquote_close":
            if tokens[i].type == "paragraph_open":
                node, i = self._parse_paragraph(tokens, i, content)
                children.append(node)
            elif tokens[i].type == "heading_open":
                node, i = self._parse_heading(tokens, i, content)
                children.append(node)
            elif tokens[i].type == "bullet_list_open" or tokens[i].type == "ordered_list_open":
                node, i = self._parse_list(tokens, i, content)
                children.append(node)
            elif tokens[i].type == "fence":
                children.append(self._parse_code_block(tokens[i]))
                i += 1
            else:
                i += 1

        # 重建原始引用文本
        quote_text = self._reconstruct_blockquote(tokens, start, i, content)

        node = ParseNode(
            type="blockquote",
            content=quote_text,
            map=open_token.map,
            children=children,
        )

        return node, i + 1

    def _parse_table(
        self, tokens: list[Token], start: int, content: str
    ) -> tuple[ParseNode, int]:
        """解析表格"""
        # 表格解析较复杂，简化处理：直接提取行号范围的内容
        open_token = tokens[start]

        i = start + 1
        while i < len(tokens) and tokens[i].type != "table_close":
            i += 1

        # 重建表格文本
        table_text = self._reconstruct_table(tokens, start, i, content)

        node = ParseNode(
            type="table",
            content=table_text,
            map=open_token.map,
        )

        return node, i + 1

    def _reconstruct_list(
        self, tokens: list[Token], start: int, end: int, content: str
    ) -> str:
        """从token重建列表原始文本"""
        lines = []
        in_item = False

        i = start
        while i < end:
            token = tokens[i]

            if token.type == "list_item_open":
                in_item = True
                # 确定列表标记
                marker = "- "  # 默认无序
                if i > 0 and tokens[i - 1].type == "ordered_list_open":
                    # 有序列表需要计算序号
                    marker = "1. "

            elif token.type == "list_item_close":
                in_item = False

            elif token.type == "inline" and in_item:
                # 添加列表项内容，需要缩进
                text = token.content
                lines.append(f"- {text}")

            i += 1

        return "\n".join(lines)

    def _reconstruct_blockquote(
        self, tokens: list[Token], start: int, end: int, content: str
    ) -> str:
        """从token重建引用块原始文本"""
        lines = []

        i = start + 1  # 跳过 open
        while i < end:
            token = tokens[i]

            if token.type == "inline":
                text = token.content
                for line in text.split("\n"):
                    lines.append(f"> {line}")

            i += 1

        return "\n".join(lines)

    def _reconstruct_table(
        self, tokens: list[Token], start: int, end: int, content: str
    ) -> str:
        """从token重建表格原始文本（简化版）"""
        # 表格重建较复杂，返回占位
        # 实际应用中应该更精确地重建
        return "[表格内容]"

    def extract_front_matter(self, content: str) -> tuple[dict, str]:
        """
        提取YAML front matter

        Returns:
            (front_matter_dict, remaining_content)
        """
        pattern = r"^---\s*\n(.*?)\n---\s*\n"
        match = re.match(pattern, content, re.DOTALL)

        if match:
            import yaml

            try:
                front_matter = yaml.safe_load(match.group(1))
                remaining = content[match.end() :]
                return front_matter or {}, remaining
            except yaml.YAMLError:
                pass

        return {}, content
