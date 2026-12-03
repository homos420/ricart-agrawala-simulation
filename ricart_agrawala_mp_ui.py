"""Visual interactive simulator UI for the multi-process Ricart–Agrawala algorithm."""

from __future__ import annotations

from dataclasses import dataclass
import math
import queue
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from ricart_agrawala import CSRequest, MsgType, parse_process_id
from ricart_agrawala_mp import AuditEvent, run_multiprocess_simulation

BG = "#0d1117"
BG_PANEL = "#161b22"
BG_CARD = "#21262d"
BORDER = "#30363d"
FG = "#e6edf3"
FG_MUTED = "#8b949e"
ACCENT = "#58a6ff"
GREEN = "#3fb950"
GREEN_FILL = "#1b4721"
AMBER = "#d29922"
AMBER_FILL = "#4d2d00"
ORANGE = "#f0883e"
CYAN = "#39c5cf"
RED = "#f85149"

FONT = ("DejaVu Sans", 10)
FONT_BOLD = ("DejaVu Sans", 10, "bold")
MONO = ("DejaVu Sans Mono", 9)
MONO_BOLD = ("DejaVu Sans Mono", 10, "bold")


@dataclass
class _NodeVisual:
    pid: int
    x: float
    y: float
    state: str = "RELEASED"
    clock: int = 0
    os_pid: int | None = None
    deferred: tuple[int, ...] = ()


@dataclass
class _FlyingMsg:
    sender: int
    target: int
    label: str
    color: str
    progress: float = 0.0  # 0.0 -> 1.0


class RicartAgrawalaSimulatorUI:
    """Interactive Tkinter GUI for configuring and visualizing Ricart–Agrawala."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Ricart–Agrawala (1981) Multi-Process Simulator")
        self.root.geometry("1200x740")
        self.root.minsize(980, 620)
        self.root.configure(bg=BG)

        self._event_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._running = False
        self._requests: list[CSRequest] = []
        self._nodes: dict[int, _NodeVisual] = {}
        self._flying: list[_FlyingMsg] = []
        self._cs_holder: int | None = None

        self._build_layout()
        self._on_n_changed()
        self.root.after(25, self._tick)

    def _build_layout(self) -> None:
        # Left sidebar: configuration & request builder
        left = tk.Frame(self.root, bg=BG_PANEL, width=290, padx=12, pady=12)
        left.pack(side=tk.LEFT, fill=tk.Y)
        left.pack_propagate(False)

        tk.Label(left, text="Ricart–Agrawala Simulator", bg=BG_PANEL, fg=ACCENT, font=("DejaVu Sans", 12, "bold")).pack(
            anchor="w", pady=(0, 10)
        )

        # Parameters
        param_frame = tk.LabelFrame(left, text=" Parameters ", bg=BG_PANEL, fg=FG_MUTED, font=FONT_BOLD, padx=8, pady=8)
        param_frame.pack(fill=tk.X, pady=(0, 10))

        row1 = tk.Frame(param_frame, bg=BG_PANEL)
        row1.pack(fill=tk.X, pady=2)
        tk.Label(row1, text="Processes (N):", bg=BG_PANEL, fg=FG, font=FONT).pack(side=tk.LEFT)
        self._n_var = tk.IntVar(value=0)
        self._n_count_lbl = tk.Label(row1, text="0", bg=BG_PANEL, fg=ACCENT, font=MONO_BOLD)
        self._n_count_lbl.pack(side=tk.RIGHT)

        proc_btns = tk.Frame(param_frame, bg=BG_PANEL)
        proc_btns.pack(fill=tk.X, pady=(4, 4))
        self._add_proc_btn = self._make_btn(proc_btns, "+ Create Process", self._create_process, bg=ACCENT, fg="#0d1117")
        self._add_proc_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 3))
        self._rem_proc_btn = self._make_btn(proc_btns, "- Remove", self._remove_process)
        self._rem_proc_btn.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(3, 0))

        row2 = tk.Frame(param_frame, bg=BG_PANEL)
        row2.pack(fill=tk.X, pady=4)
        tk.Label(row2, text="CS Duration (ms):", bg=BG_PANEL, fg=FG, font=FONT).pack(side=tk.LEFT)
        self._cs_var = tk.IntVar(value=800)
        tk.Spinbox(
            row2,
            from_=100,
            to=5000,
            increment=100,
            width=6,
            textvariable=self._cs_var,
            bg=BG_CARD,
            fg=FG,
            buttonbackground=BG_CARD,
            relief=tk.FLAT,
            font=MONO_BOLD,
        ).pack(side=tk.RIGHT)

        # Request builder
        req_frame = tk.LabelFrame(left, text=" Schedule CS Requests ", bg=BG_PANEL, fg=FG_MUTED, font=FONT_BOLD, padx=8, pady=8)
        req_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        add_row = tk.Frame(req_frame, bg=BG_PANEL)
        add_row.pack(fill=tk.X, pady=(0, 6))

        tk.Label(add_row, text="Proc:", bg=BG_PANEL, fg=FG, font=FONT).pack(side=tk.LEFT)
        self._req_pid_var = tk.StringVar(value="")
        self._pid_combo = ttk.Combobox(add_row, textvariable=self._req_pid_var, values=[], width=4, state="readonly")
        self._pid_combo.pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(add_row, text="t(s):", bg=BG_PANEL, fg=FG, font=FONT).pack(side=tk.LEFT)
        self._req_time_var = tk.StringVar(value="0")
        tk.Entry(add_row, textvariable=self._req_time_var, width=5, bg=BG_CARD, fg=FG, insertbackground=FG, relief=tk.FLAT, font=MONO).pack(
            side=tk.LEFT, padx=(4, 6)
        )
        self._make_btn(add_row, "Add", self._add_request, bg=ACCENT, fg="#0d1117").pack(side=tk.RIGHT)

        self._req_listbox = tk.Listbox(
            req_frame,
            bg=BG,
            fg=FG,
            selectbackground=ACCENT,
            selectforeground="#0d1117",
            relief=tk.FLAT,
            font=MONO,
            height=8,
        )
        self._req_listbox.pack(fill=tk.BOTH, expand=True, pady=(0, 6))

        list_btns = tk.Frame(req_frame, bg=BG_PANEL)
        list_btns.pack(fill=tk.X)
        self._make_btn(list_btns, "Remove", self._remove_selected).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 3))
        self._make_btn(list_btns, "Clear", self._clear_requests).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(3, 0))

        # Presets
        preset_frame = tk.LabelFrame(left, text=" Presets ", bg=BG_PANEL, fg=FG_MUTED, font=FONT_BOLD, padx=8, pady=6)
        preset_frame.pack(fill=tk.X, pady=(0, 10))
        self._make_btn(preset_frame, "Concurrent Tie-Break (N=3)", self._load_concurrent_demo).pack(fill=tk.X, pady=2)
        self._make_btn(preset_frame, "Staggered Contention (N=4)", self._load_staggered_demo).pack(fill=tk.X, pady=2)

        # Run button
        self._run_btn = self._make_btn(left, "▶  Run Simulation", self._start_simulation, bg=GREEN, fg="#0d1117", bold=True)
        self._run_btn.pack(fill=tk.X, ipady=6)

        # Center: Canvas visualization
        center = tk.Frame(self.root, bg=BG, padx=8, pady=8)
        center.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        header = tk.Frame(center, bg=BG)
        header.pack(fill=tk.X, pady=(0, 6))
        tk.Label(header, text="Distributed Nodes & Message Passing", bg=BG, fg=FG, font=FONT_BOLD).pack(side=tk.LEFT)
        self._status_lbl = tk.Label(header, text="IDLE", bg=BG, fg=FG_MUTED, font=MONO_BOLD)
        self._status_lbl.pack(side=tk.RIGHT)

        # Legend
        legend = tk.Frame(header, bg=BG)
        legend.pack(side=tk.RIGHT, padx=16)
        for text, color in [("RELEASED", FG_MUTED), ("WANTED", AMBER), ("HELD", GREEN), ("REQUEST", ORANGE), ("REPLY", CYAN)]:
            tk.Label(legend, text=f"● {text}", bg=BG, fg=color, font=("DejaVu Sans", 8, "bold")).pack(side=tk.LEFT, padx=5)

        self._canvas = tk.Canvas(center, bg=BG, highlightthickness=1, highlightbackground=BORDER)
        self._canvas.pack(fill=tk.BOTH, expand=True)
        self._canvas.bind("<Configure>", lambda _e: self._layout_nodes())

        # Right sidebar: Live Execution Trace & Summary
        right = tk.Frame(self.root, bg=BG_PANEL, width=360, padx=10, pady=10)
        right.pack(side=tk.RIGHT, fill=tk.Y)
        right.pack_propagate(False)

        tk.Label(right, text="Execution Trace", bg=BG_PANEL, fg=FG, font=FONT_BOLD).pack(anchor="w", pady=(0, 6))

        self._trace = scrolledtext.ScrolledText(
            right,
            bg=BG,
            fg=FG,
            font=MONO,
            relief=tk.FLAT,
            wrap=tk.WORD,
            state=tk.DISABLED,
        )
        self._trace.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        self._trace.tag_configure("enter", foreground=GREEN, font=MONO_BOLD)
        self._trace.tag_configure("exit", foreground=CYAN)
        self._trace.tag_configure("defer", foreground=AMBER)
        self._trace.tag_configure("error", foreground=RED, font=MONO_BOLD)
        self._trace.tag_configure("muted", foreground=FG_MUTED)

        summary_box = tk.LabelFrame(right, text=" Verification & Summary ", bg=BG_PANEL, fg=FG_MUTED, font=FONT_BOLD, padx=8, pady=6)
        summary_box.pack(fill=tk.X)
        self._summary_lbl = tk.Label(
            summary_box,
            text="Run a simulation to verify mutual exclusion.",
            bg=BG_PANEL,
            fg=FG_MUTED,
            font=MONO,
            justify=tk.LEFT,
            anchor="w",
        )
        self._summary_lbl.pack(fill=tk.X)

    def _make_btn(
        self,
        parent: tk.Widget,
        text: str,
        command: object,
        bg: str = BG_CARD,
        fg: str = FG,
        bold: bool = False,
    ) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,  # type: ignore[arg-type]
            bg=bg,
            fg=fg,
            activebackground=BORDER,
            activeforeground=FG,
            relief=tk.FLAT,
            font=FONT_BOLD if bold else FONT,
            padx=8,
            pady=4,
            cursor="hand2",
        )

    def _safe_n(self) -> int:
        try:
            n = int(self._n_var.get())
            return max(0, min(8, n))
        except (tk.TclError, ValueError):
            return 0

    def _create_process(self) -> None:
        if self._running:
            return
        n = self._safe_n()
        if n >= 8:
            messagebox.showinfo("Max Processes", "Maximum of 8 processes reached.")
            return
        self._n_var.set(n + 1)
        self._on_n_changed()

    def _remove_process(self) -> None:
        if self._running:
            return
        n = self._safe_n()
        if n <= 0:
            return
        self._n_var.set(n - 1)
        self._on_n_changed()

    def _on_n_changed(self) -> None:
        if self._running:
            return
        n = self._safe_n()
        self._n_count_lbl.configure(text=str(n))
        pids = [f"P{i}" for i in range(1, n + 1)]
        self._pid_combo.configure(values=pids)
        if not pids:
            self._req_pid_var.set("")
        elif self._req_pid_var.get() not in pids:
            self._req_pid_var.set(pids[-1])
        self._requests = [r for r in self._requests if 1 <= r.process_id <= n]
        self._refresh_request_list()
        self._reset_visual_nodes()

    def _add_request(self) -> None:
        if self._running:
            return
        n = self._safe_n()
        if n < 1:
            messagebox.showwarning("No Processes", "Create at least one process first.")
            return
        try:
            pid = parse_process_id(self._req_pid_var.get(), n)
            req_time = int(self._req_time_var.get().strip())
            if req_time < 0:
                raise ValueError("Request time must be >= 0.")
        except ValueError as exc:
            messagebox.showerror("Invalid Request", str(exc))
            return
        self._requests.append(CSRequest(process_id=pid, request_time=req_time))
        self._refresh_request_list()

    def _remove_selected(self) -> None:
        if self._running:
            return
        sel = self._req_listbox.curselection()
        if not sel:
            return
        del self._requests[sel[0]]
        self._refresh_request_list()

    def _clear_requests(self) -> None:
        if self._running:
            return
        self._requests.clear()
        self._refresh_request_list()

    def _refresh_request_list(self) -> None:
        self._req_listbox.delete(0, tk.END)
        for idx, r in enumerate(self._requests, start=1):
            self._req_listbox.insert(tk.END, f" {idx}. P{r.process_id}  @ t={r.request_time}s")

    def _load_concurrent_demo(self) -> None:
        if self._running:
            return
        self._n_var.set(3)
        self._cs_var.set(800)
        self._requests = [CSRequest(3, 0), CSRequest(1, 0), CSRequest(2, 0)]
        self._on_n_changed()

    def _load_staggered_demo(self) -> None:
        if self._running:
            return
        self._n_var.set(4)
        self._cs_var.set(700)
        self._requests = [CSRequest(2, 0), CSRequest(4, 1), CSRequest(1, 1), CSRequest(3, 2)]
        self._on_n_changed()

    def _reset_visual_nodes(self) -> None:
        n = self._safe_n()
        self._nodes = {pid: _NodeVisual(pid=pid, x=0, y=0) for pid in range(1, n + 1)}
        self._flying.clear()
        self._cs_holder = None
        self._layout_nodes()

    def _layout_nodes(self) -> None:
        w = max(self._canvas.winfo_width(), 400)
        h = max(self._canvas.winfo_height(), 360)
        cx, cy = w / 2, h / 2
        radius = min(w, h) * 0.34
        n = len(self._nodes)
        for idx, pid in enumerate(sorted(self._nodes)):
            angle = -math.pi / 2 + (2 * math.pi * idx / max(1, n))
            self._nodes[pid].x = cx + (radius * math.cos(angle) if n > 1 else 0)
            self._nodes[pid].y = cy + (radius * math.sin(angle) if n > 1 else -80)
        self._redraw_canvas()

    def _redraw_canvas(self) -> None:
        c = self._canvas
        c.delete("all")
        w = max(c.winfo_width(), 400)
        h = max(c.winfo_height(), 360)
        cx, cy = w / 2, h / 2

        # Draw peer mesh lines
        pids = sorted(self._nodes)
        if not pids:
            c.create_text(
                cx,
                cy,
                text='No processes yet.\nClick "+ Create Process" to add P1, P2, ...',
                fill=FG_MUTED,
                font=FONT_BOLD,
                justify=tk.CENTER,
            )
            return

        for i, p1 in enumerate(pids):
            for p2 in pids[i + 1 :]:
                n1, n2 = self._nodes[p1], self._nodes[p2]
                c.create_line(n1.x, n1.y, n2.x, n2.y, fill="#21262d", width=1.5, dash=(4, 4))

        # Draw central Critical Section box
        cs_fill = GREEN_FILL if self._cs_holder is not None else BG_CARD
        cs_border = GREEN if self._cs_holder is not None else BORDER
        cs_text = f"CS HELD BY P{self._cs_holder}" if self._cs_holder is not None else "CRITICAL SECTION\nFREE"
        cs_fg = GREEN if self._cs_holder is not None else FG_MUTED
        c.create_rectangle(cx - 78, cy - 28, cx + 78, cy + 28, fill=cs_fill, outline=cs_border, width=2)
        c.create_text(cx, cy, text=cs_text, fill=cs_fg, font=MONO_BOLD, justify=tk.CENTER)

        # Draw flying messages
        for msg in self._flying:
            src = self._nodes.get(msg.sender)
            dst = self._nodes.get(msg.target)
            if not src or not dst:
                continue
            x = src.x + (dst.x - src.x) * msg.progress
            y = src.y + (dst.y - src.y) * msg.progress
            c.create_line(src.x, src.y, x, y, fill=msg.color, width=2, arrow=tk.LAST)
            c.create_oval(x - 6, y - 6, x + 6, y + 6, fill=msg.color, outline=BG)
            c.create_text(x, y - 14, text=msg.label, fill=msg.color, font=("DejaVu Sans Mono", 8, "bold"))

        # Draw process nodes
        for pid in pids:
            node = self._nodes[pid]
            if node.state == "HELD":
                fill, outline = GREEN_FILL, GREEN
            elif node.state == "WANTED":
                fill, outline = AMBER_FILL, AMBER
            else:
                fill, outline = BG_CARD, BORDER

            rx, ry = 56, 38
            c.create_rectangle(node.x - rx, node.y - ry, node.x + rx, node.y + ry, fill=fill, outline=outline, width=2.5)
            pid_txt = f"P{node.pid}" + (f" ({node.os_pid})" if node.os_pid else "")
            c.create_text(node.x, node.y - 20, text=pid_txt, fill=FG, font=MONO_BOLD)
            c.create_text(node.x, node.y - 2, text=f"{node.state} | clk={node.clock}", fill=outline if node.state != "RELEASED" else FG_MUTED, font=("DejaVu Sans Mono", 8, "bold"))
            def_txt = "def: [" + ",".join(f"P{d}" for d in node.deferred) + "]" if node.deferred else "def: []"
            c.create_text(node.x, node.y + 18, text=def_txt, fill=FG_MUTED, font=("DejaVu Sans Mono", 8))

    def _append_trace(self, text: str, tag: str | None = None) -> None:
        self._trace.configure(state=tk.NORMAL)
        self._trace.insert(tk.END, text, tag if tag else ())
        self._trace.see(tk.END)
        self._trace.configure(state=tk.DISABLED)

    def _start_simulation(self) -> None:
        if self._running:
            return
        if not self._requests:
            messagebox.showwarning("No Requests", "Please add at least one CS request first.")
            return
        try:
            cs_ms = int(self._cs_var.get())
            if cs_ms < 50:
                raise ValueError
        except (tk.TclError, ValueError):
            messagebox.showerror("Invalid Duration", "CS duration must be >= 50 ms.")
            return

        n = self._safe_n()
        if n < 1:
            messagebox.showwarning("No Processes", "Please create at least one process first.")
            return
        reqs = list(self._requests)
        self._reset_visual_nodes()
        self._running = True
        self._run_btn.configure(state=tk.DISABLED)
        self._add_proc_btn.configure(state=tk.DISABLED)
        self._rem_proc_btn.configure(state=tk.DISABLED)
        self._status_lbl.configure(text="RUNNING", fg=AMBER)
        self._summary_lbl.configure(text="Running OS processes...", fg=AMBER)

        self._trace.configure(state=tk.NORMAL)
        self._trace.delete("1.0", tk.END)
        self._trace.configure(state=tk.DISABLED)
        self._append_trace(f"Starting N={n} OS processes (cs={cs_ms}ms)...\n", "muted")

        def worker() -> None:
            try:
                history, msg_counts, os_pids = run_multiprocess_simulation(
                    num_processes=n,
                    requests=reqs,
                    cs_duration=cs_ms / 1000.0,
                    verbose=False,
                    on_event=lambda ev: self._event_queue.put(("event", ev)),
                )
                self._event_queue.put(("done", (history, msg_counts, os_pids)))
            except Exception as exc:  # noqa: BLE001
                self._event_queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_audit_event(self, ev: AuditEvent) -> None:
        node = self._nodes.get(ev.process_id)
        if node is not None:
            node.os_pid = ev.os_pid
            node.clock = ev.lamport_clock
            node.state = ev.state_name
            node.deferred = ev.deferred

        if ev.kind == "MSG_SENT" and ev.msg_type is not None and ev.target_id is not None:
            color = ORANGE if ev.msg_type is MsgType.REQUEST else CYAN
            label = f"{ev.msg_type.value[:3]}({ev.req_ts})"
            self._flying.append(_FlyingMsg(sender=ev.process_id, target=ev.target_id, label=label, color=color))
            return

        if ev.kind == "ENTER_CS":
            self._cs_holder = ev.process_id
        elif ev.kind == "EXIT_CS":
            if self._cs_holder == ev.process_id:
                self._cs_holder = None

        if ev.detail:
            line = f"[t={ev.timestamp:5.2f}s | P{ev.process_id} | clk={ev.lamport_clock:>2}] {ev.detail}\n"
            tag = None
            if "ENTERED" in ev.detail:
                tag = "enter"
            elif "EXITED" in ev.detail:
                tag = "exit"
            elif "DEFERRED" in ev.detail:
                tag = "defer"
            self._append_trace(line, tag)

    def _tick(self) -> None:
        changed = False
        while True:
            try:
                kind, payload = self._event_queue.get_nowait()
            except queue.Empty:
                break

            changed = True
            if kind == "event":
                assert isinstance(payload, AuditEvent)
                self._handle_audit_event(payload)
            elif kind == "error":
                self._running = False
                self._run_btn.configure(state=tk.NORMAL)
                self._add_proc_btn.configure(state=tk.NORMAL)
                self._rem_proc_btn.configure(state=tk.NORMAL)
                self._status_lbl.configure(text="ERROR", fg=RED)
                self._append_trace(f"\nERROR: {payload}\n", "error")
                self._summary_lbl.configure(text=f"Error: {payload}", fg=RED)
            elif kind == "done":
                history, msg_counts, os_pids = payload  # type: ignore[misc]
                self._running = False
                self._run_btn.configure(state=tk.NORMAL)
                self._add_proc_btn.configure(state=tk.NORMAL)
                self._rem_proc_btn.configure(state=tk.NORMAL)
                self._status_lbl.configure(text="VERIFIED", fg=GREEN)
                order = " -> ".join(f"P{h[0]}" for h in history)
                total_msgs = sum(msg_counts.values())
                expected = len(history) * 2 * (len(os_pids) - 1)
                self._summary_lbl.configure(
                    text=(
                        f"Mutual Exclusion : VERIFIED\n"
                        f"OS Processes     : {len(os_pids)}\n"
                        f"CS Entry Order   : {order}\n"
                        f"Messages Sent    : {total_msgs} "
                        f"(REQ={msg_counts[MsgType.REQUEST]}, REP={msg_counts[MsgType.REPLY]}, exp={expected})"
                    ),
                    fg=GREEN,
                )

        if self._flying:
            changed = True
            next_flying: list[_FlyingMsg] = []
            for msg in self._flying:
                msg.progress += 0.08
                if msg.progress < 1.0:
                    next_flying.append(msg)
            self._flying = next_flying

        if changed:
            self._redraw_canvas()

        self.root.after(25, self._tick)


def main() -> None:
    root = tk.Tk()
    RicartAgrawalaSimulatorUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
