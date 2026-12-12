"""Fixed diagnostics shared by native executor adapters (AD-3, AD-4)."""

from dataclasses import dataclass


@dataclass
class NativeOutcome(Exception):
    status: str
    diagnostic: str
