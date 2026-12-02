"""Mocked tests for the read-only assistant tool loop."""

from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import httpx2
import pytest
from openai import APIStatusError, AuthenticationError, BadRequestError, RateLimitError

import impact_framework.agent as agent_module
from impact_framework.agent import agent_error_message, ask_agent


def test_calls_tool_and_returns_answer_with_evidence() -> None:
    client = Mock()
    tool_call = NS(
        id="call-1",
        function=NS(
            name="lookup_indicators", arguments='{"query":"community meetings"}'
        ),
    )
    first = NS(
        choices=[
            NS(
                message=NS(
                    tool_calls=[tool_call],
                    content=None,
                    model_dump=lambda **_: {"role": "assistant", "tool_calls": []},
                )
            )
        ]
    )
    second = NS(
        choices=[NS(message=NS(tool_calls=None, content="KA-P04-R06 covers meetings."))]
    )
    client.chat.completions.create.side_effect = [first, second]
    result = ask_agent(
        "Which indicator covers community meetings?",
        [],
        client,
        "mock",
    )
    assert "KA-P04-R06" in result
    messages = client.chat.completions.create.call_args_list[1].kwargs["messages"]
    assert any(item.get("role") == "tool" for item in messages)


def test_reports_missing_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(agent_module, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        ask_agent("question", [])


def test_reads_local_env_with_default_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = tmp_path / ".env"
    settings.write_text("OPENAI_API_KEY=synthetic-key\n", encoding="utf-8")
    monkeypatch.setattr(agent_module, "ENV_FILE", settings)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    client = Mock()
    client.chat.completions.create.return_value = NS(
        choices=[NS(message=NS(tool_calls=None, content="Synthetic response"))]
    )
    assert ask_agent("Question", [], client=client) == "Synthetic response"
    assert client.chat.completions.create.call_args.kwargs["model"] == "gpt-4.1-mini"


def test_power_shell_model_overrides_local_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = tmp_path / ".env"
    settings.write_text("OPENAI_MODEL=file-model\n", encoding="utf-8")
    monkeypatch.setattr(agent_module, "ENV_FILE", settings)
    monkeypatch.setenv("OPENAI_MODEL", "shell-model")
    client = Mock()
    client.chat.completions.create.return_value = NS(
        choices=[NS(message=NS(tool_calls=None, content="Synthetic response"))]
    )
    ask_agent("Question", [], client=client)
    assert client.chat.completions.create.call_args.kwargs["model"] == "shell-model"


def test_tool_loop_is_bounded() -> None:
    client = Mock()
    call = NS(id="call", function=NS(name="meeting_counts", arguments="{}"))
    client.chat.completions.create.return_value = NS(
        choices=[
            NS(
                message=NS(
                    tool_calls=[call],
                    content=None,
                    model_dump=lambda **_: {"role": "assistant", "tool_calls": []},
                )
            )
        ]
    )
    with pytest.raises(RuntimeError, match="limit"):
        ask_agent("Count meetings in Demo Village", [], client, "mock")
    assert client.chat.completions.create.call_count == 3


def test_count_tool_uses_selected_report_evidence() -> None:
    client = Mock()
    call = NS(id="count-1", function=NS(name="meeting_counts", arguments="{}"))
    client.chat.completions.create.return_value = NS(
        choices=[
            NS(
                message=NS(
                    tool_calls=[call],
                    content=None,
                    model_dump=lambda **_: {"role": "assistant", "tool_calls": []},
                )
            )
        ]
    )
    reports = [
        {
            "record_id": "DEMO-1",
            "english_translation": "A meeting was held in Demo Village.",
            "activity_details": {
                "activity_status": "completed",
                "verified_event_count": 1,
                "meeting_evidence": {
                    "event_reference": "event-1",
                    "completion": "Held in Demo Village",
                    "climate": "Climate topic discussed",
                    "capacity": "Group planning practised",
                },
            },
        }
    ]
    answer = ask_agent("How many meetings are recorded?", reports, client, "mock")
    assert "1 report mentions meetings" in answer
    assert "DEMO-1" in answer
    assert "1 distinct meeting meets the framework's" in answer
    assert client.chat.completions.create.call_args.kwargs["tool_choice"] == {
        "type": "function",
        "function": {"name": "meeting_counts"},
    }


def test_recorded_meetings_are_not_conflated_with_supported_count() -> None:
    client = Mock()
    call = NS(id="count-1", function=NS(name="meeting_counts", arguments="{}"))
    client.chat.completions.create.return_value = NS(
        choices=[
            NS(
                message=NS(
                    tool_calls=[call],
                    content=None,
                    model_dump=lambda **_: {"role": "assistant", "tool_calls": []},
                )
            )
        ]
    )
    reports = [
        {
            "record_id": "DEMO-1",
            "english_translation": "A meeting was held.",
            "activity_details": {"verified_event_count": None},
        }
    ]
    answer = ask_agent("How many meetings are recorded?", reports, client, "mock")
    assert "1 report mentions meetings" in answer
    assert "0 distinct meetings meet the framework's" in answer
    assert "total number of distinct meetings is unknown" in answer


@pytest.mark.parametrize(
    ("error_type", "status", "expected"),
    [
        (AuthenticationError, 401, "API key"),
        (BadRequestError, 400, "tool calls"),
        (RateLimitError, 429, "billing and limits"),
    ],
)
def test_api_errors_show_safe_guidance(
    error_type: type[APIStatusError], status: int, expected: str
) -> None:
    request = httpx2.Request("POST", "https://example.test/v1/chat/completions")
    response = httpx2.Response(status, request=request)
    error = error_type(message="PRIVATE REPORT TEXT", response=response, body=None)
    message = agent_error_message(error)
    assert expected in message
    assert "PRIVATE REPORT TEXT" not in message
