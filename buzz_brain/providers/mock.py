"""Deterministic offline conversations for UI and integration testing."""

from dataclasses import asdict
import json

from .base import Generation
from ..models import ModelReply


class MockProvider:
    def __init__(self, delay=0.65):
        self.delay = delay

    def models(self):
        return [{"name": "buzz-mock"}]

    def generate(self, settings, messages, schema, cancellation):
        if cancellation.event.wait(min(self.delay, settings.timeout_seconds)):
            cancellation.check()
        if self.delay > settings.timeout_seconds:
            raise TimeoutError()
        payload = json.loads(messages[-1]["content"])
        message = payload["question"].lower()
        english = payload["language"] == "en"

        if any(word in message for word in ("wie ben", "who are", "who is", "buzz?")):
            text = ("I'm Buzz. I help you figure out what your Python does, one clue at a time."
                    if english else "Ik ben Buzz. Samen zoeken we uit wat je Python-code doet, één aanwijzing tegelijk.")
            reply = ModelReply(text, "friendly", 0.6, "nod")
        elif "grap" in message or "joke" in message:
            text = ("Why did the drone stop arguing? It wanted to take the high ground."
                    if english else "Waarom neemt een drone geen lift? Hij gaat liever op eigen propellers.")
            reply = ModelReply(text, "amused", 0.7, "blink")
        elif "nameerror" in message or "NameError" in payload.get("diagnostics", ""):
            text = ("Python is reading a name it does not know yet. Where is that name assigned?"
                    if english else "Python komt een naam tegen die het nog niet kent. Waar krijgt die naam voor het eerst een waarde?")
            reply = ModelReply(text, "curious", 0.5, "tilt", "console")
        elif "vx" in message or "vy" in message:
            text = ("vx describes the speed along x, vy along y. What changes if only the sign of vy changes?"
                    if english else "vx geeft de snelheid langs x aan en vy langs y. Wat verandert er als alleen het teken van vy wisselt?")
            reply = ModelReply(text, "curious", 0.55, "tilt", "lesson")
        elif "vlieg" in message or "fly" in message:
            text = ("I fly around this screen. Here we can reason through what the code would do."
                    if english else "Ik vlieg rond op dit scherm. Hier kunnen we samen bedenken wat je code zou doen.")
            reply = ModelReply(text, "amused", 0.5, "nod")
        else:
            text = ("Let's trace it together. What did you expect to happen, and what did you observe?"
                    if english else "Zullen we het samen nalopen? Wat verwachtte je en wat gebeurde er?")
            reply = ModelReply(text, "curious", 0.5, "tilt")
        return Generation(json.dumps(asdict(reply), ensure_ascii=False))
