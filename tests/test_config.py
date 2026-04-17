"""
配置模块测试

重点测试API密钥安全读取逻辑
"""

import os
from unittest import mock

import pytest

from md_keynoter.config import (
    Config,
    LLMConfig,
    _get_provider_env_vars,
    _resolve_api_key,
    check_api_key,
)


class TestResolveApiKey:
    """测试API密钥解析"""

    def test_direct_value(self):
        """测试直接返回值"""
        result = _resolve_api_key("direct_key", provider="anthropic")
        assert result == "direct_key"

    def test_env_var_braces(self):
        """测试 ${VAR} 语法"""
        with mock.patch.dict(os.environ, {"TEST_KEY": "test_value"}):
            result = _resolve_api_key("${TEST_KEY}", provider="anthropic")
            assert result == "test_value"

    def test_env_var_no_braces(self):
        """测试 $VAR 语法"""
        with mock.patch.dict(os.environ, {"TEST_KEY": "test_value"}):
            result = _resolve_api_key("$TEST_KEY", provider="anthropic")
            assert result == "test_value"

    def test_auto_detect_from_env(self):
        """测试自动从标准环境变量检测"""
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "anthropic_key"}):
            result = _resolve_api_key(None, provider="anthropic")
            assert result == "anthropic_key"

    def test_auto_detect_openai(self):
        """测试OpenAI环境变量检测"""
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "openai_key"}):
            result = _resolve_api_key(None, provider="openai")
            assert result == "openai_key"

    def test_config_priority_over_env(self):
        """测试配置值优先于环境变量"""
        with mock.patch.dict(
            os.environ, {"ANTHROPIC_API_KEY": "env_key", "TEST_KEY": "config_key"}
        ):
            result = _resolve_api_key("${TEST_KEY}", provider="anthropic")
            assert result == "config_key"

    def test_fallback_to_llm_api_key(self):
        """测试回退到通用LLM_API_KEY"""
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "generic_key"}):
            result = _resolve_api_key(None, provider="unknown")
            assert result == "generic_key"

    def test_no_key_returns_none(self):
        """测试无密钥时返回None"""
        # 确保没有相关环境变量
        env_vars = [
            "ANTHROPIC_API_KEY",
            "CLAUDE_API_KEY",
            "LLM_API_KEY",
            "AI_API_KEY",
        ]
        clean_env = {k: "" for k in env_vars}

        with mock.patch.dict(os.environ, clean_env, clear=True):
            result = _resolve_api_key(None, provider="anthropic")
            assert result is None


class TestGetProviderEnvVars:
    """测试获取Provider环境变量列表"""

    def test_anthropic_vars(self):
        """测试Anthropic环境变量"""
        vars = _get_provider_env_vars("anthropic")
        assert "ANTHROPIC_API_KEY" in vars
        assert "CLAUDE_API_KEY" in vars

    def test_openai_vars(self):
        """测试OpenAI环境变量"""
        vars = _get_provider_env_vars("openai")
        assert "OPENAI_API_KEY" in vars
        assert "OPENAI_KEY" in vars

    def test_azure_vars(self):
        """测试Azure环境变量"""
        vars = _get_provider_env_vars("azure")
        assert "AZURE_OPENAI_API_KEY" in vars

    def test_unknown_provider(self):
        """测试未知provider返回通用格式"""
        vars = _get_provider_env_vars("custom")
        assert "CUSTOM_API_KEY" in vars


class TestCheckApiKey:
    """测试API密钥检查"""

    def test_configured_returns_true(self):
        """测试已配置时返回True"""
        config = LLMConfig(api_key="test_key")
        is_configured, message = check_api_key(config)
        assert is_configured is True
        assert message == ""

    def test_not_configured_returns_false(self):
        """测试未配置时返回False和提示信息"""
        config = LLMConfig(provider="anthropic", api_key=None)
        is_configured, message = check_api_key(config)
        assert is_configured is False
        assert "ANTHROPIC_API_KEY" in message
        assert "环境变量" in message

    def test_not_configured_openai(self):
        """测试OpenAI未配置提示"""
        config = LLMConfig(provider="openai", api_key=None)
        is_configured, message = check_api_key(config)
        assert is_configured is False
        assert "OPENAI_API_KEY" in message


class TestConfigFromDict:
    """测试从字典创建配置"""

    def test_basic_config(self):
        """测试基本配置"""
        data = {
            "llm": {
                "provider": "openai",
                "model": "gpt-4o",
                "temperature": 0.5,
            }
        }
        config = Config.from_dict(data)
        assert config.llm.provider == "openai"
        assert config.llm.model == "gpt-4o"
        assert config.llm.temperature == 0.5

    def test_api_key_from_env_in_config(self):
        """测试配置中使用环境变量引用"""
        with mock.patch.dict(os.environ, {"MY_API_KEY": "secret123"}):
            data = {"llm": {"api_key": "${MY_API_KEY}"}}
            config = Config.from_dict(data)
            assert config.llm.api_key == "secret123"

    def test_fallback_config(self):
        """测试备用配置"""
        with mock.patch.dict(os.environ, {"FALLBACK_KEY": "fallback_secret"}):
            data = {
                "llm": {
                    "fallback": {
                        "enabled": True,
                        "provider": "openai",
                        "api_key": "${FALLBACK_KEY}",
                    }
                }
            }
            config = Config.from_dict(data)
            assert config.llm.fallback_enabled is True
            assert config.llm.fallback_provider == "openai"
            assert config.llm.fallback_api_key == "fallback_secret"
