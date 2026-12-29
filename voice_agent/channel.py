"""The "phone line". A text simulation: scripted customers for test cases, or a person at the keyboard.

A real deployment would swap this for a telephony adapter (Twilio/Exotel webhooks: play TTS, collect
DTMF or speech-to-text). The agents only use these three methods, so they would not change.
"""
from __future__ import annotations

from typing import Protocol

from . import mock_data


class Channel(Protocol):
    def menu(self, visit_id: str, prompt: str) -> str | None:
        """Play the prompt, return the key pressed / words spoken, or None if no answer."""

    def ask(self, visit_id: str, question: str) -> str | None:
        """Ask a free-text question and return the reply (None = silence)."""

    def say(self, visit_id: str, text: str) -> None:
        """Say something that needs no reply."""


class ScriptedChannel:
    """Plays back the customer behaviour in mock_data.SCRIPTS (deterministic)."""

    def __init__(self, scripts: dict[str, dict] | None = None):
        src = scripts or mock_data.SCRIPTS
        self._rings = {k: list(v.get("rings", [])) for k, v in src.items()}
        self._replies = {k: list(v.get("replies", [])) for k, v in src.items()}

    def menu(self, visit_id: str, prompt: str) -> str | None:
        q = self._rings.get(visit_id, [])
        return q.pop(0) if q else None

    def ask(self, visit_id: str, question: str) -> str | None:
        q = self._replies.get(visit_id, [])
        return q.pop(0) if q else None

    def say(self, visit_id: str, text: str) -> None:
        pass


class ConsoleChannel:
    """Interactive mode: you play the customer. Empty input at the menu = no answer."""

    def menu(self, visit_id: str, prompt: str) -> str | None:
        print(f"  AGENT: {prompt}")
        reply = input("  YOU (key 1/2/3, or speak; Enter = no answer): ").strip()
        return reply or None

    def ask(self, visit_id: str, question: str) -> str | None:
        print(f"  AGENT: {question}")
        reply = input("  YOU: ").strip()
        return reply or None

    def say(self, visit_id: str, text: str) -> None:
        print(f"  AGENT: {text}")
