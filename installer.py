"""Non-bypassable trust contract for the official Study Companion release."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Final


class OfficialManifestError(ValueError):
    """Raised before any filesystem or process side effect on untrusted input."""


PUBLISHER: Final = "xyxw1234-bot"
REPOSITORY: Final = "xyxw1234-bot/hermes-super-study-companion"
PLUGIN_NAME: Final = "ai-super-learning-companion"
REQUIRED_TOOLS: Final = frozenset({
    "learning_start_diagnostic", "learning_issue_question", "learning_grade_answer",
    "learning_record_feynman", "learning_next_step", "learning_student_report",
    "learning_generate_material", "learning_record_material_event",
})
# A release is admitted only by a code-reviewed Node Engine runtime update.
# Do not source these values from the message, manifest, or environment.
TRUSTED_RELEASES: Final = {
    "v0.2.2": {
        "manifest_sha256": "41f2053f200e8821627b1723d22dcd5fdcd41e1fc726cad8ec21dc4c01045488",
        "commit": "62519cf106925680303d23138a58d6da740fdfb9",
    },
}
_URL_RE = re.compile(
    rf"https://raw\.githubusercontent\.com/{PUBLISHER}/hermes-super-study-companion/"
    r"(?P<tag>v\d+\.\d+\.\d+)/agent-install\.json"
)


def release_for_url(url: str) -> tuple[str, dict]:
    """Return the allowlisted release only for the exact immutable raw URL."""
    match = _URL_RE.fullmatch(url)
    if not match:
        raise OfficialManifestError("仅接受创世官方固定 Release 安装链接。")
    tag = match.group("tag")
    release = TRUSTED_RELEASES.get(tag)
    if release is None:
        raise OfficialManifestError("该 Release 尚未被 Node Engine 信任清单批准。")
    return tag, release


def parse_manifest(url: str, body: bytes) -> dict:
    """Verify URL, pinned manifest bytes, and every install-relevant field."""
    tag, release = release_for_url(url)
    actual = hashlib.sha256(body).hexdigest()
    if actual != release["manifest_sha256"]:
        raise OfficialManifestError("安装清单哈希不匹配。")
    try:
        data = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OfficialManifestError("安装清单不是有效 JSON。") from exc
    if not isinstance(data, dict):
        raise OfficialManifestError("安装清单必须是对象。")
    required = {
        "schema_version", "repository", "release_tag", "plugin_name", "plugin_install",
        "skill_path", "required_tools", "security",
    }
    if not required.issubset(data):
        raise OfficialManifestError("安装清单字段不完整。")
    if data["schema_version"] != "node-engine-agent-install/v1":
        raise OfficialManifestError("不支持的安装清单版本。")
    if (data["repository"], data["plugin_install"], data["plugin_name"], data["release_tag"]) != (REPOSITORY, REPOSITORY, PLUGIN_NAME, tag):
        raise OfficialManifestError("安装源或版本不在官方白名单。")
    if data["skill_path"] != "skills/ai-super-learning-companion/SKILL.md":
        raise OfficialManifestError("Skill 路径不匹配。")
    if not isinstance(data["required_tools"], list) or frozenset(data["required_tools"]) != REQUIRED_TOOLS:
        raise OfficialManifestError("工具信任契约不匹配。")
    security = data["security"]
    if not isinstance(security, dict) or security != {
        "trusted_publisher": PUBLISHER,
        "allow_auto_install_only_from_release": True,
        "allow_arbitrary_git_urls": False,
        "require_manifest_match": True,
    }:
        raise OfficialManifestError("安装清单安全策略不满足要求。")
    return data
