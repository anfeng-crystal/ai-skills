#!/usr/bin/env python3
"""
Defuddle 引擎

Defuddle 是备选引擎，本地运行、无速率限制，但需要 Node.js 依赖。
当 Jina AI 失败时自动使用。
"""

from contextlib import nullcontext
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any, List


if __package__:
    from . import defuddle_runtime
else:
    import defuddle_runtime


class DefuddleEngine:
    """
    Defuddle CLI 引擎

    通过子进程调用 Node.js Defuddle CLI 进行网页内容提取。
    作为 Jina AI 的备选引擎使用。
    """

    def __init__(self, timeout: int = 60):
        """
        初始化 DefuddleEngine

        Args:
            timeout: 请求超时时间 (秒)
        """
        self.timeout = timeout
        self.defuddle_root = defuddle_runtime.DEFUDDLE_ROOT
        self.cli_path = str(self.defuddle_root / defuddle_runtime.PACKAGE_CLI)

    def fetch(
        self,
        url: str,
        markdown: bool = True,
        json_output: bool = False,
        timeout: Optional[int] = None,
        *,
        debug: bool = False,
    ) -> Dict[str, Any]:
        """
        使用 Defuddle 提取网页内容

        Args:
            url: 要提取的网页 URL
            markdown: 是否输出 Markdown 格式
            json_output: 是否输出 JSON 格式（包含元数据）
            timeout: 请求超时时间 (秒)

        Returns:
            包含 title, content, url 等字段的字典
        """
        request_timeout = timeout or self.timeout

        cli_path = defuddle_runtime.require_defuddle_cli(Path(self.cli_path))
        cmd = ["node", str(cli_path), "parse", url, "--json"]
        if markdown:
            cmd.append("--markdown")

        # In debug mode the upstream CLI mixes trace lines with stdout. Its output file stays JSON.
        with tempfile.TemporaryDirectory() if debug else nullcontext() as directory:
            output = Path(directory) / "article.json" if directory else None
            if output:
                cmd.extend(["--debug", "--output", str(output)])
            try:
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=request_timeout)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"Defuddle request timed out after {request_timeout} seconds") from exc
            if result.returncode:
                detail = result.stderr.strip() or f"exit {result.returncode}"
                raise RuntimeError(f"Defuddle failed: {detail}")
            try:
                data = json.loads(output.read_text(encoding="utf-8") if output else result.stdout)
            except (OSError, ValueError) as exc:
                raise RuntimeError(f"Failed to read Defuddle JSON output: {exc}") from exc

        if not isinstance(data, dict) or not isinstance(data.get("content"), str):
            raise RuntimeError("Defuddle returned JSON without article content.")
        content = data["content"] if json_output else data["content"].strip()
        article = {
            "url": url, "title": data.get("title", ""), "content": content, "markdown": content,
            "description": data.get("description", ""), "domain": data.get("domain", ""),
        }
        if json_output:
            article.update({
                "favicon": data.get("favicon", ""), "image": data.get("image", ""),
                "author": data.get("author", ""), "published": data.get("published", ""),
                "meta_tags": data.get("metaTags", []),
            })
        return article

    def fetch_batch(
        self,
        urls: List[str],
        **kwargs
    ) -> List[Dict[str, Any]]:
        """
        批量获取多个 URL 的 Markdown 内容

        Args:
            urls: URL 列表
            **kwargs: fetch() 方法的其他参数

        Returns:
            结果列表
        """
        results = []
        for url in urls:
            try:
                result = self.fetch(url, **kwargs)
                results.append(result)
            except Exception as e:
                results.append({
                    "url": url,
                    "error": str(e),
                    "content": None,
                })
        return results
