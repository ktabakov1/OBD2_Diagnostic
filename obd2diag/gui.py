"""Desktop interface (Tkinter)."""

import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from .adapters.base import AdapterError
from .adapters.elm327 import ELM327, list_ports, open_serial
from .pids import PIDS
from .scanner import PENDING, PERMANENT, STORED, Scanner
from .simulator import SimulatedELM327

SIMULATOR = "Simulator (no hardware)"


class App:
    def __init__(self, root):
        self.root = root
        self.scanner = None
        self.live = False
        self.supported = []
        # All adapter traffic runs on one worker thread so commands never overlap.
        self.jobs = queue.Queue()
        self.results = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()
        self._build()
        self.refresh_ports()
        self._poll()

    # -- layout ------------------------------------------------------------

    def _build(self):
        self.root.title("OBD2 Diagnostic")
        self.root.geometry("760x520")

        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Port").pack(side="left")
        self.port = ttk.Combobox(top, width=44, state="readonly")
        self.port.pack(side="left", padx=6)
        ttk.Button(top, text="Refresh", command=self.refresh_ports).pack(side="left")
        self.connect_button = ttk.Button(top, text="Connect", command=self.toggle_connection)
        self.connect_button.pack(side="left", padx=6)

        self.status = tk.StringVar(value="Not connected")
        ttk.Label(self.root, textvariable=self.status, padding=(8, 2)).pack(
            side="bottom", fill="x"
        )

        tabs = ttk.Notebook(self.root)
        tabs.pack(fill="both", expand=True, padx=8)
        self.buttons = []

        codes = ttk.Frame(tabs, padding=8)
        tabs.add(codes, text="Fault codes")
        bar = ttk.Frame(codes)
        bar.pack(fill="x")
        self._button(bar, "Read codes", self.read_codes)
        self._button(bar, "Clear codes…", self.clear_codes)
        self.codes = self._table(codes, ("Type", "ECU", "Code", "Description"), (90, 70, 70, 460))

        live = ttk.Frame(tabs, padding=8)
        tabs.add(live, text="Live data")
        bar = ttk.Frame(live)
        bar.pack(fill="x")
        self.live_button = self._button(bar, "Start", self.toggle_live)
        self.values = self._table(live, ("Parameter", "Value", "Unit"), (380, 160, 100))

        vehicle = ttk.Frame(tabs, padding=8)
        tabs.add(vehicle, text="Vehicle")
        bar = ttk.Frame(vehicle)
        bar.pack(fill="x")
        self._button(bar, "Read vehicle info", self.read_info)
        self.info = self._table(vehicle, ("Item", "Value"), (260, 420))

        log = ttk.Frame(tabs, padding=8)
        tabs.add(log, text="Log")
        self.log_text = tk.Text(log, state="disabled", font=("Courier", 10))
        self.log_text.pack(fill="both", expand=True)
        self.tabs = tabs

    def _button(self, parent, text, command):
        button = ttk.Button(parent, text=text, command=command, state="disabled")
        button.pack(side="left", padx=(0, 6))
        self.buttons.append(button)
        return button

    def _table(self, parent, columns, widths):
        table = ttk.Treeview(parent, columns=columns, show="headings")
        for column, width in zip(columns, widths):
            table.heading(column, text=column, anchor="w")
            table.column(column, width=width, anchor="w")
        table.pack(fill="both", expand=True, pady=(8, 0))
        return table

    # -- worker plumbing ---------------------------------------------------

    def _worker(self):
        while True:
            job, done, failed = self.jobs.get()
            try:
                self.results.put((done, job()))
            except Exception as exc:  # reported in the UI
                self.results.put((failed, exc))

    def run(self, job, done, failed=None):
        self.jobs.put((job, done, failed or self.show_error))

    def _poll(self):
        while not self.results.empty():
            callback, value = self.results.get()
            callback(value)
        self.root.after(50, self._poll)

    def _log(self, direction, text):
        self.results.put((self._append_log, f"{direction} {text}\n"))

    def _append_log(self, line):
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line)
        lines = int(self.log_text.index("end-1c").split(".")[0])
        if lines > 2000:
            self.log_text.delete("1.0", f"{lines - 2000}.0")
        self.log_text.configure(state="disabled")
        self.log_text.see("end")

    def show_error(self, exc):
        message = str(exc) if isinstance(exc, AdapterError) else repr(exc)
        self.status.set(message)
        messagebox.showerror("OBD2 Diagnostic", message)

    # -- actions -----------------------------------------------------------

    def refresh_ports(self):
        self.ports = {f"{device} - {name}": device for device, name in list_ports()}
        self.port["values"] = [*self.ports, SIMULATOR]
        if not self.port.get() or self.port.get() not in self.port["values"]:
            self.port.current(0)

    def toggle_connection(self):
        if self.scanner:
            self.disconnect()
            return
        choice = self.port.get()
        self.connect_button["state"] = "disabled"
        self.status.set("Connecting…")

        def job():
            transport = (
                SimulatedELM327() if choice == SIMULATOR else open_serial(self.ports[choice])
            )
            adapter = ELM327(transport, log=self._log)
            try:
                adapter.connect()
                scanner = Scanner(adapter)
                supported = sorted(scanner.supported_pids() & PIDS.keys())
            except Exception:
                adapter.close()
                raise
            return scanner, supported

        def failed(exc):
            self.connect_button["state"] = "normal"
            self.show_error(exc)

        self.run(job, self._connected, failed)

    def _connected(self, result):
        self.scanner, self.supported = result
        self.connect_button.configure(text="Disconnect", state="normal")
        for button in self.buttons:
            button["state"] = "normal"
        self.values.delete(*self.values.get_children())
        for code in self.supported:
            self.values.insert("", "end", iid=str(code), values=(PIDS[code].name, "", PIDS[code].unit))
        self.status.set(f"Connected: {self.scanner.adapter.protocol_name}")

    def disconnect(self):
        adapter, self.scanner = self.scanner.adapter, None
        self.live = False
        self.live_button["text"] = "Start"
        self.run(adapter.close, lambda _: None)
        self.connect_button["text"] = "Connect"
        for button in self.buttons:
            button["state"] = "disabled"
        for table in (self.codes, self.values, self.info):
            table.delete(*table.get_children())
        self.status.set("Not connected")

    def read_codes(self):
        scanner = self.scanner
        self.status.set("Reading codes…")

        def job():
            rows = []
            for label, mode in (("Stored", STORED), ("Pending", PENDING), ("Permanent", PERMANENT)):
                rows += [(label, *item) for item in scanner.read_codes(mode)]
            return rows

        def done(rows):
            if scanner is not self.scanner:
                return
            self.codes.delete(*self.codes.get_children())
            for row in rows:
                self.codes.insert("", "end", values=row)
            self.status.set(f"{len(rows)} code(s) found")

        self.run(job, done)

    def clear_codes(self):
        if not messagebox.askyesno(
            "Clear codes",
            "This erases fault codes, freeze frame data and readiness results.\n"
            "Note the codes down first. Turn the ignition on with the engine off.\n\n"
            "Clear now?",
            icon="warning",
        ):
            return
        scanner = self.scanner

        def done(_):
            if scanner is self.scanner:
                self.read_codes()

        self.run(scanner.clear_codes, done)

    def toggle_live(self):
        self.live = not self.live
        self.live_button["text"] = "Stop" if self.live else "Start"
        if self.live:
            self._live_step(0, self.scanner)

    def _live_step(self, index, scanner):
        """Read one PID, then queue the next so other actions can run between."""
        if not self.live or scanner is not self.scanner or not self.supported:
            return
        code = self.supported[index % len(self.supported)]

        def done(value):
            if scanner is not self.scanner:
                return
            text = "-" if value is None else f"{value:.1f}".removesuffix(".0")
            self.values.set(str(code), "Value", text)
            self.root.after(20, self._live_step, index + 1, scanner)

        def failed(exc):
            if scanner is self.scanner:
                self.live = False
                self.live_button["text"] = "Start"
                self.show_error(exc)

        self.run(lambda: scanner.read_pid(code), done, failed)

    def read_info(self):
        scanner = self.scanner

        def job():
            rows = [("VIN", scanner.vin() or "not reported")]
            rows += scanner.adapter.info().items()
            ready = scanner.readiness()
            if ready:
                rows.append(("Check engine light", "ON" if ready["mil"] else "off"))
                rows.append(("Confirmed codes", ready["count"]))
                for name, complete in ready["monitors"].items():
                    rows.append((f"Monitor: {name}", "ready" if complete else "NOT ready"))
            return rows

        def done(rows):
            if scanner is not self.scanner:
                return
            self.info.delete(*self.info.get_children())
            for row in rows:
                self.info.insert("", "end", values=row)

        self.run(job, done)


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()
