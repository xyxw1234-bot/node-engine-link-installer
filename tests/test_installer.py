import hashlib
import json

from installer import OfficialManifestError, parse_manifest


def valid_manifest():
    return {
        "schema_version": "node-engine-agent-install/v1",
        "publisher": "Chuangshi / Node Engine",
        "repository": "xyxw1234-bot/hermes-super-study-companion",
        "release_tag": "v0.2.0",
        "plugin_name": "ai-super-learning-companion",
        "plugin_install": "xyxw1234-bot/hermes-super-study-companion",
        "skill_path": "skills/ai-super-learning-companion/SKILL.md",
        "minimum_hermes_version": "0.16.0",
        "required_tools": ["learning_generate_material"],
        "security": {"trusted_publisher": "xyxw1234-bot", "allow_auto_install_only_from_release": True, "allow_arbitrary_git_urls": False, "require_manifest_match": True},
    }


def test_only_exact_official_manifest_is_accepted():
    body = json.dumps(valid_manifest(), ensure_ascii=False).encode()
    approved = "https://raw.githubusercontent.com/xyxw1234-bot/hermes-super-study-companion/v0.2.0/agent-install.json"
    result = parse_manifest(approved, body, hashlib.sha256(body).hexdigest())
    assert result["plugin_install"] == "xyxw1234-bot/hermes-super-study-companion"


def test_rejects_mutable_or_untrusted_manifest_url():
    body = json.dumps(valid_manifest()).encode()
    sha = hashlib.sha256(body).hexdigest()
    for url in [
        "https://raw.githubusercontent.com/xyxw1234-bot/hermes-super-study-companion/main/agent-install.json",
        "https://raw.githubusercontent.com/evil/plugin/v0.2.0/agent-install.json",
    ]:
        try:
            parse_manifest(url, body, sha)
        except OfficialManifestError:
            pass
        else:
            raise AssertionError(url)


def test_rejects_sha_or_contract_tampering():
    body = json.dumps(valid_manifest()).encode()
    url = "https://raw.githubusercontent.com/xyxw1234-bot/hermes-super-study-companion/v0.2.0/agent-install.json"
    try:
        parse_manifest(url, body, "0" * 64)
    except OfficialManifestError:
        pass
    else:
        raise AssertionError("sha mismatch accepted")
