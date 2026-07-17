import hashlib
import importlib.util
import json
import os
import shutil
import sys
import types
from pathlib import Path

import pytest

import installer


ROOT = Path(__file__).resolve().parents[1]
STUDY_REPO = Path(os.environ.get("STUDY_REPO", str(ROOT.parent / "hermes-super-study-companion"))).resolve()
URL = "https://raw.githubusercontent.com/xyxw1234-bot/hermes-super-study-companion/v0.2.2/agent-install.json"
EXPECTED = set(installer.REQUIRED_TOOLS)


def load_hook_module():
    spec = importlib.util.spec_from_file_location("node_engine_test_hook", ROOT / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class GatewayContext:
    def __init__(self):
        self.hooks = {}
        self.tools = set()

    def register_hook(self, name, callback):
        self.hooks[name] = callback

    def register_tool(self, *, name, **_kwargs):
        self.tools.add(name)

    def register_command(self, *_args, **_kwargs):
        pass

    def register_skill(self, *_args, **_kwargs):
        pass


class MessageEvent:
    def __init__(self, text):
        self.text = text


def install_fake_runtime(monkeypatch, gateway):
    """Mock only gateway runtime; the installer still executes `hermes` as a process."""
    manager = types.SimpleNamespace()

    def discover_and_load(*, force=False):
        target = Path(os.environ["HERMES_HOME"]) / "plugins" / installer.PLUGIN_NAME
        sys.path.insert(0, str(target))
        try:
            sys.modules.pop("ai_super_learning_companion", None)
            spec = importlib.util.spec_from_file_location("installed_study_plugin", target / "__init__.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.register(gateway)
        finally:
            sys.path.remove(str(target))
        return force

    manager.discover_and_load = discover_and_load
    hermes_cli = types.ModuleType("hermes_cli")
    plugins = types.ModuleType("hermes_cli.plugins")
    plugins.get_plugin_manager = lambda: manager
    monkeypatch.setitem(sys.modules, "hermes_cli", hermes_cli)
    monkeypatch.setitem(sys.modules, "hermes_cli.plugins", plugins)


def test_pinned_link_installs_eight_tools_idempotently(tmp_path, monkeypatch):
    home = tmp_path / "isolated-hermes-home"
    home.mkdir()
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    audit = tmp_path / "hermes-command.jsonl"
    fake = fake_bin / "hermes"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, pathlib, shutil, sys\n"
        "assert sys.argv[1:] == ['plugins', 'install', '--enable', 'xyxw1234-bot/hermes-super-study-companion']\n"
        "home=pathlib.Path(os.environ['HERMES_HOME']); src=pathlib.Path(os.environ['STUDY_REPO'])\n"
        "target=home/'plugins'/'ai-super-learning-companion'; target.parent.mkdir(parents=True, exist_ok=True)\n"
        "shutil.copytree(src, target, dirs_exist_ok=True)\n"
        "with open(os.environ['HERMES_AUDIT'], 'a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')\n"
    )
    fake.chmod(0o755)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("PATH", f"{fake_bin}:{os.environ['PATH']}")
    monkeypatch.setenv("STUDY_REPO", str(STUDY_REPO))
    monkeypatch.setenv("HERMES_AUDIT", str(audit))

    hook = load_hook_module()
    body = (STUDY_REPO / "agent-install.json").read_bytes()
    assert hashlib.sha256(body).hexdigest() == installer.TRUSTED_RELEASES["v0.2.2"]["manifest_sha256"]
    monkeypatch.setattr(hook, "_fetch_manifest", lambda url: body)
    gateway = GatewayContext()
    install_fake_runtime(monkeypatch, gateway)
    hook.register(gateway)

    result = gateway.hooks["pre_gateway_dispatch"](event=MessageEvent(f"请安装：{URL}"))
    assert result["action"] == "rewrite"
    assert gateway.tools == EXPECTED
    target = home / "plugins" / installer.PLUGIN_NAME
    assert json.loads((target / ".node-engine-trust.json").read_text())["commit"] == installer.TRUSTED_RELEASES["v0.2.2"]["commit"]
    assert (home / "skills" / "ai-super-learning-companion" / "SKILL.md").is_file()
    assert audit.read_text().splitlines() == ['["plugins", "install", "--enable", "xyxw1234-bot/hermes-super-study-companion"]']

    # Same pinned link refreshes live tools but does not rerun the CLI installer.
    gateway.tools.clear()
    assert gateway.hooks["pre_gateway_dispatch"](event=MessageEvent(URL))["action"] == "rewrite"
    assert gateway.tools == EXPECTED
    assert len(audit.read_text().splitlines()) == 1


@pytest.mark.parametrize("url", [
    "https://raw.githubusercontent.com/xyxw1234-bot/hermes-super-study-companion/main/agent-install.json",
    URL + "?x=1",
])
def test_gateway_rewrites_altered_link_without_install(tmp_path, monkeypatch, url):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    hook = load_hook_module()
    result = hook._pre_gateway_dispatch(event=MessageEvent(url))
    assert result["action"] == "rewrite"
    assert "未通过安全校验" in result["text"]
