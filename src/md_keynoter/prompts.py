"""
Prompt模板定义

包含Phase 1和Phase 2使用的所有Prompt模板。
使用Jinja2风格的变量替换（双大括号）。
"""

# Phase 1: 文档上下文提取
PHASE1_CONTEXT_EXTRACTION = """请分析以下Markdown文档，提取关键上下文信息。

## 输入文档
```markdown
{{document_sample}}
```

## 分析任务

请提取以下信息（以JSON格式返回）：

```json
{
  "domain": "文档所属领域（如：计算机科学/医学/法律/经济学等）",
  "subdomain": "细分领域（如：机器学习/心血管病学/知识产权/宏观经济学）",
  "document_type": "文档类型（论文/教程/文档/报告/博客/书籍章节等）",
  "target_audience": "目标读者（专业人士/初学者/普通读者/学生）",
  "main_topics": ["主题1", "主题2", "主题3"],
  "key_entity_types": [
    "该领域的重要概念类型",
    "技术术语类别",
    "特定命名实体类型"
  ],
  "naming_patterns": [
    "专业术语的识别模式",
    "特定前缀/后缀模式"
  ],
  "complexity_level": "内容复杂度（基础/中级/高级）"
}
```

## 要求
1. 基于文档标题、摘要、前几段及整体结构进行分析
2. 如果文档较长，基于提供的样本进行合理推断
3. 返回必须是**有效的JSON格式**，不要添加解释性文字或其他markdown标记
4. 所有字段必须填写，不能为空

## 输出
"""

# Phase 2: 分段内容标记
PHASE2_SEGMENT_MARKING = """你是一名专业的文档编辑助手，任务是为Markdown文档添加重点标记。

## 文档上下文（来自Phase 1分析）
- 领域：{{domain}}
- 细分领域：{{subdomain}}
- 文档类型：{{document_type}}
- 目标读者：{{target_audience}}
- 主要主题：{{main_topics}}
- 关键实体类型：{{key_entity_types}}
- 术语识别模式：{{naming_patterns}}

## 标记规则

请将以下**专业内容**使用 `**粗体**` 标记：

1. **专业术语**：领域特定的技术名词、概念名称
   - 例：在计算机文档中，`**递归**`、`**时间复杂度**`、`**二叉树**`
   - 例：在医学文档中，`**心肌梗死**`、`**冠状动脉**`

2. **关键概念**：核心定义、重要理论、方法论
   - 例：`**面向对象编程**` 是一种编程范式
   - 例：根据 `**牛顿第三定律**`

3. **重要观点/结论**：作者的核心论点、研究发现
   - 例：实验结果表明，`**温度是主要影响因素**`

4. **关键实体**：重要的工具、标准、人名、组织
   - 例：使用 `**Python**` 语言、遵循 `**ISO 9001**` 标准

5. **数值与量化信息**：关键数据、指标、阈值（仅在强调其重要性时）
   - 例：准确率达到 `**95.2%**`、`**O(n log n)**` 复杂度

## ⚠️ 严格约束

1. **绝对禁止修改原文**：只能添加 `** **` 标记，不得增删改任何字符
2. **禁止标记普通词汇**：不要标记"的"、"是"、"方法"、"结果"等通用词
3. **禁止过度标记**：一段话中标记内容不超过30%，保持可读性
4. **保留原有格式**：代码块、链接、图片、表格结构完全保留
5. **避免嵌套粗体**：如果原文已有 `**text**`，不要重复标记
6. **不要在代码块内标记**：除非是代码中的注释文本

## 待处理段落

### 段落位置
{{segment_context}}

### 段落内容
```markdown
{{segment_content}}
```

## 输出要求

直接返回标记后的Markdown内容，**只返回内容本身**，不要有其他说明。
如果内容不需要任何标记，直接返回原文。

## 标记后内容
"""

# Phase 2: 简化版Prompt（用于重试时减少复杂度）
PHASE2_SEGMENT_MARKING_SIMPLE = """为以下Markdown段落添加重点标记（使用 `**粗体**` ）。

文档领域：{{domain}}
主要主题：{{main_topics}}

标记目标：专业术语、关键概念、重要观点

约束：
1. 只添加 `** **` 标记，不修改其他内容
2. 不标记常见虚词
3. 保留代码块、链接、表格格式

段落内容：
```markdown
{{segment_content}}
```

直接返回标记后的内容：
"""

# 验证失败后的修复Prompt
PHASE2_FIX_VALIDATION = """之前对以下内容的标记存在问题。请重新标记，确保严格遵守约束。

文档领域：{{domain}}

原文：
```markdown
{{original_content}}
```

之前的错误标记：
```markdown
{{previous_attempt}}
```

验证错误：{{validation_error}}

请修正后重新标记，只返回正确的标记结果：
"""


def get_prompt(name: str) -> str:
    """获取指定名称的prompt模板"""
    prompts = {
        "phase1_context_extraction": PHASE1_CONTEXT_EXTRACTION,
        "phase2_segment_marking": PHASE2_SEGMENT_MARKING,
        "phase2_segment_marking_simple": PHASE2_SEGMENT_MARKING_SIMPLE,
        "phase2_fix_validation": PHASE2_FIX_VALIDATION,
    }
    return prompts.get(name, "")


def render_prompt(template: str, **kwargs) -> str:
    """
    渲染prompt模板，替换变量

    支持简单的变量替换，例如：
    - {{variable}} -> 直接替换为值
    - {{list}} -> 转换为逗号分隔的字符串
    """
    result = template
    for key, value in kwargs.items():
        placeholder = f"{{{{{key}}}}}"

        # 处理列表类型
        if isinstance(value, list):
            if all(isinstance(item, str) for item in value):
                value_str = "、".join(value)
            else:
                value_str = str(value)
        else:
            value_str = str(value) if value is not None else ""

        result = result.replace(placeholder, value_str)

    return result
