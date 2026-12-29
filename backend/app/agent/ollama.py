"""A local LLM through Ollama on this computer. Nothing it reads leaves the machine.

Docs: https://docs.ollama.com/api/chat
"""
import json
import os
import uuid

import httpx

from app.agent.base import AgentError, Reply
from app.agent.gemini import INSTRUCTIONS, tool_declarations

URL = "http://127.0.0.1:11434"
CHECK_TIMEOUT = 1    # seconds; the page asks for the status often
ANSWER_TIMEOUT = 120  # a local model may have to load first
CONTEXT = 8192       # tokens; Ollama's own default can cut off a full inbox

# Small models need the common steps spelled out.
STEPS = """
Steps for common requests:
- "Send <file> to <person>": call share_file once. send_email cannot attach a file.
- "Summarise my inbox": call read_emails without email_ids, then call read_emails again with every ID it returned, then summarise what each email says.
- "Summarise the email from <person>": call read_emails without email_ids to find its ID, then read_emails with that ID. Never invent an ID.
Always call a tool before you answer."""


class OllamaAgent:
    name = "ollama"

    def __init__(self, client: httpx.Client | None = None):
        # trust_env is off so that a proxy setting cannot carry the data elsewhere.
        self._client = client or httpx.Client(base_url=URL, timeout=ANSWER_TIMEOUT, trust_env=False)
        self._model = ""

    @property
    def label(self) -> str:
        return f"Local LLM ({self._model})" if self._model else "Local LLM (Ollama)"

    def status(self) -> tuple[bool, str]:
        """Whether it can be used now, and the model or the reason why not."""
        wanted = os.environ.get("OLLAMA_MODEL", "").strip()
        try:
            response = self._client.get("/api/tags", timeout=CHECK_TIMEOUT)
            response.raise_for_status()
            # Ollama also lists cloud models, which would send the data away.
            models = [m for m in response.json()["models"] if not m.get("remote_host")]
            if wanted:
                models = [m for m in models if m["name"] in (wanted, f"{wanted}:latest")]
                if not models:
                    return False, f"{wanted} is not installed"
            model = next((m["name"] for m in models if self._has_tools(m)), None)
        except httpx.HTTPError:
            return False, "offline"
        except (ValueError, KeyError, TypeError, AttributeError):
            return False, "gave an answer that could not be read"
        if model is None:
            return False, "no installed model supports tools"
        self._model = model
        return True, model

    def _has_tools(self, model: dict) -> bool:
        capabilities = model.get("capabilities")
        if capabilities is None:  # older versions of Ollama
            response = self._client.post("/api/show", json={"model": model["name"]}, timeout=CHECK_TIMEOUT)
            response.raise_for_status()
            capabilities = response.json().get("capabilities") or []
        return "tools" in capabilities

    def next(self, messages: list[dict]) -> Reply:
        if not self._model:
            ready, detail = self.status()
            if not ready:
                raise AgentError(f"The local LLM cannot be used: {detail}")
        tools = [{"type": "function", "function": {k: t[k] for k in ("name", "description", "parameters")}}
                 for t in tool_declarations()]
        body = {"model": self._model, "stream": False, "tools": tools, "messages": _history(messages),
                "options": {"temperature": 0, "num_ctx": CONTEXT}}
        try:
            response = self._client.post("/api/chat", json=body)
        except httpx.TimeoutException:
            raise AgentError("The local LLM did not answer in time") from None
        except httpx.HTTPError:
            raise AgentError("Ollama is offline. Start it, or choose another agent") from None
        if response.status_code != 200:
            raise AgentError(f"Ollama returned an error ({response.status_code})")
        try:
            message = response.json()["message"]
            text = message.get("content") or ""
            calls = [{"id": uuid.uuid4().hex[:12], "name": c["function"]["name"], "args": _arguments(c["function"])}
                     for c in message.get("tool_calls") or []]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise AgentError("The local LLM sent a reply that could not be read") from None
        if not calls and not text:
            raise AgentError("The local LLM sent an empty reply")
        return Reply(text, calls)


def _arguments(function: dict) -> dict:
    """Small models write [] or null for an option they mean to leave out."""
    return {k: v for k, v in (function.get("arguments") or {}).items() if v is not None and v != []}


def _history(messages: list[dict]) -> list[dict]:
    history = [{"role": "system", "content": INSTRUCTIONS + STEPS}]
    for message in messages:
        if message["role"] == "tool":
            history.append({"role": "tool", "tool_name": message["name"],
                            "content": json.dumps(message["result"], ensure_ascii=False)})
        else:
            calls = [{"function": {"name": c["name"], "arguments": c["args"]}} for c in message.get("calls") or []]
            history.append({"role": message["role"], "content": message["text"]} | ({"tool_calls": calls} if calls else {}))
    return history
