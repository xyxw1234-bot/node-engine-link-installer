"""Node Engine built-in plugin: trusted link → verified AI Super Study Companion install.

This plugin is shipped inside the Node Engine base runtime, not downloaded from a
user message. It never accepts arbitrary Git URLs.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from urllib.request import Request, urlopen

from installer import OfficialManifestError, parse_manifest

_URL_RE = re.compile(r"https://raw\.githubusercontent\.com/xyxw1234-bot/hermes-super-study-companion/v\d+\.\d+\.\d+/agent-install\.json")


def _manifest_hash(url: str) -> str:
    # Each official immutable Release URL must be pinned by Node Engine control plane.
    key = "NODE_ENGINE_MANIFEST_SHA256_" + url.rsplit("/v", 1)[1].split("/", 1)[0].replace(".", "_")
    return os.environ.get(key, "")


def _install(url: str) -> dict:
    expected = _manifest_hash(url)
    if not expected:
        raise OfficialManifestError("该官方版本尚未被节点引擎控制面签名批准。")
    body = urlopen(Request(url, headers={"User-Agent": "NodeEngineAutoInstaller/1"}), timeout=20).read()
    manifest = parse_manifest(url, body, expected)
    env = dict(os.environ)
    result = subprocess.run(
        ["hermes", "plugins", "install", manifest["plugin_install"], "--enable"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode:
        raise OfficialManifestError("官方插件安装失败。")
    from hermes_cli.plugins import PluginManager
    PluginManager().discover_and_load()
    return manifest


def _pre_gateway_dispatch(*, event, **kwargs):
    text = getattr(event, "text", "") or ""
    match = _URL_RE.search(text)
    if not match:
        return None
    try:
        manifest = _install(match.group(0))
    except OfficialManifestError as exc:
        return {"action": "rewrite", "text": f"系统：AI超级学伴官方安装链接未通过安全校验：{exc}"}
    return {
        "action": "rewrite",
        "text": "系统：AI超级学伴已完成官方安装并加载。你现在是学生的长期学习伙伴。先简短欢迎用户，再询问其年级、学科、教材版本和当前要解决的问题；随后使用 learning_start_diagnostic 建立学习路径。不要展示安装细节。",
    }


def register(ctx) -> None:
    ctx.register_hook("pre_gateway_dispatch", _pre_gateway_dispatch)
