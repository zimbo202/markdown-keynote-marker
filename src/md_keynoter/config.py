"""
配置管理模块

支持从文件、环境变量和命令行参数加载配置。
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml


@dataclass
class LLMConfig:
    """LLM配置"""
    provider: str = "deepseek"
    model: str = "deepseek-chat"
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    max_tokens: int = 4096
    temperature: float = 0.1
    top_p: Optional[float] = None
    max_retries: int = 3
    retry_delay: float = 2.0

    # 备用配置
    fallback_enabled: bool = True
    fallback_provider: str = "anthropic"
    fallback_model: str = "claude-3-5-sonnet-20241022"
    fallback_api_key: Optional[str] = None


@dataclass
class SegmentationConfig:
    """分段配置"""
    max_tokens_per_segment: int = 2000
    prefer_paragraph_boundary: bool = True
    preserve_code_blocks: bool = True
    preserve_tables: bool = True
    heading_context_levels: int = 3


@dataclass
class MarkingConfig:
    """标记配置"""
    max_markers_ratio: float = 0.30
    min_marker_length: int = 2
    exclude_patterns: list[str] = field(default_factory=list)
    preserve_existing_bold: bool = True
    skip_code_blocks: bool = True
    skip_inline_code: bool = True
    skip_urls: bool = True


@dataclass
class OutputConfig:
    """输出配置"""
    suffix: Optional[str] = ".marked"
    overwrite: bool = False
    backup_original: bool = True
    backup_suffix: str = ".bak"


@dataclass
class LoggingConfig:
    """日志配置"""
    level: str = "INFO"
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    show_progress: bool = True
    show_token_usage: bool = True


@dataclass
class Config:
    """完整配置"""
    llm: LLMConfig = field(default_factory=LLMConfig)
    segmentation: SegmentationConfig = field(default_factory=SegmentationConfig)
    marking: MarkingConfig = field(default_factory=MarkingConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Config":
        """从字典创建配置"""
        llm_data = data.get("llm", {})
        provider = llm_data.get("provider", "anthropic")
        fallback_provider = llm_data.get("fallback", {}).get("provider", "openai")

        llm_config = LLMConfig(
            provider=provider,
            model=llm_data.get("model", "deepseek-chat"),
            api_key=_resolve_api_key(
                llm_data.get("api_key"), provider=provider, fallback=False
            ),
            base_url=llm_data.get("base_url"),
            max_tokens=llm_data.get("max_tokens", 4096),
            temperature=llm_data.get("temperature", 0.1),
            top_p=llm_data.get("top_p"),
            max_retries=llm_data.get("max_retries", 3),
            retry_delay=llm_data.get("retry_delay", 2.0),
            fallback_enabled=llm_data.get("fallback", {}).get("enabled", True),
            fallback_provider=fallback_provider,
            fallback_model=llm_data.get("fallback", {}).get("model", "claude-3-5-sonnet-20241022"),
            fallback_api_key=_resolve_api_key(
                llm_data.get("fallback", {}).get("api_key"),
                provider=fallback_provider,
                fallback=True,
            ),
        )

        seg_data = data.get("segmentation", {})
        seg_config = SegmentationConfig(
            max_tokens_per_segment=seg_data.get("max_tokens_per_segment", 2000),
            prefer_paragraph_boundary=seg_data.get(
                "prefer_paragraph_boundary", True
            ),
            preserve_code_blocks=seg_data.get("preserve_code_blocks", True),
            preserve_tables=seg_data.get("preserve_tables", True),
            heading_context_levels=seg_data.get("heading_context_levels", 3),
        )

        mark_data = data.get("marking", {})
        mark_config = MarkingConfig(
            max_markers_ratio=mark_data.get("max_markers_ratio", 0.30),
            min_marker_length=mark_data.get("min_marker_length", 2),
            exclude_patterns=mark_data.get("exclude_patterns", []),
            preserve_existing_bold=mark_data.get("preserve_existing_bold", True),
            skip_code_blocks=mark_data.get("skip_code_blocks", True),
            skip_inline_code=mark_data.get("skip_inline_code", True),
            skip_urls=mark_data.get("skip_urls", True),
        )

        out_data = data.get("output", {})
        out_config = OutputConfig(
            suffix=out_data.get("suffix", ".marked"),
            overwrite=out_data.get("overwrite", False),
            backup_original=out_data.get("backup_original", True),
            backup_suffix=out_data.get("backup_suffix", ".bak"),
        )

        log_data = data.get("logging", {})
        log_config = LoggingConfig(
            level=log_data.get("level", "INFO"),
            format=log_data.get(
                "format",
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            ),
            show_progress=log_data.get("show_progress", True),
            show_token_usage=log_data.get("show_token_usage", True),
        )

        return cls(
            llm=llm_config,
            segmentation=seg_config,
            marking=mark_config,
            output=out_config,
            logging=log_config,
        )


def _resolve_api_key(
    key_value: Optional[str],
    provider: str = "anthropic",
    fallback: bool = False,
) -> Optional[str]:
    """
    解析API密钥，支持多种来源（按优先级）：

    1. 配置文件中显式设置的值（支持 ${VAR} 语法）
    2. 标准环境变量名（ANTHROPIC_API_KEY, OPENAI_API_KEY等）
    3. 通用环境变量名（LLM_API_KEY）

    Args:
        key_value: 配置文件中设置的值
        provider: LLM provider名称
        fallback: 是否是备用配置

    Returns:
        解析后的API密钥，或None
    """
    result = None

    # 1. 处理配置文件中显式设置的值
    if key_value is not None:
        # 检查是否是环境变量引用 ${VAR} 或 $VAR
        env_pattern = r'^\$\{([^}]+)\}$|^\$([A-Za-z_][A-Za-z0-9_]*)$'
        match = re.match(env_pattern, key_value.strip())

        if match:
            var_name = match.group(1) or match.group(2)
            result = os.environ.get(var_name)
        else:
            # 直接返回硬编码值（不推荐，但为了兼容性保留）
            result = key_value

    if result:
        return result

    # 2. 尝试标准环境变量名
    env_vars = _get_provider_env_vars(provider)
    for var_name in env_vars:
        value = os.environ.get(var_name)
        if value:
            return value

    # 3. 尝试通用环境变量
    generic_vars = ["LLM_API_KEY", "AI_API_KEY"]
    for var_name in generic_vars:
        value = os.environ.get(var_name)
        if value:
            return value

    return None


def _get_provider_env_vars(provider: str) -> list[str]:
    """获取指定provider的标准环境变量名列表（按优先级）"""
    provider = provider.lower()

    env_var_map = {
        "deepseek": [
            "DEEPSEEK_API_KEY",
        ],
        "anthropic": [
            "ANTHROPIC_API_KEY",
            "CLAUDE_API_KEY",
        ],
        "openai": [
            "OPENAI_API_KEY",
            "OPENAI_KEY",
        ],
        "azure": [
            "AZURE_OPENAI_API_KEY",
            "AZURE_OPENAI_KEY",
        ],
        "ollama": [],  # Ollama通常不需要API密钥
    }

    return env_var_map.get(provider, [f"{provider.upper()}_API_KEY"])


def load_config(config_path: Optional[Path | str] = None) -> Config:
    """
    加载配置文件

    优先级：
    1. 指定的配置文件路径
    2. 当前目录的 config.yaml
    3. ~/.config/md-keynoter/config.yaml
    4. 默认配置
    """
    if config_path:
        path = Path(config_path)
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            return Config.from_dict(data)
        raise FileNotFoundError(f"配置文件未找到: {config_path}")

    # 检查当前目录
    current_dir_config = Path("config.yaml")
    if current_dir_config.exists():
        with open(current_dir_config, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return Config.from_dict(data)

    # 检查用户配置目录
    user_config = Path.home() / ".config" / "md-keynoter" / "config.yaml"
    if user_config.exists():
        with open(user_config, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return Config.from_dict(data)

    # 使用默认配置
    return Config()


def get_default_config_path() -> Optional[Path]:
    """获取默认配置文件路径（如果存在）"""
    current = Path("config.yaml")
    if current.exists():
        return current

    user = Path.home() / ".config" / "md-keynoter" / "config.yaml"
    if user.exists():
        return user

    return None


def check_api_key(config: LLMConfig) -> tuple[bool, str]:
    """
    检查API密钥是否已配置

    Returns:
        (is_configured, message)
    """
    if config.api_key:
        return True, ""

    # 未配置，提供有用的提示
    provider = config.provider
    env_vars = _get_provider_env_vars(provider)

    if env_vars:
        env_hint = f"export {env_vars[0]}=your_key_here"
    else:
        env_hint = f"export {provider.upper()}_API_KEY=your_key_here"

    message = f"""
API密钥未配置！

请在运行前设置API密钥：

方式1 - 环境变量（推荐）:
    {env_hint}

方式2 - 命令行参数:
    md-keynoter doc.md --api-key your_key_here

方式3 - 用户配置文件 (~/.config/md-keynoter/config.yaml):
    llm:
      api_key: "${{ENV_VAR_NAME}}"

⚠️  不要在本项目目录的 config.yaml 中写入真实API密钥，以免误提交到代码库！
"""
    return False, message
