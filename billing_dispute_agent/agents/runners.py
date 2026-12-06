"""
Strategy pattern for running a sub-agent.

  LLMRunner  - real LangChain agent: prompt + scoped tools + structured (Pydantic) output.
  StubRunner - deterministic functions with the same contract, for CI, unit tests and evals.

Graph nodes depend on the `AgentRunner` protocol only, so the two are interchangeable.
"""

from __future__ import annotations

import json
from typing import Callable, Protocol, TypeVar

from langchain_core.tools import BaseTool
from pydantic import BaseModel

from ..config import Settings
from .prompts import PROMPTS

T = TypeVar("T", bound=BaseModel)


class AgentRunner(Protocol):
    def run(self, name: str, tools: list[BaseTool], schema: type[T], payload: dict) -> T: ...


class ModelUnavailableError(RuntimeError):
    """Raised when the primary and all fallback models fail (e.g. 503 high demand)."""


def build_chat_model(settings: Settings, model: str | None = None):
    """Factory: one place to choose the model provider. Graph and prompts are unchanged."""
    name = model or settings.model
    if settings.provider == "google":
        # Gemini Developer API (GOOGLE_API_KEY) or Vertex AI
        # (GOOGLE_GENAI_USE_VERTEXAI=true + GOOGLE_CLOUD_PROJECT + GOOGLE_CLOUD_LOCATION, using ADC credentials)
        from langchain_google_genai import ChatGoogleGenerativeAI
        # Client-side retries off: ModelRetryMiddleware owns retry policy so it is visible and configurable
        return ChatGoogleGenerativeAI(model=name, temperature=settings.temperature,
                                      max_retries=0, timeout=settings.model_timeout_s)
    from langchain_anthropic import ChatAnthropic
    return ChatAnthropic(model=name, temperature=settings.temperature, max_retries=0,
                         timeout=settings.model_timeout_s)


def build_resilience_middleware(settings: Settings) -> list:
    """Fallback (outer) wraps Retry (inner): each model gets retried with backoff before moving on."""
    from langchain.agents.middleware import ModelFallbackMiddleware, ModelRetryMiddleware
    middleware = []
    if settings.fallback_models:
        middleware.append(ModelFallbackMiddleware(
            *[build_chat_model(settings, m) for m in settings.fallback_models]))
    middleware.append(ModelRetryMiddleware(
        max_retries=settings.model_max_retries, on_failure="error",
        initial_delay=2.0, backoff_factor=2.0, max_delay=30.0, jitter=True))
    return middleware


class LLMRunner:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: dict[str, object] = {}

    def _agent(self, name: str, tools: list[BaseTool], schema: type[BaseModel]):
        if name not in self._cache:                     # build each sub-agent once (Factory + cache)
            from langchain.agents import create_agent
            self._cache[name] = create_agent(
                model=build_chat_model(self.settings),
                tools=tools, system_prompt=PROMPTS[name], response_format=schema, name=name,
                middleware=build_resilience_middleware(self.settings))
        return self._cache[name]

    def run(self, name, tools, schema, payload):
        msg = "<case_data>\n" + json.dumps(payload, default=str) + "\n</case_data>"
        try:
            out = self._agent(name, tools, schema).invoke(
                {"messages": [{"role": "user", "content": msg}]}, {"recursion_limit": self.settings.recursion_limit})
        except Exception as e:                       # every model and retry exhausted
            raise ModelUnavailableError(f"{name}: {type(e).__name__}: {str(e)[:300]}") from e
        return out["structured_response"]


StubFn = Callable[[dict, dict[str, BaseTool]], BaseModel]


class StubRunner:
    def __init__(self, stubs: dict[str, StubFn]):
        self.stubs = stubs

    def run(self, name, tools, schema, payload):
        result = self.stubs[name](payload, {t.name: t for t in tools})
        return schema.model_validate(result.model_dump())     # enforce the same output contract
