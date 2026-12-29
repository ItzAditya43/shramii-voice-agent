"""LLM access through LangChain: provider choice, rate limiting, retry/backoff, rule-based fallback.

Every language-understanding step is built with `structured_step(...)`:

    prompt | chat_model.with_structured_output(Schema)   (Groq or Gemini)
        .with_retry(exponential backoff + jitter)          (429s / timeouts / bad JSON)
        .with_fallbacks([rule_based_function])             (if LLM_FALLBACK=1)

With LLM_PROVIDER=offline only the rule-based function runs, so tests are reproducible.
"""
from __future__ import annotations

import logging
from collections import Counter
from functools import lru_cache
from typing import Any, Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

from .config import Settings, get_settings

log = logging.getLogger(__name__)

# Counts which path answered each step (shown in the results file).
STATS: Counter = Counter()
FAILURES: list[dict] = []          # LLM errors that triggered the fallback (reported in results)

_settings: Settings | None = None


def configure(settings: Settings) -> None:
    """Set the active settings (called once by the CLI / tests) and drop cached clients."""
    global _settings
    _settings = settings
    chat_model.cache_clear()
    STATS.clear()
    FAILURES.clear()


def settings() -> Settings:
    return _settings or get_settings()


@lru_cache(maxsize=1)
def chat_model() -> BaseChatModel | None:
    """The configured chat model, or None in offline mode."""
    s = settings()
    limiter = InMemoryRateLimiter(requests_per_second=s.llm_rps, check_every_n_seconds=0.1, max_bucket_size=1)
    if s.provider == "groq":
        from langchain_groq import ChatGroq
        # reasoning_effort keeps gpt-oss answers short; max_retries handles Groq 429s inside the client too
        kwargs: dict[str, Any] = {"reasoning_effort": "low"} if "gpt-oss" in s.groq_model else {}
        return ChatGroq(model=s.groq_model, temperature=0, timeout=30, max_retries=1, rate_limiter=limiter, **kwargs)
    if s.provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        # Gemini 3.x models use fixed sampling, so temperature is only sent to older models.
        kwargs = {"temperature": 0} if s.gemini_model.startswith(("gemini-1", "gemini-2")) else {}
        return ChatGoogleGenerativeAI(model=s.gemini_model, timeout=30, max_retries=1, rate_limiter=limiter,
                                      **kwargs)
    if s.provider == "offline":
        return None
    raise ValueError(f"Unknown LLM_PROVIDER {s.provider!r} (use groq, gemini or offline)")


def provider_label() -> str:
    s = settings()
    return {"groq": f"groq:{s.groq_model}", "gemini": f"gemini:{s.gemini_model}"}.get(s.provider, "offline (rules)")


def structured_step(name: str, schema: type[BaseModel], prompt: ChatPromptTemplate,
                    rules: Callable[[dict], BaseModel]) -> Runnable:
    """Runnable taking a dict of prompt variables and returning a `schema` instance."""

    def _rules(inputs: dict) -> BaseModel:
        err = inputs.get("_llm_error")
        inputs = {k: v for k, v in inputs.items() if k != "_llm_error"}   # don't mutate the traced input
        if err is not None:
            log.warning("%s: LLM failed after retries (%s: %s); using the rule-based fallback",
                        name, type(err).__name__, str(err)[:200])
            FAILURES.append({"step": name, "error": f"{type(err).__name__}: {str(err)[:300]}"})
        STATS[f"{name}:rules"] += 1
        return rules(inputs)

    def _mark_llm(result: BaseModel) -> BaseModel:
        STATS[f"{name}:llm"] += 1
        return result

    rules_runnable = RunnableLambda(_rules).with_config(run_name=f"{name}.rules")
    model = chat_model()
    if model is None:
        return RunnableLambda(lambda x: rules_runnable.invoke(x), name=name)

    # Groq's gpt-oss models are more reliable with native JSON-schema output than with tool calling.
    method = "json_schema" if settings().provider == "groq" and "gpt-oss" in settings().groq_model else None
    structured = model.with_structured_output(schema, method=method) if method else model.with_structured_output(schema)
    chain = (prompt | structured | RunnableLambda(_mark_llm)).with_retry(
        retry_if_exception_type=(Exception,), wait_exponential_jitter=True, stop_after_attempt=3,
    ).with_config(run_name=f"{name}.llm")
    if settings().llm_fallback:
        chain = chain.with_fallbacks([rules_runnable], exception_key="_llm_error")
    # The outer lambda gives the step its name in LangSmith without renaming the children
    # (so a trace shows `extract_details` > `extract_details.llm` (3 tries) > `extract_details.rules`).
    return RunnableLambda(lambda x: chain.invoke(x), name=name)
