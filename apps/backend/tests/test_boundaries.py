"""The core must not know about infrastructure. This keeps it true."""
from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / "src/toughcrowd"
SHARED = [*SRC.glob("domain/*.py"), *SRC.glob("application/*.py"), *SRC.glob("bots/*.py"), *SRC.glob("packs/*.py"),
          *SRC.glob("adapters/sql/s[ct]*.py"), *SRC.glob("adapters/cloudflare/*.py"), SRC / "adapters/agents/sample.py", SRC / "editions/cloudflare.py"]


def imports(path: Path):
    package = ["toughcrowd", *path.relative_to(SRC).parent.parts]
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            yield ".".join([*base, *([node.module] if node.module else [])])


@pytest.mark.parametrize("path", SHARED, ids=lambda p: str(p.relative_to(SRC)))
def test_shared_code_uses_only_the_standard_library(path):
    for name in imports(path):
        top = name.split(".")[0]
        assert top in sys.stdlib_module_names or top in ("toughcrowd", "js"), f"{path.name} imports {name}"


@pytest.mark.parametrize("path", [*SRC.glob("domain/*.py"), *SRC.glob("application/*.py")], ids=lambda p: str(p.relative_to(SRC)))
def test_dependencies_point_inwards(path):
    allowed = ("toughcrowd.domain",) if path.parent.name == "domain" else ("toughcrowd.domain", "toughcrowd.application", "toughcrowd.bots", "toughcrowd.packs")
    for name in imports(path):
        assert not name.startswith("toughcrowd") or name.startswith(allowed), f"{path.name} imports {name}"
