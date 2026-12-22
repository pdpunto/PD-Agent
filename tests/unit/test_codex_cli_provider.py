from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from pd_agent.bootstrap import create_provider
from pd_agent.config import load_config
from pd_agent.core import AgentMessage, AgentRequest, ToolCall, ToolResult, ToolResultStatus
from pd_agent.core.errors import ProviderError
from pd_agent.providers.codex_cli_provider import CodexCliProvider


class FakeCodex:
    def __init__(self, answer: object | None, returncode: int = 0) -> None:
        self.answer = answer
        self.returncode = returncode
        self.calls: list[dict[str, object]] = []

    def __call__(self, command, prompt, cwd: Path, timeout):
        self.calls.append({"command": list(command), "prompt": prompt, "cwd": cwd, "files": sorted(p.name for p in cwd.iterdir())})
        output = Path(command[command.index("-o") + 1])
        if self.answer is not None:
            output.write_text(self.answer if isinstance(self.answer, str) else json.dumps(self.answer), encoding="utf-8")
        return subprocess.CompletedProcess(command, self.returncode, stdout="", stderr="boom" if self.returncode else "")


def _request() -> AgentRequest:
    return AgentRequest(
        messages=(AgentMessage(role="system", content="Build the mod."), AgentMessage(role="user", content="Add a ruby pickaxe.")),
        tool_calls=(ToolCall(call_id="codex-1-0", tool_name="read_file", arguments={"path": "a.java"}),),
        tool_results=(ToolResult(call_id="codex-1-0", tool_name="read_file", status=ToolResultStatus.SUCCESS, output="class A {}"),),
        tools=({"name": "write_file", "description": "Write a file", "input_schema": {"type": "object"}},),
    )


def test_tool_calls_are_parsed_and_codex_runs_read_only_in_an_empty_directory() -> None:
    fake = FakeCodex({"message": "writing", "tool_calls": [{"name": "write_file", "arguments_json": json.dumps({"path": "B.java", "content": "x"})}]})
    provider = CodexCliProvider(model="gpt-6-luna", executable="codex", runner=fake)

    response = provider.execute(_request())

    assert response.assistant_message == "writing"
    assert [(c.tool_name, dict(c.arguments)) for c in response.tool_calls] == [("write_file", {"path": "B.java", "content": "x"})]
    assert response.tool_calls[0].call_id == "codex-1-0"
    command = fake.calls[0]["command"]
    assert command[command.index("--sandbox") + 1] == "read-only"
    assert command[command.index("-m") + 1] == "gpt-6-luna"
    assert "--ephemeral" in command and command[-1] == "-"
    assert fake.calls[0]["files"] == []


def test_prompt_carries_instructions_tools_conversation_and_last_results() -> None:
    prompt = CodexCliProvider.build_prompt(_request())
    for fragment in ("never run shell commands", "Build the mod.", "Add a ruby pickaxe.", '"write_file"', "class A {}", '"read_file"'):
        assert fragment in prompt


def test_finishing_turn_has_no_tool_calls() -> None:
    provider = CodexCliProvider(executable="codex", runner=FakeCodex({"message": "done", "tool_calls": []}))
    response = provider.execute(_request())
    assert response.tool_calls == () and response.assistant_message == "done"


@pytest.mark.parametrize(
    "answer",
    [
        "not json",
        {"message": None},
        {"message": None, "tool_calls": [{"name": "write_file", "arguments_json": "{broken"}]},
        {"message": None, "tool_calls": [{"name": "write_file", "arguments_json": "[1]"}]},
    ],
)
def test_malformed_answers_are_retryable_protocol_errors(answer: object) -> None:
    provider = CodexCliProvider(executable="codex", runner=FakeCodex(answer))
    with pytest.raises(ProviderError) as error:
        provider.execute(_request())
    assert error.value.kind == "protocol" and error.value.retryable


def test_failed_exec_is_a_provider_error_with_output_tail() -> None:
    provider = CodexCliProvider(executable="codex", runner=FakeCodex(None, returncode=1))
    with pytest.raises(ProviderError) as error:
        provider.execute(_request())
    assert error.value.provider == "codex" and error.value.details["output_tail"] == "boom"


def test_timeout_is_retryable() -> None:
    def runner(command, prompt, cwd, timeout):
        raise subprocess.TimeoutExpired(command, timeout)

    with pytest.raises(ProviderError) as error:
        CodexCliProvider(executable="codex", runner=runner).execute(_request())
    assert error.value.kind == "timeout" and error.value.retryable


def test_bootstrap_creates_codex_provider_without_any_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda name: "C:/codex/codex.exe")
    provider = create_provider(load_config({"PD_AGENT_PROVIDER": "codex"}))
    assert isinstance(provider, CodexCliProvider)
    assert provider.model == "gpt-6-luna"


class _SequenceCodex(FakeCodex):
    def __init__(self, answers: list[object]) -> None:
        super().__init__(None)
        self.answers = answers

    def __call__(self, command, prompt, cwd: Path, timeout):
        self.answer = self.answers[min(len(self.calls), len(self.answers) - 1)]
        return super().__call__(command, prompt, cwd, timeout)


def test_one_malformed_answer_is_retried_instead_of_ending_the_run() -> None:
    good = {"message": "ok", "tool_calls": [{"name": "read_file", "arguments_json": json.dumps({"path": "A.java"})}]}
    fake = _SequenceCodex([{"message": None, "tool_calls": [{"name": "write_file", "arguments_json": "{broken"}]}, good])

    response = CodexCliProvider(executable="codex", runner=fake).execute(_request())

    assert len(fake.calls) == 2 and response.assistant_message == "ok"


def test_retries_stop_after_max_attempts() -> None:
    fake = _SequenceCodex(["not json"])

    with pytest.raises(ProviderError):
        CodexCliProvider(executable="codex", runner=fake, max_attempts=3).execute(_request())

    assert len(fake.calls) == 3
