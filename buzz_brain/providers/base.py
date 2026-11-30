"""Provider contracts shared by the Lab and embedders."""

from dataclasses import dataclass, field
from threading import Event
from typing import Protocol

from ..models import ModelSettings


class ProviderError(Exception):
    """A provider failed without producing a usable response."""


class Cancelled(Exception):
    """The host retired this generation."""


class Cancellation:
    def __init__(self):
        self.event = Event()

    def cancel(self):
        self.event.set()

    def check(self):
        if self.event.is_set():
            raise Cancelled()


@dataclass(frozen=True)
class Generation:
    raw: str
    metrics: dict = field(default_factory=dict)


class Provider(Protocol):
    def models(self) -> list[dict]: ...

    def generate(
        self, settings: ModelSettings, messages: list[dict], schema: dict, cancellation: Cancellation,
    ) -> Generation: ...
