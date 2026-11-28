from hashlib import sha256
import json

import pytest

from buzz_brain import Brain, ConversationRequest
from buzz_brain.import_course import extract_section
from buzz_brain.knowledge import KnowledgeIndex
from buzz_brain.providers import MockProvider


def test_only_selected_section_is_extracted():
    markdown = (
        "## Instructor solutions\nSecret solution.\n## Sensoren\nGet a measurement.\n"
        "```python\n# a comment\n```\n## Answers\nMore secret content."
    )
    assert extract_section(markdown, "Sensoren") == "Get a measurement.\n```python\n# a comment\n```"


@pytest.fixture
def source(tmp_path, monkeypatch):
    from buzz_brain import knowledge

    version = "a" * 40
    text = "Flow Deck meet de beweging ten opzichte van de ondergrond."
    approved = {
        "version": version,
        "sources": [{"id": "flow", "lesson": "04", "path": "docs/sensor.md", "heading": "Flow Deck",
                     "sha256": sha256(text.encode()).hexdigest()}],
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(approved), encoding="utf-8")
    monkeypatch.setattr(knowledge, "MANIFEST", manifest)
    return tmp_path / "snapshot.json", {"version": version, "passages": {"flow": text}}


def test_retrieval_and_response_provenance(source):
    path, data = source
    path.write_text(json.dumps(data), encoding="utf-8")
    index = KnowledgeIndex(path)
    passage, = index.search("Hoe werkt de sensor?", "04 · Sensoren")
    assert passage.path == "docs/sensor.md"
    assert passage.version == data["version"]

    brain = Brain(knowledge=index, providers={"mock": MockProvider(delay=0)})
    reply = brain.respond(brain.new_session(), ConversationRequest.parse({
        "message": "Hoe werkt het Flow Deck?", "mode": "educational", "context": {"lesson": "04"},
    }), include_diagnostics=True)
    assert reply.knowledge_references == (passage.source(),)
    assert passage.text in reply.diagnostics["model_input"][1]["content"]


def test_reject_unapproved_keys_and_changed_passage(source):
    path, data = source
    data["passages"]["instructor-answer"] = "Secret instructor-only solution."
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="unapproved"):
        KnowledgeIndex(path)
    del data["passages"]["instructor-answer"]
    data["passages"]["flow"] = "Changed passage with solution"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="digest"):
        KnowledgeIndex(path)
