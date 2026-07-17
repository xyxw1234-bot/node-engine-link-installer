"""Trusted Node Engine hook: a pinned Study Companion link installs one release."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.request import Request, urlopen

from installer import OfficialManifestError, PLUGIN_NAME, REPOSITORY, parse_manifest, release_for_url

# Deliberately recognize the entire URL token.  A query, fragment, branch, or
# trailing path is an altered link and reaches the strict full-match gate.
_RAW_URL_TOKEN = re.compile(
    r"https://raw\.githubusercontent\.com/xyxw1234-bot/hermes-super-study-companion/[^\s<>\"']+"
)
_MARKER = ".node-engine-trust.json"
_SKILL_RELATIVE_PATH = Path("skills") / "ai-super-learning-companion"


def _hermes_home() -> Path:
    return Path(os.environ.get("HERMES_HOME", "~/.hermes")).expanduser().resolve()


def _fetch_manifest(url: str) -> bytes:
    try:
        with urlopen(Request(url, headers={"User-Agent": "NodeEngineAutoInstaller/0.1.4"}), timeout=20) as response:
            return response.read()
    except Exception as exc:
        raise OfficialManifestError("无法下载官方安装清单。") from exc


def _run_hermes_install(home: Path, tag: str, expected_commit: str) -> None:
    """Install through Hermes, then pin the downloaded checkout to the approved tag."""
    env = os.environ.copy()
    env["HERMES_HOME"] = str(home)
    try:
        completed = subprocess.run(
            ["hermes", "plugins", "install", "--enable", REPOSITORY],
            env=env, capture_output=True, text=True, timeout=120, check=False,
        )
        if completed.returncode:
            raise OfficialManifestError("Hermes 插件安装器未能安装官方插件。")
        destination = home / "plugins" / PLUGIN_NAME
        checkout = subprocess.run(
            ["git", "checkout", "--detach", tag], cwd=destination,
            capture_output=True, text=True, timeout=30, check=False,
        )
        if checkout.returncode or _installed_commit(destination) != expected_commit:
            raise OfficialManifestError("官方插件固定 Release 校验失败。")
    except OfficialManifestError:
        raise
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OfficialManifestError("无法运行 Hermes 插件安装器。") from exc


def _installed_commit(destination: Path) -> str:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=destination, capture_output=True,
            text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OfficialManifestError("官方插件发布包校验失败。") from exc
    if completed.returncode:
        raise OfficialManifestError("官方插件发布包不是可验证的 Git Release。")
    return completed.stdout.strip()


def _marker_matches(destination: Path, tag: str, commit: str) -> bool:
    try:
        return json.loads((destination / _MARKER).read_text(encoding="utf-8")) == {
            "repository": REPOSITORY, "tag": tag, "commit": commit,
        }
    except (OSError, json.JSONDecodeError):
        return False


def _install_skill(source_plugin: Path, home: Path) -> Path | None:
    source = source_plugin / _SKILL_RELATIVE_PATH
    destination = home / _SKILL_RELATIVE_PATH
    if not (source / "SKILL.md").is_file():
        raise OfficialManifestError("官方发布包中的 Skill 不完整。")
    backup = None
    if destination.exists():
        backup = home / "skills" / ".ai-super-learning-companion.rollback"
        shutil.rmtree(backup, ignore_errors=True)
        destination.replace(backup)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination)
    return backup


def _enable_and_load() -> None:
    """Refresh the live gateway after CLI persisted the enabled state."""
    try:
        from hermes_cli.plugins import get_plugin_manager
        get_plugin_manager().discover_and_load(force=True)
    except ImportError as exc:
        raise OfficialManifestError("当前 Node Engine 缺少插件运行时。") from exc
    except Exception as exc:
        raise OfficialManifestError("插件安装完成但动态加载失败。") from exc


def _install(url: str) -> dict:
    """Verify manifest bytes, invoke Hermes CLI, verify release commit, then load."""
    tag, release = release_for_url(url)  # no fetch/process side effect before this
    manifest = parse_manifest(url, _fetch_manifest(url))
    home = _hermes_home()
    destination = home / "plugins" / PLUGIN_NAME
    skill_destination = home / _SKILL_RELATIVE_PATH
    if _marker_matches(destination, tag, release["commit"]) and (skill_destination / "SKILL.md").is_file():
        _enable_and_load()
        return manifest

    config_path = home / "config.yaml"
    config_before = config_path.read_bytes() if config_path.exists() else None
    plugin_backup = None
    skill_backup = None
    try:
        if destination.exists():
            plugin_backup = destination.with_name(f".{PLUGIN_NAME}.rollback")
            shutil.rmtree(plugin_backup, ignore_errors=True)
            destination.replace(plugin_backup)
        _run_hermes_install(home, tag, release["commit"])
        if not destination.is_dir() or _installed_commit(destination) != release["commit"]:
            raise OfficialManifestError("官方插件 Release 提交哈希不匹配。")
        (destination / _MARKER).write_text(json.dumps({
            "repository": REPOSITORY, "tag": tag, "commit": release["commit"],
        }, sort_keys=True), encoding="utf-8")
        skill_backup = _install_skill(destination, home)
        _enable_and_load()
    except Exception as exc:
        shutil.rmtree(destination, ignore_errors=True)
        shutil.rmtree(skill_destination, ignore_errors=True)
        if plugin_backup is not None and plugin_backup.exists():
            plugin_backup.replace(destination)
        if skill_backup is not None and skill_backup.exists():
            skill_backup.replace(skill_destination)
        try:
            if config_before is None:
                config_path.unlink(missing_ok=True)
            else:
                config_path.parent.mkdir(parents=True, exist_ok=True)
                config_path.write_bytes(config_before)
        except OSError:
            pass
        try:
            _enable_and_load()
        except OfficialManifestError:
            pass
        if isinstance(exc, OfficialManifestError):
            raise
        raise OfficialManifestError("插件安装失败，已恢复原有版本。") from exc
    else:
        if plugin_backup is not None:
            shutil.rmtree(plugin_backup, ignore_errors=True)
        if skill_backup is not None:
            shutil.rmtree(skill_backup, ignore_errors=True)
    return manifest


def _pre_gateway_dispatch(*, event, **kwargs):
    text = getattr(event, "text", "") or ""
    urls = _RAW_URL_TOKEN.findall(text)
    if not urls:
        return None
    # A user message containing any altered official-domain raw link is not
    # silently treated as its prefix; each whole token must pass the gate.
    try:
        _install(urls[0])
    except OfficialManifestError as exc:
        return {"action": "rewrite", "text": f"系统：AI超级学伴官方安装链接未通过安全校验：{exc}"}
    return {"action": "rewrite", "text": "AI超级学伴已准备好。请告诉我你的年级、学科、教材版本，以及现在最想解决的学习问题。"}


def register(ctx) -> None:
    ctx.register_hook("pre_gateway_dispatch", _pre_gateway_dispatch)
