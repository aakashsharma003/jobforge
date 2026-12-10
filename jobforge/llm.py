"""One interface over every AI provider.

Claude goes through the official `anthropic` SDK. Every other provider (OpenAI, Groq, Gemini, OpenRouter, DeepSeek,
Ollama) speaks OpenAI's chat-completions protocol and goes through the `openai` SDK with its own base URL.

Two operations cover the whole platform:
- `LLM.json(...)`: one call that returns an object following a JSON schema (parsing, ranking, tailoring).
- `LLM.conversation(...)`: a tool-calling conversation (the browser agent). Each backend keeps its history in its own
  native format, so nothing is lost between turns (Claude's thinking blocks must be passed back unchanged).
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

from jobforge.config import Config, Provider

MAX_TOKENS = 16000


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class Turn:
    text: str
    calls: list[ToolCall]


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def add(self, i: int, o: int) -> None:
        self.input_tokens += i or 0
        self.output_tokens += o or 0
        self.calls += 1


class LLMError(Exception):
    pass


def _json_from_text(text: str) -> dict[str, Any]:
    """The JSON object in a reply; models without schema enforcement sometimes wrap it in a code fence."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise LLMError(f"the model did not return JSON: {text[:200]!r}")
    return json.loads(text[start : end + 1])


class Conversation:
    """A tool-calling conversation. Subclasses keep native history."""

    def user(self, content: str, image_png_b64: str | None = None) -> None:
        raise NotImplementedError

    def step(self) -> Turn:
        raise NotImplementedError

    def results(self, results: list[tuple[str, str]]) -> None:
        """Answers to the calls of the last turn, as (call id, text), in the same order."""
        raise NotImplementedError


class LLM:
    def __init__(self, cfg: Config):
        self.spec: Provider = cfg.provider_spec()
        self.model = cfg.model or self.spec.model
        self.fast_model = cfg.fast_model or self.spec.fast_model
        self.effort = cfg.effort
        self.usage = Usage()
        key = os.environ.get(self.spec.key_env, "") if self.spec.key_env else "ollama"
        if self.spec.key_env and not key:
            raise LLMError(f"{self.spec.key_env} is not set")
        base_url = cfg.base_url or self.spec.base_url
        if self.spec.kind == "anthropic":
            import anthropic

            self._client = anthropic.Anthropic(api_key=key, max_retries=4, **({"base_url": base_url} if base_url else {}))
        else:
            from openai import OpenAI

            self._client = OpenAI(api_key=key, base_url=base_url, max_retries=4, timeout=180)

    @property
    def name(self) -> str:
        return f"{self.spec.name}:{self.model}"

    # ---- one structured answer -------------------------------------------------------------------------------
    def json(self, system: str, user: str, schema: dict[str, Any], fast: bool = True) -> dict[str, Any]:
        model = self.fast_model if fast else self.model
        if self.spec.kind == "anthropic":
            out_cfg: dict[str, Any] = {"format": {"type": "json_schema", "schema": schema}}
            if self.effort:
                out_cfg["effort"] = self.effort
            resp = self._client.messages.create(
                model=model, max_tokens=MAX_TOKENS, system=system,
                messages=[{"role": "user", "content": user}], output_config=out_cfg,
            )
            self.usage.add(resp.usage.input_tokens, resp.usage.output_tokens)
            if resp.stop_reason == "refusal":
                raise LLMError("the model declined this request")
            text = next((b.text for b in resp.content if b.type == "text"), "")
            return json.loads(text)
        # OpenAI-compatible: JSON mode is the widely supported option; the schema goes in the prompt.
        import openai

        prompt = f"{system}\n\nReply with one JSON object only, matching this JSON schema:\n{json.dumps(schema)}"
        last: Exception | None = None
        # A model's malformed JSON is refused by some gateways (Groq: 400 json_validate_failed): try again, then
        # without JSON mode, before giving up on this call only.
        for json_mode in (True, True, False):
            try:
                resp = self._client.chat.completions.create(
                    model=model,
                    messages=[{"role": "system", "content": prompt}, {"role": "user", "content": user}],
                    **({"response_format": {"type": "json_object"}} if json_mode else {}),
                )
                if resp.usage:
                    self.usage.add(resp.usage.prompt_tokens, resp.usage.completion_tokens)
                return _json_from_text(resp.choices[0].message.content or "")
            except (openai.BadRequestError, LLMError, json.JSONDecodeError) as error:
                last = error
            except openai.APIStatusError as error:  # 413/429 and the like: retrying the same request will not help
                raise LLMError(f"{error.status_code}: {str(error)[:300]}") from error
        raise LLMError(f"no valid JSON after 3 tries: {str(last)[:200]}")

    # ---- tool-calling conversation ---------------------------------------------------------------------------
    def conversation(self, system: str, tools: list[dict[str, Any]]) -> Conversation:
        if self.spec.kind == "anthropic":
            return _AnthropicConversation(self, system, tools)
        return _OpenAIConversation(self, system, tools)


@dataclass
class _AnthropicConversation(Conversation):
    llm: LLM
    system: str
    tools: list[dict[str, Any]]
    messages: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._tools = [
            {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in self.tools
        ]

    def user(self, content: str, image_png_b64: str | None = None) -> None:
        blocks: list[dict[str, Any]] = []
        if image_png_b64:
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image_png_b64}})
        blocks.append({"type": "text", "text": content})
        self.messages.append({"role": "user", "content": blocks})

    def step(self) -> Turn:
        kwargs: dict[str, Any] = {}
        if self.llm.effort:
            kwargs["output_config"] = {"effort": self.llm.effort}
        resp = self.llm._client.messages.create(
            model=self.llm.model, max_tokens=MAX_TOKENS, system=self.system,
            tools=self._tools, messages=self.messages, **kwargs,
        )
        self.llm.usage.add(resp.usage.input_tokens, resp.usage.output_tokens)
        if resp.stop_reason == "refusal":
            raise LLMError("the model declined to continue")
        # The whole content goes back, thinking blocks included.
        self.messages.append({"role": "assistant", "content": resp.content})
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, dict(b.input or {})) for b in resp.content if b.type == "tool_use"]
        return Turn(text, calls)

    def results(self, results: list[tuple[str, str]]) -> None:
        self.messages.append({
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": cid, "content": text} for cid, text in results],
        })


@dataclass
class _OpenAIConversation(Conversation):
    llm: LLM
    system: str
    tools: list[dict[str, Any]]
    messages: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.messages.append({"role": "system", "content": self.system})
        self._tools = [{"type": "function", "function": t} for t in self.tools]

    def user(self, content: str, image_png_b64: str | None = None) -> None:
        if image_png_b64:
            self.messages.append({"role": "user", "content": [
                {"type": "text", "text": content},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_png_b64}"}},
            ]})
        else:
            self.messages.append({"role": "user", "content": content})

    def step(self) -> Turn:
        resp = self.llm._client.chat.completions.create(model=self.llm.model, messages=self.messages, tools=self._tools)
        if resp.usage:
            self.llm.usage.add(resp.usage.prompt_tokens, resp.usage.completion_tokens)
        msg = resp.choices[0].message
        entry: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
        calls: list[ToolCall] = []
        if msg.tool_calls:
            # Sent back as received: Gemini needs its extra fields (extra_content.google.thought_signature) or says 400.
            entry["tool_calls"] = [c.model_dump(exclude_none=True) for c in msg.tool_calls]
            for c in msg.tool_calls:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {"_invalid_json": c.function.arguments}
                calls.append(ToolCall(c.id, c.function.name, args if isinstance(args, dict) else {}))
        self.messages.append(entry)
        return Turn(msg.content or "", calls)

    def results(self, results: list[tuple[str, str]]) -> None:
        for cid, text in results:
            self.messages.append({"role": "tool", "tool_call_id": cid, "content": text})
