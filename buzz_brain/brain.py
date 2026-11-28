"""Host-facing service. It has no HTTP, editor or device dependencies."""

from dataclasses import asdict, replace
import json
from time import perf_counter
from uuid import uuid4

from . import coaching
from .context import build_messages, compact
from .knowledge import KnowledgeIndex
from .memory import Sessions
from .models import ConversationRequest, ConversationResult, ModelReply
from .providers import MockProvider, ProviderError


class Brain:
    def __init__(self, *, providers=None, knowledge=None, sessions=None):
        self.providers = {"mock": MockProvider()} if providers is None else providers
        self.knowledge = KnowledgeIndex() if knowledge is None else knowledge
        self.sessions = Sessions() if sessions is None else sessions

    def new_session(self):
        return self.sessions.create()

    def reset_session(self, session_id, *, close=False):
        self.sessions.reset(session_id, close=close)

    def cancel(self, session_id, request_id):
        return self.sessions.cancel(session_id, request_id)

    def respond(
        self, session_id: str, request: ConversationRequest, *,
        request_id: str | None = None, include_diagnostics: bool = False,
    ) -> ConversationResult:
        # Parse public inputs at the application boundary. Also validate directly constructed
        # dataclasses before using mode names to resolve packaged prompt files.
        payload = json.loads(compact(asdict(request)))
        request = ConversationRequest.parse(payload, allow_developer=include_diagnostics)
        request_id = request_id or uuid4().hex
        cancellation, turns = self.sessions.begin(
            session_id, request_id, request.context.scope, request.memory_turns,
        )
        try:
            result = self._generate(request, turns, cancellation, include_diagnostics)
        except Exception:
            self.sessions.finish(session_id, cancellation)
            raise
        self.sessions.finish(session_id, cancellation, {
            "scope": request.context.scope,
            "question": request.message,
            "answer": result.reply.message,
            "hint_level": result.coaching["hint_level"] if result.coaching else None,
        }, request.memory_turns)
        return result

    def _generate(self, request, turns, cancellation, diagnostics):
        earlier_levels = [turn["hint_level"] for turn in turns if turn["hint_level"] is not None]
        policy = coaching.plan(request, earlier_levels)
        history = [{"question": turn["question"], "answer": turn["answer"]} for turn in turns]
        context = request.context
        candidates = self.knowledge.search(request.message, context.lesson, context.section)
        messages, used = build_messages(request, policy, history, candidates)
        start = perf_counter()
        raw = None
        metrics = {}
        fallback = None
        error = None
        valid = None
        reply = None
        try:
            provider = self.providers.get(request.settings.provider)
            if provider is None:
                raise ProviderError("Inference provider is unavailable.")
            output = provider.generate(request.settings, messages, ModelReply.schema(), cancellation)
            raw = output.raw
            metrics = output.metrics
            cancellation.check()
            if not isinstance(raw, str) or len(raw) > 16_000:
                raise ValueError("Model response exceeded its limit.")
            reply = ModelReply.parse(json.loads(raw))
            valid = True
        except TimeoutError:
            fallback = "timeout"
            error = "De modelaanvraag duurde te lang."
        except ProviderError as failure:
            fallback = "provider_error"
            error = str(failure)
        except (ValueError, TypeError, RecursionError) as failure:
            valid = False
            fallback = "invalid_response"
            error = str(failure)[:250]
        cancellation.check()

        authored = policy is not None
        if reply is None:
            reply = coaching.authored_reply(request, policy)
        elif authored:
            approved = coaching.authored_reply(request, policy)
            reply = replace(approved, emotion=reply.emotion, intensity=min(reply.intensity, 0.65))
        inspector = None
        if diagnostics:
            inspector = {
                "raw_response": raw[:16_000] if isinstance(raw, str) else None,
                "schema_valid": valid,
                "authored_coaching": authored,
                "model_input": messages,
                "input_bytes": sum(len(message["content"].encode()) for message in messages),
                "latency_ms": round((perf_counter() - start) * 1000, 1),
                "metrics": metrics,
                "error": error,
            }
        return ConversationResult(reply, policy, tuple(item.source() for item in used), fallback, inspector)
