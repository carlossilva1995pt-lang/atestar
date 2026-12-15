import re

from backend import config

SITE = config.ROOT / "frontend"


def test_every_logo_exists_and_every_file_is_used():
    used = set(re.findall(r'": "([\w-]+\.\w+)"', (SITE / "js/brands.js").read_text()))
    saved = {p.name for p in (SITE / "brands").iterdir() if p.suffix != ".md"}
    assert used and used == saved


def test_logos_contain_no_code():
    for path in (SITE / "brands").glob("*.svg"):
        assert not re.search(r"<script|<foreignObject|\son\w+\s*=", path.read_text(), re.I), path.name
