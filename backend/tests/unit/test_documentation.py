"""Check Markdown links against the case-sensitive paths a clone receives."""

import posixpath
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[3]


def test_tracked_documentation_links() -> None:
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    files = {path for path in paths if path}
    targets = files.copy()
    for path in files:
        parts = path.split("/")
        targets.update("/".join(parts[:i]) for i in range(1, len(parts)))
    errors = []
    for name in sorted(files):
        if not name.endswith(".md"):
            continue
        source = (ROOT / name).read_text(encoding="utf-8")
        for match in re.finditer(r"\]\(([^()\s]+)\)", source):
            url = urlsplit(match[1])
            if url.scheme or url.netloc or not url.path:
                continue
            target = posixpath.join(posixpath.dirname(name), unquote(url.path))
            if posixpath.normpath(target) not in targets:
                errors.append(f"{name} links to missing path {match[1]}")
    assert not errors, "\n".join(errors)
