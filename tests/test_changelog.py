"""De versie in manifest.json moet release notes hebben in CHANGELOG.md."""

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_changelog_has_current_version():
    manifest = json.loads((ROOT / "custom_components/bonusscanner/manifest.json").read_text())
    changelog = (ROOT / "CHANGELOG.md").read_text()
    assert f"\n## [{manifest['version']}]\n" in changelog
