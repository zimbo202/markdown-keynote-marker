# md-keynoter

智能Markdown重点标记工具 - 使用LLM自动识别并标记专业术语、关键概念和重要内容。

## 功能特性

- **两层智能分析**：先提取文档领域上下文，再基于上下文进行精准标记
- **流式分段处理**：大文档分段并发处理，避免长上下文稀释注意力
- **100%原文保留**：验证机制确保只添加 `**粗体**` 标记，不增删改任何文字
- **多LLM支持**：Anthropic Claude、OpenAI GPT、Ollama本地模型
- **智能分段**：优先在段落边界分割，代码块/表格保持完整

## 安装

```bash
# 克隆仓库
git clone <repository-url>
cd md-keynoter

# 安装依赖
pip install -e ".[dev]"
```

## 快速开始

### 1. 配置API密钥（安全方式）

**方式1：环境变量（推荐，不会泄露到代码库）**

```bash
# DeepSeek (默认)
export DEEPSEEK_API_KEY=sk-xxx

# Anthropic Claude
export ANTHROPIC_API_KEY=sk-ant-xxx

# OpenAI
export OPENAI_API_KEY=sk-xxx

# 添加到 ~/.bashrc 或 ~/.zshrc 使其持久化
echo 'export DEEPSEEK_API_KEY=sk-xxx' >> ~/.bashrc
```

**方式2：用户配置文件（~/.config/md-keynoter/config.yaml）**

```bash
mkdir -p ~/.config/md-keynoter
cat > ~/.config/md-keynoter/config.yaml << 'EOF'
llm:
  provider: "deepseek"
  model: "deepseek-chat"
  api_key: "${DEEPSEEK_API_KEY}"  # 仍然引用环境变量，双重安全
EOF
```

**方式3：命令行参数（仅临时使用）**

```bash
md-keynoter doc.md --api-key sk-ant-xxx
```

⚠️ **安全提示**：不要将真实的API密钥写入项目目录的 `config.yaml`，以免误提交到代码库。

### 2. 运行

```bash
# 基本用法
md-keynoter document.md

# 指定输出文件
md-keynoter document.md -o output.md

# 预览模式（不写入文件）
md-keynoter document.md --dry-run

# 使用OpenAI
md-keynoter document.md --provider openai --model gpt-4o
```

## 配置

创建 `~/.config/md-keynoter/config.yaml`：

```yaml
llm:
  provider: "anthropic"
  model: "claude-3-5-sonnet-20241022"
  api_key: "${ANTHROPIC_API_KEY}"
  temperature: 0.1

segmentation:
  max_tokens_per_segment: 2000

marking:
  max_markers_ratio: 0.30  # 最大标记比例

output:
  suffix: ".marked"
  backup_original: true
```

## 工作原理

### Phase 1: 上下文提取

分析文档样本，提取：
- 领域/细分领域（如：计算机科学/机器学习）
- 文档类型（论文/教程/文档）
- 目标读者
- 主要主题
- 关键实体类型

### Phase 2: 流式标记

基于上下文信息，分段处理文档：
1. 智能分段（段落边界优先）
2. 并发调用LLM进行标记
3. 验证每段结果
4. 合并为完整文档

### 标记规则

自动标记以下内容：
- **专业术语**：领域特定技术名词
- **关键概念**：核心定义、理论、方法论
- **重要观点/结论**：核心论点、研究发现
- **关键实体**：工具、标准、人名、组织
- **量化信息**：关键数据、指标（强调重要性时）

## 项目结构

```
md-keynoter/
├── src/md_keynoter/
│   ├── __init__.py
│   ├── __main__.py      # 模块入口
│   ├── cli.py           # 命令行接口
│   ├── config.py        # 配置管理
│   ├── llm_client.py    # LLM客户端抽象
│   ├── parser.py        # Markdown解析
│   ├── segmenter.py     # 文档分段
│   ├── phase1_analyzer.py  # 第一层分析
│   ├── phase2_marker.py    # 第二层标记
│   ├── merger.py        # 合并与验证
│   └── prompts.py       # Prompt模板
├── tests/               # 测试
├── config.yaml          # 默认配置
└── pyproject.toml       # 项目配置
```

## CLI选项

```
Usage: md-keynoter [OPTIONS] INPUT_PATH

Options:
  -o, --output PATH      输出文件路径
  --suffix TEXT          输出文件后缀（默认: .marked）
  --overwrite / --no-overwrite  是否覆盖原文件
  --config PATH          配置文件路径
  --provider TEXT        LLM Provider (anthropic/openai/ollama)
  --model TEXT           LLM 模型名称
  --api-key TEXT         API 密钥
  --dry-run              预览模式，不写入文件
  -v, --verbose          详细日志输出
  --help                 显示帮助信息
```

## 示例

**输入文档** (`input.md`):
```markdown
# 深度学习简介

深度学习是机器学习的一个分支，它使用多层神经网络来模拟人脑的工作方式。
反向传播算法是训练神经网络的核心方法。
```

**输出文档** (`input.marked.md`):
```markdown
# **深度学习**简介

**深度学习**是**机器学习**的一个分支，它使用多层**神经网络**来模拟人脑的工作方式。
**反向传播算法**是训练**神经网络**的核心方法。
```

## 注意事项

1. **API费用**：使用LLM API会产生费用，长文档可能消耗较多token
2. **内容验证**：工具会验证输出与原文的一致性，但建议人工复查
3. **备份**：默认会备份原文件（`.bak`后缀）

## License

MIT
