"""The agents a person can choose from while the app is running.

Choosing one changes only who proposes tool calls. Every call still goes
through the same proxy, and the app never changes agent by itself.
"""
from app import config, public
from app.agent.base import Agent
from app.agent.ollama import OllamaAgent
from app.agent.scripted import CompromisedAgent, ScriptedAgent


class Unavailable(Exception):
    """This agent cannot be used now. The message is safe to show."""


def options() -> list[dict]:
    """Every choice, with the reason if it cannot be used now."""
    if public.on():
        return [{"name": "scripted", "label": ScriptedAgent.label, "available": True, "detail": ""}]
    gemini = config.gemini_agent()
    local, detail = OllamaAgent().status()
    return [
        {"name": "gemini", "label": gemini.label if gemini else "Gemini", "available": bool(gemini),
         "detail": "" if gemini else "no API key"},
        {"name": "ollama", "label": f"Local LLM ({detail})" if local else "Local LLM (Ollama)", "available": local,
         "detail": "" if local else detail},
        {"name": "scripted", "label": ScriptedAgent.label, "available": True, "detail": ""},
        {"name": "compromised", "label": CompromisedAgent.label, "available": True, "detail": ""},
    ]


def choose(name: str) -> Agent:
    """The named agent, or Unavailable. Never a substitute."""
    if public.on() and name != "scripted":
        raise Unavailable("Only the scripted agent works in the public demo")
    if name == "ollama":
        agent = OllamaAgent()
        ready, detail = agent.status()
        if not ready:
            raise Unavailable(f"The local LLM cannot be used: {detail}")
        return agent
    agent = find(name)
    if agent is None:
        raise Unavailable("Gemini needs GEMINI_API_KEY in .env" if name == "gemini" else "There is no such agent")
    return agent


def find(name: str) -> Agent | None:
    """The named agent without checking that it answers, to finish a task it started."""
    if public.on() and name not in ("scripted", "compromised"):  # the simulated attacks are scripted too
        return None
    if name == "gemini":
        return config.gemini_agent()
    kind = {"ollama": OllamaAgent, "scripted": ScriptedAgent, "compromised": CompromisedAgent}.get(name)
    return kind() if kind else None
