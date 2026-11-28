"""Construct bounded, inspectable model inputs with distinct instruction and data roles."""

from dataclasses import asdict
import json
from pathlib import Path

from .models import ModelReply


PROMPTS = Path(__file__).with_name("prompts")


def canonical_prompt():
    return (PROMPTS / "personality.md").read_text(encoding="utf-8").strip()


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def build_messages(request, coaching, history, candidates, *, text_only=False, schema=None):
    persona = canonical_prompt()
    policy = (PROMPTS / "coaching.md").read_text(encoding="utf-8").strip()
    mode = (PROMPTS / "modes" / f"{request.mode}.md").read_text(encoding="utf-8").strip()
    language = "Dutch" if request.language == "nl" else "English"
    format_rule = ('Return only JSON: {"message":"your reply"}.' if text_only
                   else "Return only JSON with message, emotion, intensity, gesture and attention.")
    rules = f"{policy}\n{mode}\nUse {language}. Tone: {request.preset}. {format_rule}"
    system = f"{persona}\n\n{rules}"
    schema_cost = len(compact(schema if schema is not None else ModelReply.schema()).encode())
    budget = (request.settings.context_window - request.settings.max_tokens) * 2 - schema_cost - 180
    # Keep the learner's actual question before optional diagnostic and lesson details.
    payload = {"question": ""} if text_only else {"question": "", "language": request.language, "coaching": coaching}
    if text_only and coaching is not None:
        payload["coaching"] = coaching
    available = max(0, budget - len(system.encode()) - len(compact(payload).encode()) - 8)
    question = request.message[:available]
    while len(compact(question).encode()) - 2 > available:
        question = question[:max(0, len(question) - 16)]
    payload["question"] = question + ("…" if question != request.message else "")
    if request.developer_prompt:
        available = max(len(persona.encode()), budget - len(rules.encode()) - len(compact(payload).encode()) - 420)
        edited = request.developer_prompt.encode()[:available].decode(errors="ignore")
        system = f"{edited}\n\n{rules}"

    def add(key, value):
        if value is None or not value:
            return False
        attempt = {**payload, key: value}
        if len(system.encode()) + len(compact(attempt).encode()) > budget:
            return False
        payload[key] = value
        return True

    context = asdict(request.context)
    lesson_keys = ("course", "level", "lesson", "section", "challenge")
    add("active_lesson", {key: context[key] for key in lesson_keys if not text_only or (key != "course" and context[key])})
    add("objectives", context["objectives"])
    add("diagnostics", context["diagnostics"])
    add("selected_code", context["selected_code"])
    add("cursor_line", context["cursor_line"])
    if request.mode == "debugging":
        if text_only and not add("student_code", context["code"][:3500]):
            add("student_code", context["code"][:1400])
        add("console", context["console"])
    add("completed_checkpoints_host_supplied", context["completed_checkpoints"])
    add("previous_hints", context["previous_hints"])

    used = []
    excerpts = []
    for passage in candidates:
        excerpt = {"id": passage.id, "heading": passage.heading, "text": passage.text[:800]}
        if add("approved_course_passages", [*excerpts, excerpt]):
            excerpts.append(excerpt)
            used.append(passage)

    included_turns = []
    for turn in reversed(history):
        if add("recent_history", [turn, *included_turns]):
            included_turns.insert(0, turn)
        else:
            break

    if request.mode != "debugging":
        add("console", context["console"])
    if "student_code" not in payload:
        add("student_code", context["code"][:3500])
    add("read_only_drone_status", context["drone_status"])
    add("simulated_drone_status", context["simulated_drone_status"])
    return [{"role": "system", "content": system}, {"role": "user", "content": compact(payload)}], used
