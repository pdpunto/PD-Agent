"""Codex CLI adapter: run PD Agent on a ChatGPT subscription, without an API key.

Codex is used only as the reasoning engine. It runs read-only in an empty
scratch directory and answers each turn with the tool calls PD Agent should
execute; PD Agent keeps sole authority over tools, builds and validation.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from pd_agent.core import AgentRequest, AgentResponse, ModelProvider, ToolCall
from pd_agent.core.errors import ConfigurationError, ProviderError
from pd_agent.providers.recovery import ProviderRecoveryAdapter, ProviderRecoveryCapabilities
from pd_agent.reporting.redaction import json_ready

DEFAULT_CODEX_MODEL = "gpt-6-luna"

RESPONSE_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["message", "tool_calls"],
    "properties": {
        "message": {"type": ["string", "null"]},
        "tool_calls": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "arguments_json"],
                "properties": {"name": {"type": "string"}, "arguments_json": {"type": "string"}},
            },
        },
    },
}

ENGINE_INSTRUCTIONS = """You are the reasoning engine of PD Agent, an autonomous Fabric mod builder.
You cannot see the project yourself: never run shell commands and never read local files.
You act only through the PD Agent tools listed below; PD Agent executes them and returns the results.
Those tools are always available, even though your own sandbox is read-only: you use them by
returning tool_calls, never by running anything. Never claim that a listed tool is unavailable.
PD Agent compiles, packages and tests the mod by itself after you change files; there is no
build tool to call. Its validation feedback tells you exactly what is still missing.
Work in as few turns as possible: put every file you can already write in the same turn, as
many tool_calls, and use the exact paths, identifiers and names required by the task contract
and the validation feedback.
Answer every turn with one JSON object:
- "message": short reasoning or final summary for this turn (or null);
- "tool_calls": the tool calls to execute now, each with "name" and "arguments_json",
  a JSON object string that matches that tool's input schema exactly.
Return an empty "tool_calls" list only when the task is finished."""

Runner = Callable[[Sequence[str], str, Path, float], "subprocess.CompletedProcess[str]"]


def _default_runner(command: Sequence[str], prompt: str, cwd: Path, timeout: float) -> "subprocess.CompletedProcess[str]":
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return subprocess.run(
        list(command), input=prompt, cwd=str(cwd), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout, creationflags=creationflags,
    )


class CodexCliProvider(ProviderRecoveryAdapter, ModelProvider):
    """Translate PD Agent turns into stateless `codex exec` calls."""

    def __init__(
        self,
        model: str | None = None,
        *,
        executable: str | None = None,
        timeout_seconds: float = 600.0,
        runner: Runner | None = None,
        max_attempts: int = 3,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self.max_attempts = max_attempts
        self.model = model or DEFAULT_CODEX_MODEL
        self.executable = executable or shutil.which("codex")
        if not self.executable:
            raise ConfigurationError("codex CLI was not found; install Codex and sign in with ChatGPT")
        self.timeout_seconds = timeout_seconds
        self._runner = runner or _default_runner
        self._calls = 0

    def __repr__(self) -> str:
        return f"CodexCliProvider(model={self.model!r}, timeout_seconds={self.timeout_seconds!r})"

    def recovery_capabilities(self) -> ProviderRecoveryCapabilities:
        return ProviderRecoveryCapabilities.none("codex")

    def execute(self, request: AgentRequest) -> AgentResponse:
        # Codex now and then answers with malformed JSON or exits early; one bad
        # answer must not end the whole run, so retryable failures are retried.
        for attempt in range(1, self.max_attempts + 1):
            try:
                return self._execute_once(request)
            except ProviderError as error:
                if not error.retryable or attempt == self.max_attempts:
                    raise
        raise AssertionError("unreachable")

    def _execute_once(self, request: AgentRequest) -> AgentResponse:
        model = str(request.model_config.get("model") or self.model)
        prompt = self.build_prompt(request)
        with tempfile.TemporaryDirectory(prefix="pd-agent-codex-") as scratch:
            root = Path(scratch)
            workdir = root / "empty"
            workdir.mkdir()
            schema_path = root / "schema.json"
            output_path = root / "last-message.json"
            schema_path.write_text(json.dumps(RESPONSE_SCHEMA), encoding="utf-8")
            command = (
                self.executable, "exec", "-m", model, "--sandbox", "read-only", "--skip-git-repo-check",
                "--ephemeral", "--output-schema", str(schema_path), "-o", str(output_path), "-",
            )
            try:
                completed = self._runner(command, prompt, workdir, self.timeout_seconds)
            except subprocess.TimeoutExpired:
                raise ProviderError("codex exec timed out", kind="timeout", provider="codex", retryable=True) from None
            except OSError as exc:
                raise ProviderError(f"codex exec could not start: {exc}", kind="transport", provider="codex") from None
            raw = output_path.read_text(encoding="utf-8") if output_path.is_file() else ""
        if completed.returncode != 0 or not raw.strip():
            tail = (completed.stderr or completed.stdout or "")[-2000:]
            raise ProviderError(
                "codex exec failed", kind="provider", provider="codex",
                retryable=completed.returncode != 0, details={"returncode": completed.returncode, "output_tail": tail},
            )
        self._calls += 1
        return self.parse_response(raw, model=model, call_index=self._calls)

    @staticmethod
    def build_prompt(request: AgentRequest) -> str:
        sections: list[str] = [ENGINE_INSTRUCTIONS]
        system = [m.content for m in request.messages if m.role.strip().lower() in {"system", "developer"} and m.content]
        if system:
            sections.append("## PD Agent instructions\n" + "\n\n".join(system))
        tools = [
            {"name": tool.get("name"), "description": tool.get("description"),
             "input_schema": tool.get("input_schema", tool.get("parameters", {}))}
            for tool in request.tools
        ]
        sections.append("## Tools\n" + json.dumps(json_ready(tools), ensure_ascii=False, indent=1))
        conversation = [
            f"[{m.role.strip().lower()}]\n{m.content}"
            for m in request.messages
            if m.role.strip().lower() not in {"system", "developer"} and m.content
        ]
        if conversation:
            sections.append("## Conversation\n" + "\n\n".join(conversation))
        if request.tool_calls:
            calls = [{"call_id": c.call_id, "name": c.tool_name, "arguments": dict(c.arguments)} for c in request.tool_calls]
            sections.append("## Your previous tool calls\n" + json.dumps(json_ready(calls), ensure_ascii=False, indent=1))
        if request.tool_results:
            results = [r.to_dict() for r in request.tool_results]
            sections.append("## Tool results\n" + json.dumps(json_ready(results), ensure_ascii=False, indent=1))
        sections.append("Decide the next step now and answer with the JSON object.")
        return "\n\n".join(sections)

    @staticmethod
    def parse_response(raw: str, *, model: str, call_index: int) -> AgentResponse:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProviderError("codex returned invalid JSON", kind="protocol", provider="codex", retryable=True) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("tool_calls"), list):
            raise ProviderError("codex response does not match the schema", kind="protocol", provider="codex", retryable=True)
        calls: list[ToolCall] = []
        for index, item in enumerate(payload["tool_calls"]):
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                raise ProviderError("codex tool call is malformed", kind="protocol", provider="codex", retryable=True)
            try:
                arguments = json.loads(item.get("arguments_json") or "{}")
            except json.JSONDecodeError as exc:
                raise ProviderError("codex tool arguments are not JSON", kind="protocol", provider="codex", retryable=True) from exc
            if not isinstance(arguments, dict):
                raise ProviderError("codex tool arguments must be an object", kind="protocol", provider="codex", retryable=True)
            calls.append(ToolCall(call_id=f"codex-{call_index}-{index}", tool_name=item["name"], arguments=arguments))
        message = payload.get("message")
        return AgentResponse(
            assistant_message=message if isinstance(message, str) and message.strip() else None,
            tool_calls=tuple(calls),
            provider_metadata={"provider": "codex", "model": model},
        )


__all__ = ["CodexCliProvider", "DEFAULT_CODEX_MODEL", "RESPONSE_SCHEMA"]
