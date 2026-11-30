"""Small, deterministic retrieval over a locally approved course snapshot."""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Protocol


MANIFEST = Path(__file__).with_name("knowledge_sources.json")


def approved_sources():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return manifest["version"], {source["id"]: source for source in manifest["sources"]}


@dataclass(frozen=True)
class Passage:
    id: str
    lesson: str
    path: str
    heading: str
    version: str
    text: str

    def source(self):
        return {key: getattr(self, key) for key in ("id", "lesson", "path", "heading", "version")}


class Retriever(Protocol):
    def search(self, query: str, lesson: str = "", section: str = "", limit: int = 4) -> list[Passage]: ...


def terms(value):
    return set(re.findall(r"[^\W_]{3,}|\b(?:vx|vy)\b", value.casefold())) - {
        "een", "het", "van", "voor", "wat", "deze", "hoe", "and", "the", "with",
    }


class KnowledgeIndex:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.passages = ()
        self.reload()

    def reload(self):
        if self.path is None or not self.path.is_file():
            self.passages = ()
            return 0
        if self.path.stat().st_size > 160_000:
            raise ValueError("Course snapshot is too large.")

        data = json.loads(self.path.read_text(encoding="utf-8"))
        version, approvals = approved_sources()
        if not isinstance(data, dict) or data.get("version") != version or not isinstance(data.get("passages"), dict):
            raise ValueError("Course snapshot does not match the pinned release.")
        if data["passages"].keys() != approvals.keys():
            raise ValueError("Course snapshot contains missing or unapproved sections.")
        entries = []
        for key, text in data["passages"].items():
            source = approvals[key]
            if not isinstance(text, str) or not text.strip() or len(text) > 1600:
                raise ValueError("Invalid approved course passage.")
            if sha256(text.encode()).hexdigest() != source["sha256"]:
                raise ValueError(f"Course passage digest mismatch: {key}")
            entries.append(Passage(key, source["lesson"], source["path"], source["heading"], version, text))
        self.passages = tuple(entries)
        return len(entries)

    def search(self, query, lesson="", section="", limit=4):
        keywords = terms(query)
        lesson_match = re.match(r"^\s*(\d{1,2})(?!\d)", lesson)
        lesson_id = lesson_match[1].zfill(2) if lesson_match else lesson.casefold()
        ranked = []
        for passage in self.passages:
            score = 5 * bool(lesson_id and passage.lesson == lesson_id)
            score += 5 * bool(section and section.casefold() in passage.heading.casefold())
            score += len(keywords & terms(f"{passage.heading} {passage.text}"))
            if score or not (query or lesson or section):
                ranked.append((score, passage))
        ranked.sort(key=lambda item: (-item[0], item[1].id))
        return [passage for _, passage in ranked[:limit]]
