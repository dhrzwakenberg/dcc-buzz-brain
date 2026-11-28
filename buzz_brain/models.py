"""Bounded host inputs and the model's deliberately small output contract."""

from dataclasses import dataclass, field, asdict
from math import isfinite


MODES = ("casual", "educational", "coaching", "debugging", "reflection")
PRESETS = ("balanced", "calm", "playful")
EMOTIONS = (
    "neutral", "friendly", "curious", "thinking", "confused", "excited",
    "proud", "concerned", "surprised", "amused", "sympathetic", "shy",
)
GESTURES = ("none", "tilt", "nod", "blink")
TARGETS = ("none", "code_editor", "console", "lesson")
COACHING_TYPES = ("offer_help", "guiding_question", "small_hint", "concept", "example", "ask_instructor")


def object_data(value, allowed):
    if type(value) is not dict:
        raise ValueError("Expected a JSON object.")
    if value.keys() - set(allowed):
        raise ValueError("Unknown fields in JSON object.")
    return value


def string(value, limit, label):
    if type(value) is not str or len(value) > limit:
        raise ValueError(f"{label} must be text of at most {limit} characters.")
    # JSON permits escaped lone surrogates, but prompts and HTTP bodies use UTF-8.
    try:
        value.encode("utf-8")
    except UnicodeError as error:
        raise ValueError(f"{label} must be valid Unicode.") from error
    return value.strip()


def choice(value, options, label):
    if value not in options:
        raise ValueError(f"Unsupported {label}.")
    return value


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be an integer between {low} and {high}.")
    return value


def boolean(value, label):
    if type(value) is not bool:
        raise ValueError(f"{label} must be a boolean.")
    return value


def number(value, low, high, label):
    if type(value) not in (int, float) or not low <= value <= high or not isfinite(value):
        raise ValueError(f"{label} must be between {low} and {high}.")
    return float(value)


def texts(value, count, limit, label):
    if type(value) is not list or len(value) > count:
        raise ValueError(f"{label} must contain at most {count} items.")
    return tuple(string(item, limit, label) for item in value)


@dataclass(frozen=True)
class LessonContext:
    course: str = "Drone Coding Challenge"
    level: str = ""
    lesson: str = ""
    section: str = ""
    objectives: tuple[str, ...] = ()
    challenge: str = ""
    allowed_hint_level: int = 1
    code: str = ""
    selected_code: str = ""
    cursor_line: int | None = None
    diagnostics: str = ""
    console: str = ""
    drone_status: str = ""
    simulated_drone_status: str = ""
    completed_checkpoints: tuple[str, ...] = ()
    previous_hints: tuple[str, ...] = ()

    @classmethod
    def parse(cls, value):
        data = object_data(value, cls.__dataclass_fields__)
        limits = {
            "course": 100, "level": 60, "lesson": 120, "section": 160,
            "challenge": 500, "code": 7000, "selected_code": 1800,
            "diagnostics": 1200, "console": 2000, "drone_status": 500, "simulated_drone_status": 500,
        }
        fields = {key: string(data[key], limit, key) for key, limit in limits.items() if key in data}
        for key in ("objectives", "completed_checkpoints", "previous_hints"):
            if key in data:
                fields[key] = texts(data[key], 8, 220, key)
        if "allowed_hint_level" in data:
            fields["allowed_hint_level"] = integer(data["allowed_hint_level"], 0, 5, "hint level")
        if data.get("cursor_line") is not None:
            fields["cursor_line"] = integer(data["cursor_line"], 1, 100_000, "cursor line")
        return cls(**fields)

    @property
    def scope(self):
        return self.course, self.level, self.lesson, self.section, self.challenge


@dataclass(frozen=True)
class ModelSettings:
    provider: str = "mock"
    model: str = "buzz-mock"
    temperature: float = 0.25
    context_window: int = 2048
    max_tokens: int = 160
    timeout_seconds: int = 120
    cpu_threads: int = 4
    gpu_acceleration: bool = False
    thinking: bool = False

    @classmethod
    def parse(cls, value):
        data = object_data(value, cls.__dataclass_fields__)
        defaults = cls()
        provider = choice(data.get("provider", "mock"), ("mock", "ollama"), "provider")
        model = string(data.get("model", "buzz-mock" if provider == "mock" else ""), 180, "Model")
        if not model:
            raise ValueError("Select an installed model.")
        window = integer(data.get("context_window", defaults.context_window), 2048, 32768, "context window")
        return cls(
            provider=provider, model=model,
            temperature=number(data.get("temperature", defaults.temperature), 0, 2, "temperature"),
            context_window=window,
            max_tokens=integer(data.get("max_tokens", defaults.max_tokens), 48, min(window // 3, 1024), "response tokens"),
            timeout_seconds=integer(data.get("timeout_seconds", defaults.timeout_seconds), 1, 180, "timeout"),
            cpu_threads=integer(data.get("cpu_threads", defaults.cpu_threads), 0, 64, "CPU threads"),
            gpu_acceleration=boolean(data.get("gpu_acceleration", defaults.gpu_acceleration), "GPU acceleration"),
            thinking=boolean(data.get("thinking", defaults.thinking), "Thinking"),
        )


@dataclass(frozen=True)
class ConversationRequest:
    message: str
    mode: str = "casual"
    language: str = "nl"
    preset: str = "balanced"
    context: LessonContext = field(default_factory=LessonContext)
    settings: ModelSettings = field(default_factory=ModelSettings)
    memory_turns: int = 8
    developer_prompt: str = ""

    @classmethod
    def parse(cls, value, *, allow_developer=False):
        data = object_data(value, cls.__dataclass_fields__)
        message = string(data.get("message", ""), 1300, "Message")
        if not message:
            raise ValueError("Enter a message.")
        developer_prompt = string(data.get("developer_prompt", ""), 2000, "Developer prompt")
        if developer_prompt and not allow_developer:
            raise ValueError("Developer prompts are only available in the Lab.")
        return cls(
            message,
            choice(data.get("mode", "casual"), MODES, "mode"),
            choice(data.get("language", "nl"), ("nl", "en"), "language"),
            choice(data.get("preset", "balanced"), PRESETS, "personality preset"),
            LessonContext.parse(data.get("context", {})),
            ModelSettings.parse(data.get("settings", {})),
            integer(data.get("memory_turns", 8), 0, 20, "memory turns"),
            developer_prompt,
        )


@dataclass(frozen=True)
class ModelReply:
    message: str
    emotion: str = "neutral"
    intensity: float = 0.35
    gesture: str = "none"
    attention: str = "none"

    @classmethod
    def schema(cls):
        return {
            "type": "object",
            "properties": {
                "message": {"type": "string", "minLength": 1, "maxLength": 520},
                "emotion": {"type": "string", "enum": list(EMOTIONS)},
                "intensity": {"type": "number", "minimum": 0, "maximum": 1},
                "gesture": {"type": "string", "enum": list(GESTURES)},
                "attention": {"type": "string", "enum": list(TARGETS)},
            },
            "required": list(cls.__dataclass_fields__),
            "additionalProperties": False,
        }

    @classmethod
    def parse(cls, value):
        data = object_data(value, cls.__dataclass_fields__)
        if len(data) != len(cls.__dataclass_fields__):
            raise ValueError("Model response is missing required fields.")
        message = string(data["message"], 520, "Response")
        if not message:
            raise ValueError("Model response is empty.")
        return cls(
            message,
            choice(data["emotion"], EMOTIONS, "emotion"),
            number(data["intensity"], 0, 1, "intensity"),
            choice(data["gesture"], GESTURES, "gesture"),
            choice(data["attention"], TARGETS, "attention target"),
        )


class ReplyText:
    """Ollama wire format. The host supplies the character metadata."""

    @staticmethod
    def schema():
        return {
            "type": "object",
            "properties": {"message": {"type": "string", "minLength": 1, "maxLength": 520}},
            "required": ["message"],
            "additionalProperties": False,
        }

    @staticmethod
    def parse(value):
        data = object_data(value, ("message",))
        message = string(data.get("message", ""), 520, "Response")
        if not message:
            raise ValueError("Model response is empty.")
        return message


@dataclass(frozen=True)
class ConversationResult:
    reply: ModelReply
    coaching: dict | None
    knowledge_references: tuple[dict, ...]
    fallback: str | None = None
    diagnostics: dict | None = None

    def to_dict(self):
        return asdict(self)
