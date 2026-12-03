# Ricart–Agrawala (1981) Multi-Process Simulator

A Python implementation and interactive Tkinter visualizer of the **Ricart–Agrawala distributed mutual exclusion algorithm (1981)** using real OS processes (`multiprocessing.Process`) and message passing (`multiprocessing.Queue`).

## Features

- **True multi-process isolation** (`ricart_agrawala_mp.py`): Each node `P1..PN` runs in its own OS process with an independent Lamport logical clock, state (`RELEASED`, `WANTED`, `HELD`), and deferred-reply queue. Peers communicate strictly via `multiprocessing.Queue`.
- **Interactive GUI simulator** (`ricart_agrawala_mp_ui.py`): Tkinter-based visualizer showing node states, Lamport clocks, OS PIDs, animated `REQUEST` / `REPLY` messages in flight, critical section occupancy, and an event trace.
- **Shared types & CLI helpers** (`ricart_agrawala.py`): `State`, `MsgType`, `CSRequest`, and interactive prompt utilities.
- **Unit tests** (`test_ricart_agrawala_mp.py`): Automated tests verifying mutual exclusion and multi-process execution.

## Requirements

- Python 3.10+ (standard library only; `tkinter` required for the GUI)

## Usage

### Run the Interactive GUI

```bash
python3 ricart_agrawala_mp_ui.py
```

### Run the CLI Simulation

```bash
python3 ricart_agrawala_mp.py
```

### Run Tests

```bash
python3 -m unittest test_ricart_agrawala_mp.py
```
