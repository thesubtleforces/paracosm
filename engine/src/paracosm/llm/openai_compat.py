"""Models behind an OpenAI-style chat endpoint: OpenRouter, and later a local server.

Three things are set on every call because leaving them to a default cost us in July:
the reasoning effort (hidden reasoning is the main cause of slow turns), a strict JSON
schema where one is wanted, and a deadline.

One model is served by many hosts, and they do not all behave alike. A host that reasons
when the model was told not to spends the answer's allowance on thinking nobody sees, and
the scene comes back cut off. The adapter notices (the answer says how many of its tokens
were reasoning, and which host gave it), and asks the vendor to keep away from that host
for some hours. Hosts known to do it can be named beforehand (``avoid``).
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping, Sequence
from typing import Any

from paracosm.llm.base import LLMError, LLMRequest, LLMResult, looks_like_refusal
from paracosm.llm.costs import Price, Usage, cost_of
from paracosm.net import HttpError, HttpTimeout, HttpUnreachable, request_json

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
SHUN_SECONDS = 6 * 3600.0  # how long a host that reasoned unasked is kept away from


def _error_kind(status: int) -> str:
    if status in (408, 409, 425, 429):
        return "rate" if status == 429 else "timeout"
    if status in (401, 403):
        return "auth"
    if status == 402:
        return "rate"  # out of credit at this vendor: another vendor can still answer
    if status >= 500:
        return "server"
    return "bad_request"


def parse_json_text(text: str) -> dict[str, Any] | None:
    """Parse a model's JSON answer, tolerating a code fence around it."""
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        if body.rstrip().endswith("```"):
            body = body.rstrip()[:-3]
    try:
        data = json.loads(body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


class OpenAICompat:
    def __init__(
        self,
        model: str,
        *,
        name: str | None = None,
        url: str = OPENROUTER_URL,
        api_key_env: str = "OPENROUTER_API_KEY",
        price: Price | None = None,
        reasoning: Mapping[str, Any] | None = None,
        provider: Mapping[str, Any] | None = None,
        cache_control: bool | None = None,
        send_usage_flag: bool = True,
        extra_tokens: int = 0,
        avoid: Sequence[str] = (),
    ) -> None:
        self.model = model
        self.name = name or f"openrouter:{model}"
        self.url = url
        self.api_key_env = api_key_env
        self.price = price
        self.reasoning = dict(reasoning) if reasoning is not None else None
        self.provider = dict(provider) if provider is not None else None
        # Explicit cache markers are an Anthropic convention; other vendors cache on their own.
        self.cache_control = (
            model.startswith("anthropic/") if cache_control is None else cache_control
        )
        self.send_usage_flag = send_usage_flag
        # Room for models that always reason, so thinking does not eat the answer.
        self.extra_tokens = max(0, extra_tokens)
        self.last_raw: Any = None  # the last raw answer, for fixtures and debugging
        # Hosts this model is never sent to, and hosts kept away from for now (until when).
        self.avoid = [str(host) for host in avoid]
        self.shunned: dict[str, float] = {}

    @property
    def told_not_to_reason(self) -> bool:
        return self.reasoning is not None and self.reasoning.get("effort") == "none"

    def skipped(self) -> list[str]:
        """Every host to keep away from on the next call."""
        now = time.monotonic()
        for host in [h for h, until in self.shunned.items() if until <= now]:
            self.shunned.pop(host, None)
        return sorted({*self.avoid, *self.shunned})

    def build_body(self, request: LLMRequest) -> dict[str, Any]:
        system_parts: list[dict[str, Any]] = []
        for block in request.system:
            part: dict[str, Any] = {"type": "text", "text": block.text}
            if block.cache and self.cache_control:
                part["cache_control"] = {"type": "ephemeral"}
            system_parts.append(part)
        messages: list[dict[str, Any]] = []
        if system_parts:
            if self.cache_control:
                messages.append({"role": "system", "content": system_parts})
            else:
                text = "\n\n".join(p["text"] for p in system_parts)
                messages.append({"role": "system", "content": text})
        messages.append({"role": "user", "content": request.user})
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": request.max_tokens + self.extra_tokens,
        }
        if request.schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "strict": True,
                    "schema": dict(request.schema),
                },
            }
        if self.reasoning is not None:
            body["reasoning"] = dict(self.reasoning)
        elif request.effort is not None:
            body["reasoning"] = {"effort": request.effort, "exclude": True}
        if self.provider is not None:
            body["provider"] = dict(self.provider)
            skip = self.skipped()
            if skip:
                body["provider"]["ignore"] = skip
            # A host that is kept away from is not asked first either.
            first = [host for host in body["provider"].pop("order", []) if host not in skip]
            if first:
                body["provider"]["order"] = first
        if self.send_usage_flag:
            body["usage"] = {"include": True}
        return body

    def complete(self, request: LLMRequest) -> LLMResult:
        headers = {"X-Title": "Paracosm"}
        key = os.environ.get(self.api_key_env)
        if key:
            headers["Authorization"] = f"Bearer {key}"
        started = time.monotonic()
        try:
            _, _, raw = request_json(
                "POST",
                self.url,
                body=self.build_body(request),
                headers=headers,
                timeout=request.timeout_s,
            )
        except HttpTimeout:
            raise LLMError(
                "timeout", f"{self.name}: no answer in {request.timeout_s:.0f}s"
            ) from None
        except HttpUnreachable as exc:
            raise LLMError("network", f"{self.name}: {exc}") from None
        except HttpError as exc:
            raise LLMError(_error_kind(exc.status), f"{self.name}: {exc}") from None
        latency_ms = int((time.monotonic() - started) * 1000)
        self.last_raw = raw
        return self.parse(raw, request, latency_ms)

    def parse(self, raw: Any, request: LLMRequest, latency_ms: int) -> LLMResult:
        if not isinstance(raw, dict):
            raise LLMError("server", f"{self.name}: unreadable answer")
        if raw.get("error"):
            error = raw["error"]
            code = int(error.get("code") or 500) if isinstance(error, dict) else 500
            raise LLMError(_error_kind(code), f"{self.name}: {error}")
        choices = raw.get("choices") or []
        if not choices:
            raise LLMError("server", f"{self.name}: no choices in the answer")
        choice = choices[0]
        if choice.get("error"):
            raise LLMError("server", f"{self.name}: {choice['error']}")
        message = choice.get("message") or {}
        content = message.get("content")
        if isinstance(content, list):  # some vendors answer in parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        text = content if isinstance(content, str) else ""
        finish = str(choice.get("finish_reason") or "")
        native = str(choice.get("native_finish_reason") or "")

        usage_raw = raw.get("usage") or {}
        prompt_details = usage_raw.get("prompt_tokens_details") or {}
        completion_details = usage_raw.get("completion_tokens_details") or {}
        cached = int(prompt_details.get("cached_tokens") or 0)
        cache_write = int(prompt_details.get("cache_write_tokens") or 0)
        prompt_tokens = int(usage_raw.get("prompt_tokens") or 0)
        usage = Usage(
            tokens_in=max(0, prompt_tokens - cached - cache_write),
            tokens_out=int(usage_raw.get("completion_tokens") or 0),
            tokens_cached=cached,
            tokens_cache_write=cache_write,
            tokens_reasoning=int(completion_details.get("reasoning_tokens") or 0),
        )
        # With the owner's own vendor key attached at OpenRouter ("bring your own key"),
        # "cost" is only OpenRouter's fee and the model's cost is reported beside it.
        cost = usage_raw.get("cost")
        upstream = (usage_raw.get("cost_details") or {}).get("upstream_inference_cost")
        byok = bool(usage_raw.get("is_byok"))
        if byok and isinstance(upstream, int | float):
            cost_usd = float(upstream) + (float(cost) if isinstance(cost, int | float) else 0.0)
        elif isinstance(cost, int | float):
            cost_usd = float(cost)
        elif self.price is not None:
            cost_usd = cost_of(self.price, usage)
        else:
            cost_usd = 0.0

        host = raw.get("provider")
        host = host if isinstance(host, str) else ""
        reasoned_unasked = self.told_not_to_reason and usage.tokens_reasoning > 0
        if reasoned_unasked and host and self.provider is not None:
            self.shunned[host] = time.monotonic() + SHUN_SECONDS

        stop = "end"
        if message.get("refusal") or finish == "content_filter" or native == "refusal":
            stop = "refusal"
        elif finish == "length":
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
            model=str(raw.get("model") or self.model),
            usage=usage,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            stop_reason=stop,
            request_id=str(raw.get("id")) if raw.get("id") else None,
            own_key=byok,
            host=host,
            reasoned_unasked=reasoned_unasked,
        )
