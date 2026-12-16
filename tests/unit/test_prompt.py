"""Run the real SDK against a fake HTTP transport."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx2
import pytest
from anthropic import AsyncAnthropic, DefaultAsyncHttpxClient

from assayer.config import Config
from assayer.core.dataset import Case
from assayer.core.prompt import PromptTarget
from assayer.core.runner import open_target
from assayer.errors import TargetError
from assayer.storage import TargetInfo

INFO = TargetInfo(type="prompt", ref="p.txt", model="claude-haiku-5-5")


def reply(text: str = "Hà Nội", stop_reason: str = "end_turn", **extra: Any) -> httpx2.Response:
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "x"},
            {"type": "text", "text": text},
        ],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 5},
        **extra,
    }
    return httpx2.Response(200, json=body)


def failure(status: int, kind: str) -> httpx2.Response:
    error = {"type": "error", "error": {"type": kind, "message": "no luck"}}
    return httpx2.Response(status, json=error, headers={"retry-after-ms": "1"})


class Api:
    """Answers each request with the next response, repeating the last one."""

    def __init__(self, *responses: httpx2.Response) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def make(
    config: Config, handler: Callable[..., Any], template: str = "Trả lời: {input}"
) -> PromptTarget:
    (config.project_root / "p.txt").write_text(template, encoding="utf-8")
    http = DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
    return PromptTarget(INFO, config, AsyncAnthropic(api_key="sk-secret", http_client=http))


def test_fills_the_template_and_reads_the_answer(config: Config) -> None:
    api = Api(reply())
    target = make(config, api)
    result = target.call("Thủ đô {x}?")
    target.call({"a": "é"})
    target.close()
    assert (result.output, result.error) == ("Hà Nội", None)
    assert (result.tokens_in, result.tokens_out) == (12, 5)
    assert target.info.template == "Trả lời: {input}"
    first, second = api.requests
    assert first["model"] == "claude-haiku-5-5"
    assert first["max_tokens"] == 16000
    assert first["messages"] == [{"role": "user", "content": "Trả lời: Thủ đô {x}?"}]
    assert second["messages"][0]["content"] == 'Trả lời: {"a": "é"}'


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (reply("Hà", "max_tokens"), "ASSAYER_MAX_TOKENS"),
        (
            reply(
                "Hà",
                "refusal",
                stop_details={"type": "refusal", "category": "cyber", "explanation": None},
            ),
            "refused to answer (category: cyber)",
        ),
        (reply("Hà", "pause_turn"), "pause_turn"),
    ],
)
def test_incomplete_answers_are_errors(
    config: Config, response: httpx2.Response, message: str
) -> None:
    target = make(config, Api(response))
    result = target.call("x")
    target.close()
    assert result.error is not None and message in result.error
    assert (result.output, result.tokens_out) == ("Hà", 5)


def test_temporary_errors_are_retried_then_recorded(config: Config) -> None:
    api = Api(failure(529, "overloaded_error"), reply())
    target = make(config, api)
    assert target.call("x").error is None
    assert len(api.requests) == 2
    target.close()

    target = make(config, Api(failure(529, "overloaded_error")))
    for _ in range(2):  # The run goes on: the next case is sent too.
        result = target.call("x")
        assert result.error is not None and "OverloadedError" in result.error
    target.close()


@pytest.mark.parametrize(
    ("status", "kind"),
    [(401, "authentication_error"), (403, "permission_error"), (404, "not_found_error")],
)
def test_permanent_error_aborts_the_run(config: Config, status: int, kind: str) -> None:
    target = make(config, Api(failure(status, kind)))
    with pytest.raises(TargetError, match="Cannot run the prompt") as info:
        target.call("x")
    target.close()
    assert "sk-secret" not in str(info.value)


def test_permanent_error_after_a_success_keeps_the_run(config: Config) -> None:
    api = Api(reply(), failure(401, "authentication_error"))
    target = make(config, api)
    results = [target.call("x") for _ in range(4)]
    target.close()
    assert results[0].output == "Hà Nội"
    assert results[1].error is not None and "AuthenticationError" in results[1].error
    assert results[3].error is not None and results[3].error.startswith("Not sent")
    assert len(api.requests) == 2


def test_bad_request_only_fails_the_case(config: Config) -> None:
    target = make(config, Api(failure(400, "invalid_request_error"), reply()))
    assert "BadRequestError" in (target.call("x").error or "")
    assert target.call("y").error is None
    target.close()


def test_timeout_covers_retries(config: Config) -> None:
    async def slow(request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(0.2)
        return failure(529, "overloaded_error")

    target = make(replace(config, timeout=0.3), slow)
    result = target.call("x")
    target.close()
    assert result.error == "Timeout after 0.3s"
    assert result.latency_ms < 2000


def test_missing_credentials(config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    for name in ("HOME", "USERPROFILE", "APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(config.project_root))
    (config.project_root / "p.txt").write_text("{input}")
    target = open_target("prompt:p.txt@claude-haiku-5-5", config)
    with pytest.raises(TargetError, match="ant auth login"):
        target.call("x")
    target.close()


def test_rejects_unusable_templates(config: Config) -> None:
    with pytest.raises(TargetError, match="Cannot read prompt"):
        PromptTarget(INFO, config)
    with pytest.raises(TargetError, match="does not contain"):
        make(config, Api(reply()), template="no placeholder")


def test_estimate(config: Config) -> None:
    target = make(config, Api(reply()), template="{input}")
    assert target.estimate_tokens([Case(id="a", input="x" * 300)] * 2) == 200
