#!/usr/bin/env python3
"""
Defuddle CLI 包装器 - 调用 Node.js Defuddle 进行网页内容提取

Defuddle 是一个免费、开源的网页内容提取库，可以：
- 提取网页主要内容，移除导航、广告、侧边栏等干扰元素
- 提取元数据（标题、作者、发布时间等）
- 转换为 Markdown 格式
- 无 API 限制，完全本地运行

GitHub: https://github.com/kepano/defuddle
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict

if "." in (__package__ or ""):
    from ..defuddle_engine import DefuddleEngine
else:
    # Also support direct execution and importing defuddle from the engines directory.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from defuddle_engine import DefuddleEngine


class DefuddleClient(DefuddleEngine):
    """Standalone API (the fourth positional argument is debug)."""

    def fetch(
        self, url: str, markdown: bool = True, json_output: bool = False, debug: bool = False
    ) -> Dict[str, Any]:
        return super().fetch(url, markdown, json_output, debug=debug)


def url_to_markdown(
    url: str,
    timeout: int = 60,
    with_metadata: bool = False,
    debug: bool = False,
) -> Dict[str, Any]:
    """
    便捷函数：使用 Defuddle 将 URL 转换为 Markdown

    Args:
        url: 要提取的网页 URL
        timeout: 请求超时时间 (秒)
        with_metadata: 是否返回元数据
        debug: 是否启用调试模式

    Returns:
        包含 title, content, url 等字段的字典
    """
    client = DefuddleClient(timeout=timeout)
    return client.fetch(
        url=url,
        markdown=True,
        json_output=with_metadata,
        debug=debug,
    )


def main():
    """CLI entry point for testing."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Defuddle URL to Markdown - 免费无限制的网页内容提取"
    )
    parser.add_argument("url", help="要转换的 URL")
    parser.add_argument(
        "--json",
        action="store_true",
        help="JSON 格式输出（包含元数据）"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=60,
        help="请求超时时间 (秒)"
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="启用调试模式"
    )

    args = parser.parse_args()

    try:
        result = url_to_markdown(
            url=args.url,
            timeout=args.timeout,
            with_metadata=args.json,
            debug=args.debug,
        )

        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            if result.get("title"):
                print(f"# {result['title']}")
                print()
            print(result.get("content", ""))

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
