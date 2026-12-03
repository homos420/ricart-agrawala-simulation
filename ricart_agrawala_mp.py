"""Interactive Ricart–Agrawala (1981) multi-process implementation.

Each distributed node P1..PN runs in its own OS process (`multiprocessing.Process`),
so every node has its own isolated memory space (its own Lamport clock, state,
deferred list, etc.) and communicates with peers only via `multiprocessing.Queue`.
"""

from __future__ import annotations

from dataclasses import dataclass
import multiprocessing as mp
import os
import queue
import time
from typing import Callable

from ricart_agrawala import CSRequest, MsgType, State, parse_process_id, prompt_int, prompt_requests


@dataclass(frozen=True)
class Message:
    """Message sent between OS processes over multiprocessing queues.

    Because OS processes do not share memory, `Queue.put(msg)` serializes (pickles)
    this object and sends a copy over an OS pipe to the receiver process.
    """

    msg_type: MsgType
    timestamp: int
    sender_id: int  # 1-based process ID (1..N)


@dataclass(frozen=True)
class StopSignal:
    """Sentinel placed in each worker's inbox when all CS requests are finished."""


@dataclass(frozen=True)
class AuditEvent:
    """Status/log event sent from a worker process to the parent coordinator.

    Used only for printing the trace and verifying mutual exclusion in the parent;
    the Ricart–Agrawala algorithm itself runs purely peer-to-peer via `inboxes`.
    """

    kind: str  # "LOG", "ENTER_CS", "EXIT_CS", "MSG_SENT"
    process_id: int
    os_pid: int
    timestamp: float
    lamport_clock: int
    state_name: str
    detail: str = ""
    msg_type: MsgType | None = None
    req_ts: int | None = None
    exit_lamport: int | None = None
    target_id: int | None = None
    deferred: tuple[int, ...] = ()


class WorkerNode:
    """Ricart–Agrawala state machine running inside a dedicated OS process."""

    def __init__(
        self,
        process_id: int,
        num_processes: int,
        cs_duration: float,
        inboxes: dict[int, mp.Queue],
        event_queue: mp.Queue,
        start_time: float,
        request_times: list[float],
    ) -> None:
        self.id = process_id
        self.num_processes = num_processes
        self.cs_duration = cs_duration
        self.inboxes = inboxes        # Shared IPC handles: inboxes[i] delivers to Pi
        self.event_queue = event_queue
        self.start_time = start_time
        # Convert relative request offsets (in seconds) into monotonic deadlines
        self.pending_schedule = sorted(start_time + t for t in request_times)

        # Every OS process gets its own private copies of these fields in memory:
        self.os_pid = os.getpid()
        self.clock: int = 0
        self.state: State = State.RELEASED
        self.request_ts: int | None = None
        self.replies_received: set[int] = set()
        self.deferred: list[int] = []
        self.cs_exit_at: float | None = None

    def _elapsed(self) -> float:
        return max(0.0, time.monotonic() - self.start_time)

    def _emit(self, kind: str, detail: str = "", **extra: object) -> None:
        """Send a log/audit event to the parent process for display & verification."""
        self.event_queue.put(
            AuditEvent(
                kind=kind,
                process_id=self.id,
                os_pid=self.os_pid,
                timestamp=self._elapsed(),
                lamport_clock=self.clock,
                state_name=self.state.name,
                detail=detail,
                deferred=tuple(self.deferred),
                **extra,  # type: ignore[arg-type]
            )
        )

    def _send(self, target_id: int, msg: Message) -> None:
        """Send a message directly to another OS process's inbox queue."""
        self.inboxes[target_id].put(msg)
        self._emit("MSG_SENT", msg_type=msg.msg_type, target_id=target_id, req_ts=msg.timestamp)

    def start_request(self) -> None:
        """Initiate a Critical Section request by multicasting REQUEST to all peers."""
        self.state = State.WANTED
        self.clock += 1
        self.request_ts = self.clock
        self.replies_received.clear()

        # Special case: with N=1 there are no peers to ask, so enter immediately.
        if self.num_processes == 1:
            self._emit("LOG", f"Requesting CS (T={self.request_ts}); single process -> entering immediately")
            self._enter_cs()
            return

        peers = ", ".join(f"P{p}" for p in range(1, self.num_processes + 1) if p != self.id)
        self._emit("LOG", f"Multicasting REQUEST(T={self.request_ts}, P{self.id}) -> [{peers}]")

        msg = Message(MsgType.REQUEST, self.request_ts, self.id)
        for peer_id in range(1, self.num_processes + 1):
            if peer_id != self.id:
                self._send(peer_id, msg)

    def receive_message(self, msg: Message) -> None:
        """Update Lamport clock and dispatch an incoming REQUEST or REPLY."""
        self.clock = max(self.clock, msg.timestamp) + 1
        if msg.msg_type is MsgType.REQUEST:
            self._handle_request(msg)
        elif msg.msg_type is MsgType.REPLY:
            self._handle_reply(msg)

    def _handle_request(self, msg: Message) -> None:
        """Defer if we hold the CS or have an earlier (timestamp, pid) request; else REPLY."""
        should_defer = self.state is State.HELD or (
            self.state is State.WANTED
            and self.request_ts is not None
            and (self.request_ts, self.id) < (msg.timestamp, msg.sender_id)
        )

        if should_defer:
            self.deferred.append(msg.sender_id)
            reason = (
                "currently HELD"
                if self.state is State.HELD
                else f"higher priority ({self.request_ts}, {self.id}) < ({msg.timestamp}, {msg.sender_id})"
            )
            self._emit("LOG", f"Received REQUEST(T={msg.timestamp}, P{msg.sender_id}) -> DEFERRED ({reason})")
        else:
            self.clock += 1
            reply = Message(MsgType.REPLY, self.clock, self.id)
            self._send(msg.sender_id, reply)
            self._emit("LOG", f"Received REQUEST(T={msg.timestamp}, P{msg.sender_id}) -> sent REPLY to P{msg.sender_id}")

    def _handle_reply(self, msg: Message) -> None:
        """Record a REPLY; enter the CS once all N-1 peers have replied."""
        if self.state is not State.WANTED:
            return
        self.replies_received.add(msg.sender_id)
        needed = self.num_processes - 1
        self._emit("LOG", f"Received REPLY from P{msg.sender_id} ({len(self.replies_received)}/{needed})")
        if len(self.replies_received) == needed:
            self._enter_cs()

    def _enter_cs(self) -> None:
        """Transition to HELD and set the timer for when we will exit the CS."""
        self.state = State.HELD
        self.cs_exit_at = time.monotonic() + self.cs_duration
        self._emit(
            "ENTER_CS",
            f">>> ENTERED Critical Section (lamport_entry={self.clock}, duration={self.cs_duration:.2f}s)",
            req_ts=self.request_ts,
        )

    def exit_cs(self) -> None:
        """Exit the CS and send REPLY to every process we deferred while HELD/WANTED."""
        self.state = State.RELEASED
        self.request_ts = None
        self.cs_exit_at = None
        exit_lamport = self.clock

        if self.deferred:
            targets = ", ".join(f"P{p}" for p in self.deferred)
            self._emit(
                "LOG",
                f"<<< EXITED Critical Section (lamport_exit={exit_lamport}; sending deferred REPLY to [{targets}])",
            )
        else:
            self._emit("LOG", f"<<< EXITED Critical Section (lamport_exit={exit_lamport}; no deferred replies)")

        # Emit EXIT_CS before sending deferred REPLYs so the audit log observes exit before next entry.
        self._emit("EXIT_CS", exit_lamport=exit_lamport)

        if self.deferred:
            for peer_id in self.deferred:
                self.clock += 1
                reply = Message(MsgType.REPLY, self.clock, self.id)
                self._send(peer_id, reply)
            self.deferred.clear()

    def run(self) -> None:
        """Main event loop for this OS process.

        Instead of `time.sleep(...)` (which would freeze message handling), we compute
        the next deadline (CS exit or next scheduled request) and pass it as `timeout`
        to `my_inbox.get(timeout=...)`. That way, incoming REQUEST/REPLY messages are
        still processed immediately even while holding the CS or waiting to request.
        """
        my_inbox = self.inboxes[self.id]

        while True:
            now = time.monotonic()
            if self.state is State.HELD and self.cs_exit_at is not None:
                if now >= self.cs_exit_at:
                    self.exit_cs()
                    continue
                timeout: float | None = self.cs_exit_at - now
            elif self.state is State.RELEASED and self.pending_schedule:
                if now >= self.pending_schedule[0]:
                    self.pending_schedule.pop(0)
                    self.start_request()
                    continue
                timeout = self.pending_schedule[0] - now
            else:
                # Idle (or WANTED waiting for replies): block until a message arrives
                timeout = None

            try:
                item = my_inbox.get(timeout=timeout)
            except queue.Empty:
                # Timeout expired -> loop around to handle CS exit or scheduled request
                continue

            if isinstance(item, StopSignal):
                break
            if isinstance(item, Message):
                self.receive_message(item)


def _worker_entry(
    process_id: int,
    num_processes: int,
    cs_duration: float,
    inboxes: dict[int, mp.Queue],
    event_queue: mp.Queue,
    start_time: float,
    request_times: list[float],
) -> None:
    """Entrypoint executed inside each newly spawned OS process."""
    node = WorkerNode(
        process_id=process_id,
        num_processes=num_processes,
        cs_duration=cs_duration,
        inboxes=inboxes,
        event_queue=event_queue,
        start_time=start_time,
        request_times=request_times,
    )
    node.run()


def run_multiprocess_simulation(
    num_processes: int,
    requests: list[CSRequest],
    cs_duration: float = 0.5,
    verbose: bool = True,
    on_event: Callable[[AuditEvent], None] | None = None,
) -> tuple[list[tuple[int, int, float, float, int, int]], dict[MsgType, int], dict[int, int]]:
    """Spawn N OS processes, run Ricart–Agrawala, and verify mutual exclusion.

    Returns (cs_history, message_counts, os_pids_by_process_id).
    """
    if num_processes < 1:
        raise ValueError("Number of processes N must be at least 1.")
    if cs_duration <= 0:
        raise ValueError("Critical section duration must be > 0.")

    # Group user-scheduled request times by process ID so each OS process owns its schedule
    requests_by_pid: dict[int, list[float]] = {pid: [] for pid in range(1, num_processes + 1)}
    for req in requests:
        if req.process_id not in requests_by_pid:
            raise ValueError(f"Invalid process ID P{req.process_id}; expected P1..P{num_processes}.")
        requests_by_pid[req.process_id].append(float(req.request_time))

    # One inbox queue per process (for peer-to-peer messages) + one audit queue to parent
    inboxes: dict[int, mp.Queue] = {pid: mp.Queue() for pid in range(1, num_processes + 1)}
    event_queue: mp.Queue = mp.Queue()
    start_time = time.monotonic() + 0.2  # brief grace period so all OS processes start together

    # Spawn N separate OS processes
    workers: list[mp.Process] = []
    os_pids: dict[int, int] = {}
    for pid in range(1, num_processes + 1):
        proc = mp.Process(
            target=_worker_entry,
            args=(pid, num_processes, cs_duration, inboxes, event_queue, start_time, requests_by_pid[pid]),
            name=f"RicartAgrawala-P{pid}",
        )
        proc.start()
        assert proc.pid is not None
        os_pids[pid] = proc.pid
        workers.append(proc)

    if verbose:
        print("\n=== Spawned OS Processes ===")
        for pid, os_pid in os_pids.items():
            print(f"  P{pid} -> OS PID {os_pid}")
        print("\n=== Ricart–Agrawala Multi-Process Execution Trace ===")

    # Parent coordinator: print trace and verify that no two processes hold CS at once
    active_holders: set[int] = set()
    current_entry: tuple[int, int, float, int] | None = None
    history: list[tuple[int, int, float, float, int, int]] = []
    message_counts: dict[MsgType, int] = {MsgType.REQUEST: 0, MsgType.REPLY: 0}
    completed_cs = 0
    total_requests = len(requests)

    try:
        while completed_cs < total_requests:
            ev: AuditEvent = event_queue.get()
            if on_event is not None:
                on_event(ev)
            if ev.kind == "MSG_SENT" and ev.msg_type is not None:
                message_counts[ev.msg_type] += 1
                continue

            if verbose and ev.detail:
                print(
                    f"[t={ev.timestamp:6.3f}s | P{ev.process_id} (pid={ev.os_pid}) "
                    f"| clk={ev.lamport_clock:>2} | {ev.state_name:<8}] {ev.detail}"
                )

            if ev.kind == "ENTER_CS":
                if active_holders:
                    raise AssertionError(
                        f"Mutual exclusion violated at t={ev.timestamp:.3f}s: "
                        f"P{ev.process_id} entered while {active_holders} held CS."
                    )
                active_holders.add(ev.process_id)
                current_entry = (ev.process_id, ev.req_ts or 0, ev.timestamp, ev.lamport_clock)
            elif ev.kind == "EXIT_CS":
                if ev.process_id not in active_holders or current_entry is None:
                    raise AssertionError(f"P{ev.process_id} exited CS without holding it.")
                active_holders.remove(ev.process_id)
                pid, req_ts, enter_t, enter_clk = current_entry
                exit_clk = ev.exit_lamport if ev.exit_lamport is not None else ev.lamport_clock
                history.append((pid, req_ts, enter_t, ev.timestamp, enter_clk, exit_clk))
                current_entry = None
                completed_cs += 1
    finally:
        # Tell all worker OS processes to exit and wait for them to finish
        for pid in range(1, num_processes + 1):
            inboxes[pid].put(StopSignal())
        for proc in workers:
            proc.join(timeout=5)
            if proc.is_alive():
                proc.terminate()

    return history, message_counts, os_pids


def main() -> None:
    print("=== Ricart–Agrawala (1981) Multi-Process (OS Processes + Queues) ===")
    num_processes = prompt_int("Enter number of processes N (>= 1): ", min_value=1)
    cs_duration_ms = prompt_int("Enter critical section duration in ms [default: 500]: ", min_value=10, default=500)
    requests = prompt_requests(num_processes)

    history, msg_counts, os_pids = run_multiprocess_simulation(
        num_processes=num_processes,
        requests=requests,
        cs_duration=cs_duration_ms / 1000.0,
        verbose=True,
    )

    total_msgs = sum(msg_counts.values())
    expected_msgs = len(history) * 2 * (num_processes - 1)

    print("\n=== Summary ===")
    print(f"OS Processes     : {len(os_pids)} ({', '.join(f'P{p}={pid}' for p, pid in os_pids.items())})")
    print(f"Total CS entries : {len(history)}")
    for idx, (pid, req_ts, enter_t, exit_t, enter_clk, exit_clk) in enumerate(history, start=1):
        print(
            f"  {idx}. P{pid} (req T={req_ts}) -> "
            f"entered: Lamport={enter_clk} ({enter_t:.3f}s), "
            f"exited: Lamport={exit_clk} ({exit_t:.3f}s)"
        )
    print(
        f"Messages sent    : {total_msgs} "
        f"(REQUEST={msg_counts[MsgType.REQUEST]}, "
        f"REPLY={msg_counts[MsgType.REPLY]}, "
        f"expected 2*(N-1)*entries = {expected_msgs})"
    )


if __name__ == "__main__":
    main()
