"""Target that fills a prompt template and sends it to an Anthropic model."""

import asyncio
import json
import time
from collections.abc import Sequence
from typing import Any

import anthropic
from anthropic.types import Message

from assayer.config import Config
from assayer.core.dataset import Case
from assayer.core.target import TargetOutput
from assayer.errors import TargetError
from assayer.storage import TargetInfo

PLACEHOLDER = "{input}"

# These would fail the same way for every case. Other API errors may be specific to one.
FATAL_ERRORS = (
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
    anthropic.NotFoundError,
    anthropic.PaymentRequiredError,
    anthropic.ContractSpendLimitReachedError,
    anthropic.EnforcedSpendLimitReachedError,
)


class PromptTarget:
    def __init__(
        self, info: TargetInfo, config: Config, client: anthropic.AsyncAnthropic | None = None
    ) -> None:
        if info.model is None:
            raise TargetError("A prompt: target needs a model")
        self._model = info.model
        self._timeout = config.timeout
        self._max_tokens = config.max_tokens
        path = config.resolve(info.ref)
        try:
            self._template = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise TargetError(f"Cannot read prompt {path}: {exc.strerror or exc}") from exc
        except UnicodeDecodeError as exc:
            raise TargetError(f"Prompt {path} is not valid UTF-8") from exc
        if PLACEHOLDER not in self._template:
            raise TargetError(f"Prompt {path} does not contain {PLACEHOLDER}")
        # Kept with the results, since the file may change between runs.
        self.info = info.model_copy(update={"template": self._template})

        self._client = client
        self._runner: asyncio.Runner | None = None
        self._succeeded = False
        self._fatal: str | None = None

    def estimate_tokens(self, cases: Sequence[Case]) -> int | None:
        # About 3 bytes per token: a rough figure, good enough to decide whether to go on.
        return sum(len(self._render(case.input).encode("utf-8")) for case in cases) // 3

    def call(self, value: Any) -> TargetOutput:
        if self._fatal is not None:
            return TargetOutput(None, f"Not sent, after an earlier error: {self._fatal}", 0)
        if self._runner is None:
            self._runner = asyncio.Runner()
        start = time.perf_counter()
        message: Message | None = None
        error: str | None = None
        try:
            message = self._runner.run(self._send(self._render(value)))
        except TimeoutError:
            error = f"Timeout after {self._timeout:g}s"
        except FATAL_ERRORS as exc:
            error = self._stop(_describe(exc))
        except anthropic.APIError as exc:
            error = _describe(exc)
        except anthropic.AnthropicError as exc:  # Credentials could not be loaded.
            error = self._stop(_describe(exc))
        except TypeError as exc:
            # How the SDK reports that it found no credentials at all.
            if "authentication method" not in str(exc):
                raise
            error = self._stop(
                "No Anthropic credentials found. Run 'ant auth login' or set ANTHROPIC_API_KEY "
                "in the MCP server's environment"
            )
        elapsed = round((time.perf_counter() - start) * 1000)
        if message is None:
            return TargetOutput(None, error, elapsed)

        self._succeeded = True
        return TargetOutput(
            output="".join(block.text for block in message.content if block.type == "text"),
            error=self._check_stop(message),
            latency_ms=elapsed,
            tokens_in=message.usage.input_tokens,
            tokens_out=message.usage.output_tokens,
        )

    def close(self) -> None:
        if self._runner is not None:
            if self._client is not None:
                self._runner.run(self._client.close())
            self._runner.close()
            self._runner = None

    def _render(self, value: Any) -> str:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return self._template.replace(PLACEHOLDER, text)

    async def _send(self, prompt: str) -> Message:
        # The SDK's own timeout applies per attempt. This one also covers its retries.
        async with asyncio.timeout(self._timeout):
            if self._client is None:
                self._client = anthropic.AsyncAnthropic(timeout=self._timeout)
            return await self._client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )

    def _stop(self, reason: str) -> str:
        """Abort the run, unless that would throw away outputs already paid for."""
        if not self._succeeded:
            raise TargetError(f"Cannot run the prompt with {self._model}: {reason}")
        self._fatal = reason
        return reason

    def _check_stop(self, message: Message) -> str | None:
        """Scoring a partial answer would be misleading, so report it as an error."""
        reason = message.stop_reason
        if reason in ("end_turn", "stop_sequence"):
            return None
        if reason == "max_tokens":
            return f"Output cut off at {self._max_tokens} tokens. Raise ASSAYER_MAX_TOKENS"
        if reason == "refusal":
            category = message.stop_details.category if message.stop_details else None
            return f"The model refused to answer (category: {category or 'none given'})"
        return f"Incomplete output (stop reason: {reason})"


def _describe(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"
