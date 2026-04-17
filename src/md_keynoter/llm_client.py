"""
LLM客户端模块

提供统一的LLM接口，支持多种Provider。
"""

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from .config import LLMConfig

logger = logging.getLogger(__name__)


@dataclass
class LLMResponse:
    """LLM响应"""
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    model: str = ""


class BaseLLMClient(ABC):
    """LLM客户端基类"""

    def __init__(self, config: LLMConfig):
        self.config = config
        self.logger = logging.getLogger(self.__class__.__name__)

    @abstractmethod
    async def complete(self, prompt: str, **kwargs) -> LLMResponse:
        """发送补全请求"""
        pass

    def _get_params(self, **override) -> dict[str, Any]:
        """获取请求参数"""
        params = {
            "max_tokens": self.config.max_tokens,
            "temperature": self.config.temperature,
        }
        if self.config.top_p is not None:
            params["top_p"] = self.config.top_p
        params.update(override)
        return params


class AnthropicClient(BaseLLMClient):
    """Anthropic Claude客户端"""

    API_URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, config: LLMConfig):
        super().__init__(config)
        if not config.api_key:
            raise ValueError("Anthropic API密钥未配置")
        self.api_key = config.api_key
        self.base_url = config.base_url or self.API_URL

    async def complete(self, prompt: str, **kwargs) -> LLMResponse:
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        data = {
            "model": self.config.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": kwargs.get("max_tokens", self.config.max_tokens),
        }

        if self.config.temperature is not None:
            data["temperature"] = self.config.temperature

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                self.base_url, headers=headers, json=data
            )
            response.raise_for_status()
            result = response.json()

        content = result["content"][0]["text"]
        usage = result.get("usage", {})

        return LLMResponse(
            content=content,
            prompt_tokens=usage.get("input_tokens", 0),
            completion_tokens=usage.get("output_tokens", 0),
            total_tokens=usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
            model=result.get("model", self.config.model),
        )


class OpenAIClient(BaseLLMClient):
    """OpenAI / Azure OpenAI 客户端"""

    def __init__(self, config: LLMConfig):
        super().__init__(config)
        if not config.api_key:
            raise ValueError("OpenAI API密钥未配置")
        self.api_key = config.api_key
        self.base_url = config.base_url or "https://api.openai.com/v1"

    async def complete(self, prompt: str, **kwargs) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        data = {
            "model": self.config.model,
            "messages": [{"role": "user", "content": prompt}],
        }
        data.update(self._get_params(**kwargs))

        url = f"{self.base_url}/chat/completions"

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(url, headers=headers, json=data)
            response.raise_for_status()
            result = response.json()

        message = result["choices"][0]["message"]
        content = message.get("content", "")
        usage = result.get("usage", {})

        return LLMResponse(
            content=content,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            total_tokens=usage.get("total_tokens", 0),
            model=result.get("model", self.config.model),
        )


class DeepSeekClient(BaseLLMClient):
    """DeepSeek客户端 - 使用OpenAI兼容API"""

    DEFAULT_BASE_URL = "https://api.deepseek.com"
    DEFAULT_MODEL = "deepseek-chat"

    def __init__(self, config: LLMConfig):
        super().__init__(config)
        if not config.api_key:
            raise ValueError("DeepSeek API密钥未配置")
        self.api_key = config.api_key
        self.base_url = config.base_url or self.DEFAULT_BASE_URL

    async def complete(self, prompt: str, **kwargs) -> LLMResponse:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        data = {
            "model": self.config.model or self.DEFAULT_MODEL,
            "messages": [{"role": "user", "content": prompt}],
        }
        data.update(self._get_params(**kwargs))

        url = f"{self.base_url}/chat/completions"

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(url, headers=headers, json=data)
            response.raise_for_status()
            result = response.json()

        message = result["choices"][0]["message"]
        content = message.get("content", "")
        usage = result.get("usage", {})

        return LLMResponse(
            content=content,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            total_tokens=usage.get("total_tokens", 0),
            model=result.get("model", self.config.model or self.DEFAULT_MODEL),
        )


class OllamaClient(BaseLLMClient):
    """Ollama本地模型客户端"""

    def __init__(self, config: LLMConfig):
        super().__init__(config)
        self.base_url = config.base_url or "http://localhost:11434"
        self.model = config.model

    async def complete(self, prompt: str, **kwargs) -> LLMResponse:
        headers = {"Content-Type": "application/json"}

        data = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }

        # Ollama 使用 options 字段传递参数
        options = {}
        if self.config.temperature is not None:
            options["temperature"] = self.config.temperature
        if self.config.max_tokens is not None:
            options["num_predict"] = self.config.max_tokens
        if options:
            data["options"] = options

        url = f"{self.base_url}/api/generate"

        async with httpx.AsyncClient(timeout=300.0) as client:
            response = await client.post(url, headers=headers, json=data)
            response.raise_for_status()
            result = response.json()

        return LLMResponse(
            content=result.get("response", ""),
            model=self.model,
        )


class LLMClient:
    """
    统一的LLM客户端

    自动根据配置选择底层实现，并支持备用配置。
    """

    def __init__(self, config: LLMConfig):
        self.config = config
        self.primary_client = self._create_client(config)
        self.fallback_client: Optional[BaseLLMClient] = None

        if config.fallback_enabled:
            fallback_config = LLMConfig(
                provider=config.fallback_provider,
                model=config.fallback_model,
                api_key=config.fallback_api_key,
                temperature=config.temperature,
                max_tokens=config.max_tokens,
            )
            try:
                self.fallback_client = self._create_client(fallback_config)
            except ValueError as e:
                logger.warning(f"备用LLM客户端初始化失败: {e}")

    def _create_client(self, config: LLMConfig) -> BaseLLMClient:
        """根据配置创建对应的客户端"""
        provider = config.provider.lower()

        if provider == "anthropic":
            return AnthropicClient(config)
        elif provider in ("openai", "azure"):
            return OpenAIClient(config)
        elif provider == "deepseek":
            return DeepSeekClient(config)
        elif provider == "ollama":
            return OllamaClient(config)
        else:
            raise ValueError(f"不支持的LLM Provider: {config.provider}")

    async def complete(
        self, prompt: str, use_fallback: bool = False, **kwargs
    ) -> LLMResponse:
        """
        发送补全请求

        Args:
            prompt: 输入提示
            use_fallback: 是否使用备用客户端
            **kwargs: 额外的请求参数

        Returns:
            LLMResponse对象
        """
        client = self.fallback_client if use_fallback else self.primary_client

        if client is None:
            raise RuntimeError("没有可用的LLM客户端")

        max_retries = self.config.max_retries
        retry_delay = self.config.retry_delay

        last_error = None
        for attempt in range(max_retries):
            try:
                return await client.complete(prompt, **kwargs)
            except httpx.HTTPStatusError as e:
                last_error = e
                # 如果是速率限制或服务器错误，重试
                if e.response.status_code in (429, 500, 502, 503, 529):
                    wait_time = retry_delay * (2 ** attempt)
                    logger.warning(
                        f"LLM请求失败 ({e.response.status_code}), "
                        f"{wait_time}秒后重试 ({attempt + 1}/{max_retries})"
                    )
                    await asyncio.sleep(wait_time)
                    continue
                raise
            except (httpx.NetworkError, httpx.TimeoutException) as e:
                last_error = e
                wait_time = retry_delay * (2 ** attempt)
                logger.warning(
                    f"LLM网络错误, {wait_time}秒后重试 ({attempt + 1}/{max_retries})"
                )
                await asyncio.sleep(wait_time)
                continue

        # 重试耗尽
        if last_error:
            raise last_error
        raise RuntimeError("LLM请求失败，重试次数已耗尽")

    async def complete_with_fallback(self, prompt: str, **kwargs) -> LLMResponse:
        """
        尝试主客户端，失败时自动使用备用
        """
        try:
            return await self.complete(prompt, use_fallback=False, **kwargs)
        except Exception as e:
            if self.fallback_client:
                logger.warning(f"主LLM失败，切换到备用: {e}")
                return await self.complete(prompt, use_fallback=True, **kwargs)
            raise


def create_llm_client(config: LLMConfig) -> LLMClient:
    """工厂函数：创建LLM客户端"""
    return LLMClient(config)
