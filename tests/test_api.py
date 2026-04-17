#!/usr/bin/env python3
"""
API连通性测试脚本

功能：测试LLM API是否可以正常连接和调用

用法:
    python test_api.py                    # 使用默认配置
    python test_api.py --provider openai  # 指定provider
    python test_api.py --api-key sk-xxx   # 直接指定API密钥
"""

import argparse
import asyncio
import sys
from pathlib import Path

# 添加src到路径（当前文件在tests/目录下，src在父目录）
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from md_keynoter.config import Config, check_api_key, load_config
from md_keynoter.llm_client import LLMClient


async def test_api(config: Config) -> bool:
    """测试API连通性"""
    client = LLMClient(config.llm)

    # 简单的测试prompt
    test_prompt = "Hello, please reply with 'OK' only."

    try:
        response = await client.complete(test_prompt)
        print(f"✓ API调用成功")
        print(f"  Model: {response.model}")
        print(f"  Response: {response.content[:50]}...")
        print(f"  Tokens: {response.total_tokens}")
        return True
    except Exception as e:
        print(f"✗ API调用失败: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="测试LLM API连通性",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
    python test_api.py
    python test_api.py --provider openai --model gpt-4o-mini
    python test_api.py --api-key sk-xxx
        """,
    )
    parser.add_argument("--config", type=Path, help="配置文件路径")
    parser.add_argument("--provider", help="LLM Provider (anthropic/openai/ollama)")
    parser.add_argument("--model", help="模型名称")
    parser.add_argument("--api-key", help="API密钥")
    parser.add_argument("--base-url", help="自定义API端点")

    args = parser.parse_args()

    # 加载配置
    try:
        config = load_config(args.config)
    except FileNotFoundError as e:
        print(f"✗ 配置文件错误: {e}")
        sys.exit(1)

    # 命令行参数覆盖配置
    if args.provider:
        config.llm.provider = args.provider
    if args.model:
        config.llm.model = args.model
    if args.api_key:
        config.llm.api_key = args.api_key
    if args.base_url:
        config.llm.base_url = args.base_url

    # 检查API密钥
    is_configured, message = check_api_key(config.llm)
    if not is_configured:
        print(message)
        sys.exit(1)

    # 显示配置信息
    print(f"Provider: {config.llm.provider}")
    print(f"Model: {config.llm.model}")
    print(f"API Key: {'*' * 10}{config.llm.api_key[-4:] if config.llm.api_key else 'None'}")
    print("-" * 40)

    # 运行测试
    success = asyncio.run(test_api(config))
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
