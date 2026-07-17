"""Trust contract for Node Engine automatic agent-install links."""
from __future__ import annotations

import hashlib
import json
import re


class OfficialManifestError(ValueError):
    pass


_RE = re.compile(
    r"^https://raw\.githubusercontent\.com/xyxw1234-bot/"
    r"hermes-super-study-companion/v(?P<version>\d+\.\d+\.\d+)/agent-install\.json$"
)
_EXPECTED_REPO = "xyxw1234-bot/hermes-super-study-companion"
_EXPECTED_PLUGIN = "ai-super-learning-companion"


def parse_manifest(url: str, body: bytes, expected_sha256: str) -> dict:
    match = _RE.fullmatch(url)
    if not match:
        raise OfficialManifestError("仅接受创世官方固定 Release 安装清单。")
    actual = hashlib.sha256(body).hexdigest()
    if actual != expected_sha256:
        raise OfficialManifestError("安装清单哈希不匹配。")
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise OfficialManifestError("安装清单不是有效 JSON。") from exc
    required = {"schema_version", "repository", "release_tag", "plugin_name", "plugin_install", "required_tools", "security"}
    if not required <= data.keys():
        raise OfficialManifestError("安装清单字段不完整。")
    if data["schema_version"] != "node-engine-agent-install/v1":
        raise OfficialManifestError("不支持的安装清单版本。")
    if data["repository"] != _EXPECTED_REPO or data["plugin_install"] != _EXPECTED_REPO:
        raise OfficialManifestError("安装源不在官方白名单。")
    if data["plugin_name"] != _EXPECTED_PLUGIN:
        raise OfficialManifestError("插件标识不匹配。")
    if data["release_tag"] != f"v{match.group('version')}":
        raise OfficialManifestError("链接版本与清单版本不匹配。")
    security = data["security"]
    if security.get("trusted_publisher") != "xyxw1234-bot" or not security.get("allow_auto_install_only_from_release"):
        raise OfficialManifestError("安装清单安全策略不满足要求。")
    return data
