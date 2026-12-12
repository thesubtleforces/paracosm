"""Claude, called directly through Anthropic's official SDK.

What this adapter sets on every call, and why:

- **No retries inside the SDK.** A turn has one time budget that covers retry and
  fallback together, and the engine spends it. A second, hidden retry loop is how a
  turn used to take minutes.
- **A JSON schema for the answer** (``output_config.format``), so a scene arrives as data.
- **Thinking and effort, explicitly.** Which switch a model accepts differs by model, so
  it is configuration: ``disabled`` where the model allows it, ``between_tools`` on the
  model whose off switch that is, and ``adaptive`` (effort is then the only control) on
  the models that always think.
- **Cache markers on the stable system blocks**, so the doctrine is paid for once.
- **No sampling parameters.** Current models reject them.
- **No refusal fallback.** Anthropic offers a server-side ``fallbacks`` parameter that
  re-runs a declined request on another model. This game's rule is the opposite: a
  refusal ends the turn and is never sent anywhere else. A refusal is returned as a
  refusal, with its category, and the engine answers it in the story's voice.

The SDK is imported when a model is built, not when the engine starts, so the game's
core keeps running on the standard library alone where the SDK is not installed.
"""

from __future__ import annotations

import os
import time
from typing import Any

from paracosm.llm.base import LLMError, LLMRequest, LLMResult, looks_like_refusal
from paracosm.llm.costs import Price, Usage, cost_of
from paracosm.llm.openai_compat import parse_json_text
from paracosm.schema import for_vendor

THINKING_MODES = ("disabled", "between_tools", "adaptive")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
CREDENTIAL_VARS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


def credentials_present() -> bool:
    """Whether this process has been given a way to call Anthropic directly."""
    return any(os.environ.get(name) for name in CREDENTIAL_VARS)


def sdk_installed() -> bool:
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


class AnthropicModel:
    def __init__(
        self,
        model: str,
        *,
        price: Price,
        name: str | None = None,
        thinking: str = "disabled",
        effort: str | None = "low",
        extra_tokens: int = 0,
        client: Any | None = None,
    ) -> None:
        if thinking not in THINKING_MODES:
            raise ValueError(f"{model}: thinking must be one of {', '.join(THINKING_MODES)}")
        if effort is not None and effort not in EFFORTS:
            raise ValueError(f"{model}: effort must be one of {', '.join(EFFORTS)}")
        self.model = model
        self.name = name or f"anthropic:{model}"
        self.price = price
        self.thinking = thinking
        self.effort = effort
        # Room for models that always think, so thinking does not eat the answer.
        self.extra_tokens = max(0, extra_tokens)
        self._client = client
        self.last_raw: Any = None  # the last response, for fixtures and debugging

    @property
    def client(self) -> Any:
        if self._client is None:
            import anthropic

            # Credentials come from the environment. Retries are the engine's business.
            self._client = anthropic.Anthropic(max_retries=0)
        return self._client

    def build_params(self, request: LLMRequest) -> dict[str, Any]:
        system: list[dict[str, Any]] = []
        for block in request.system:
            part: dict[str, Any] = {"type": "text", "text": block.text}
            if block.cache:
                part["cache_control"] = {"type": "ephemeral"}
            system.append(part)
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": request.max_tokens + self.extra_tokens,
            "messages": [{"role": "user", "content": request.user}],
        }
        if system:
            params["system"] = system
        if self.thinking != "adaptive":
            # "adaptive" is what these models do when the parameter is left out, and the
            # models that always think accept nothing else.
            params["thinking"] = {"type": self.thinking}
        output_config: dict[str, Any] = {}
        effort = request.effort or self.effort
        if effort is not None:
            output_config["effort"] = effort
        if request.schema is not None:
            # Strict output accepts a subset of JSON Schema. Lengths and ranges are
            # checked by the engine's own validator after the answer arrives.
            output_config["format"] = {"type": "json_schema", "schema": for_vendor(request.schema)}
        if output_config:
            params["output_config"] = output_config
        return params

    def complete(self, request: LLMRequest) -> LLMResult:
        import anthropic

        started = time.monotonic()
        try:
            response = self.client.with_options(
                timeout=request.timeout_s, max_retries=0
            ).messages.create(**self.build_params(request))
        except anthropic.APITimeoutError:
            raise LLMError(
                "timeout", f"{self.name}: no answer in {request.timeout_s:.0f}s"
            ) from None
        except anthropic.APIConnectionError as exc:
            raise LLMError("network", f"{self.name}: {exc}") from None
        except anthropic.RateLimitError as exc:
            raise LLMError("rate", f"{self.name}: {exc.message}") from None
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise LLMError("auth", f"{self.name}: {exc.message}") from None
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                kind = "server"  # includes "overloaded": another model can still answer
            elif exc.status_code in (408, 409):
                kind = "timeout"
            else:
                kind = "bad_request"
            raise LLMError(kind, f"{self.name}: {exc.status_code} {exc.message}") from None
        latency_ms = int((time.monotonic() - started) * 1000)
        self.last_raw = response
        return self.parse(response, request, latency_ms)

    def parse(self, response: Any, request: LLMRequest, latency_ms: int) -> LLMResult:
        # A response may begin with thinking blocks: read content by type, never by place.
        text = "".join(
            block.text for block in response.content if getattr(block, "type", "") == "text"
        )
        raw_usage = response.usage
        details = getattr(raw_usage, "output_tokens_details", None)
        usage = Usage(
            tokens_in=int(raw_usage.input_tokens or 0),
            tokens_out=int(raw_usage.output_tokens or 0),
            tokens_cached=int(getattr(raw_usage, "cache_read_input_tokens", 0) or 0),
            tokens_cache_write=int(getattr(raw_usage, "cache_creation_input_tokens", 0) or 0),
            tokens_reasoning=int(getattr(details, "thinking_tokens", 0) or 0),
        )
        stop, detail = "end", ""
        if response.stop_reason == "refusal":
            stop = "refusal"
            stop_details = getattr(response, "stop_details", None)
            detail = str(getattr(stop_details, "category", "") or "")
        elif response.stop_reason in ("max_tokens", "model_context_window_exceeded"):
            stop = "max_tokens"

        data: dict[str, Any] | None = None
        if request.schema is not None and stop == "end":
            data = parse_json_text(text)
            if data is None and looks_like_refusal(text):
                stop = "refusal"  # an apology in place of a scene is a refusal, not an outage
            elif data is None:
                raise LLMError("bad_output", f"{self.name}: the answer was not the JSON asked for")
        return LLMResult(
            text=text,
            data=data,
            model=str(getattr(response, "model", "") or self.model),
            usage=usage,
            cost_usd=cost_of(self.price, usage),
            latency_ms=latency_ms,
            stop_reason=stop,
            request_id=getattr(response, "_request_id", None) or getattr(response, "id", None),
            detail=detail,
        )
