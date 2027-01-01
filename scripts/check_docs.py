"""Keep the documentation honest.

Fails when a link points to a file that does not exist, when a page names a
function or test that is gone, or when a page is missing from the contents.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
problems = []
tests = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "apps/backend/tests").glob("*.py"))

for page in [*DOCS.rglob("*.md"), ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md"]:
    text = page.read_text(encoding="utf-8")
    where = page.relative_to(ROOT)
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    for label, link in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", prose):
        if re.match(r"https?:|#|mailto:", link):
            continue
        target = (page.parent / link.split("#")[0]).resolve()
        if not target.exists():
            problems.append(f"{where}: link to missing file {link}")
            continue
        # A link whose text is code, such as `Class.method`, must name something in that file.
        name = re.fullmatch(r"`([A-Za-z_][\w.]*)`", label)
        if name and target.suffix in (".py", ".ts", ".tsx") and not re.search(r"\.(py|tsx?|json|ya?ml)$", name[1]):
            code = target.read_text(encoding="utf-8")
            for part in name[1].split("."):
                if not re.search(rf"(?:def|class|function|const)\s+{re.escape(part)}\b", code):
                    problems.append(f"{where}: {name[1]} is not in {link}")
    for test in re.findall(r"`(test_\w+)`", prose):
        if f"def {test}" not in tests:
            problems.append(f"{where}: no test is called {test}")

listed = {p["file"] for g in json.loads((DOCS / "contents.json").read_text(encoding="utf-8")) for p in g["pages"]}
for page in DOCS.rglob("*.md"):
    if str(page.relative_to(DOCS)) not in listed:
        problems.append(f"docs/contents.json does not list {page.relative_to(DOCS)}")

if problems:
    sys.exit("\n".join(problems))
print("the documentation matches the code")
