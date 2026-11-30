"""Shared types and interactive CLI helpers for Ricart–Agrawala."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto


class State(Enum):
    """Possible states of a process in the Ricart–Agrawala algorithm."""

    RELEASED = auto()
    WANTED = auto()
    HELD = auto()


class MsgType(Enum):
    """Message types exchanged between processes."""

    REQUEST = "REQUEST"
    REPLY = "REPLY"


@dataclass(frozen=True)
class CSRequest:
    """A user-scheduled request for a process to enter the critical section."""

    process_id: int  # 1-based (1..N)
    request_time: int


def parse_process_id(raw: str, num_processes: int) -> int:
    """Parse 'P1'..'PN' or '1'..'N' into a 1-based integer process ID."""
    cleaned = raw.strip().upper()
    if cleaned.startswith("P"):
        cleaned = cleaned[1:]
    if not cleaned.isdigit():
        raise ValueError(f"Expected P1..P{num_processes}, got '{raw}'.")
    pid = int(cleaned)
    if not (1 <= pid <= num_processes):
        raise ValueError(f"Process ID must be between P1 and P{num_processes}.")
    return pid


def prompt_int(prompt: str, min_value: int, default: int | None = None) -> int:
    """Prompt the user for an integer >= min_value."""
    while True:
        raw = input(prompt).strip()
        if not raw and default is not None:
            return default
        try:
            val = int(raw)
            if val < min_value:
                print(f"Please enter an integer >= {min_value}.")
                continue
            return val
        except ValueError:
            print("Invalid integer. Please try again.")


def prompt_requests(num_processes: int) -> list[CSRequest]:
    """Interactively collect critical section requests from the user."""
    requests: list[CSRequest] = []
    print(f"\nEnter critical section requests (processes P1..P{num_processes}).")
    print("Press Enter on a blank process ID when you are finished.\n")

    while True:
        raw_pid = input(f"Request #{len(requests) + 1} - Process ID (P1..P{num_processes}, blank to finish): ").strip()
        if not raw_pid:
            if not requests:
                print("Please enter at least one request.")
                continue
            break

        try:
            pid = parse_process_id(raw_pid, num_processes)
        except ValueError as exc:
            print(f"Error: {exc}")
            continue

        req_time = prompt_int(f"Request #{len(requests) + 1} - Simulated request time (>= 0): ", min_value=0)
        requests.append(CSRequest(process_id=pid, request_time=req_time))

    return requests
