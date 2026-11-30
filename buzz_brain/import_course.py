"""Export only explicitly approved lesson sections from a pinned Git commit."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from .knowledge import approved_sources


def extract_section(markdown, title):
    # Keep the selected heading's body up to the next heading of equal or greater rank.
    heading = re.compile(r"^(#{1,6}) (.+?)\s*$")
    lines = []
    level = None
    fenced = False
    for line in markdown.splitlines():
        if line.lstrip().startswith(("~~~", "```")):
            fenced = not fenced
        match = heading.match(line) if not fenced else None
        if level is None and match and match[2] == title:
            level = len(match[1])
            continue
        if level is None:
            continue
        if not fenced and ((match and len(match[1]) <= level) or line.strip() == "---"):
            break
        lines.append(line)
    excerpt = "\n".join(lines).strip()
    if not excerpt or len(excerpt) > 1600:
        raise ValueError(f"Missing or oversized approved section: {title}")
    return excerpt


def import_snapshot(repository, output):
    version, sources = approved_sources()
    passages = {}
    for source in sources.values():
        markdown = subprocess.check_output(
            ["git", "-C", str(repository), "show", f"{version}:{source['path']}"],
            encoding="utf-8",
        )
        passage = extract_section(markdown, source["heading"])
        if sha256(passage.encode()).hexdigest() != source["sha256"]:
            raise ValueError(f"Digest mismatch for approved section: {source['id']}")
        passages[source["id"]] = passage
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps({"version": version, "passages": passages}, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    temporary.replace(output)
    return len(passages), version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--output", type=Path, default=Path("config/knowledge.json"))
    args = parser.parse_args()
    try:
        count, version = import_snapshot(args.repository, args.output)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        parser.exit(1, f"Course snapshot failed: {error}\n")
    print(f"Exported {count} approved sections from {version} to {args.output}.")


if __name__ == "__main__":
    main()
