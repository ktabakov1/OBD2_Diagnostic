"""Desktop interface (Tkinter)."""

import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk
from urllib.parse import quote_plus

from . import bmw, e46, theme
from .adapters.base import AdapterError
from .adapters.elm327 import ELM327, list_ports, open_serial
from .kline import KLine, open_kline
from .pids import PIDS
from .scanner import PENDING, PERMANENT, STORED, Scanner
from .simulator import SimulatedELM327, SimulatedKLine

SIMULATOR = "Simulator (no hardware)"
TILE_COLUMNS = 3


class App:
    def __init__(self, root):
        self.root = root
        self.scanner = None
        self.live = False
        self.supported = []
        self.tiles = {}
        self.scanning = False
        self.module_rows = []
        self.e46_scanning = False
        self.e46_rows = []
        self.fonts = theme.apply(root)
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
        scale = max(1.0, self.root.winfo_fpixels("1i") / 96)
        width = min(int(860 * scale), self.root.winfo_screenwidth())
        height = min(int(600 * scale), self.root.winfo_screenheight())
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(int(720 * scale), width), min(int(460 * scale), height))

        header = ttk.Frame(self.root, style="Header.TFrame", padding=(16, 10))
        header.pack(fill="x")
        ttk.Label(
            header, text="OBD2 Diagnostic", style="Header.TLabel", font=self.fonts["title"]
        ).pack(side="left")
        self.state_label = ttk.Label(header, style="Header.TLabel")
        self.state_label.pack(side="right")
        self.state_dot = tk.Canvas(
            header, width=12, height=12, background=theme.HEADER, highlightthickness=0
        )
        self.state_dot.pack(side="right", padx=6)
        self.dot = self.state_dot.create_oval(1, 1, 11, 11, outline="")
        self._set_state("Disconnected", theme.MUTED)

        top = ttk.Frame(self.root, padding=(12, 10))
        top.pack(fill="x")
        ttk.Label(top, text="Port", style="Muted.TLabel").pack(side="left")
        self.port = ttk.Combobox(top, width=40, state="readonly")
        self.port.pack(side="left", padx=8, fill="x", expand=True)
        ttk.Button(top, text="Refresh", command=self.refresh_ports).pack(side="left")
        self.connect_button = ttk.Button(
            top, text="Connect", style="Accent.TButton", command=self.toggle_connection
        )
        self.connect_button.pack(side="left", padx=(8, 0))

        self.status = tk.StringVar(value="Choose a port and press Connect")
        ttk.Label(
            self.root, textvariable=self.status, style="Muted.TLabel", padding=(12, 6)
        ).pack(side="bottom", fill="x")

        tabs = ttk.Notebook(self.root)
        tabs.pack(fill="both", expand=True, padx=12)
        self.tabs = tabs
        self.buttons = []

        codes = self._page("Fault codes")
        bar = self._bar(codes)
        self._button(bar, "Read codes", self.read_codes, "Accent.TButton")
        self._button(bar, "Clear codes…", self.clear_codes, "Danger.TButton")
        self.codes = self._table(codes, ("Type", "ECU", "Code", "Description"), (100, 80, 80, 500))
        self.codes.tag_configure("Stored", foreground=theme.DANGER)
        self.codes.tag_configure("Pending", foreground="#b45309")
        self.codes.tag_configure("Permanent", foreground="#7c3aed")
        self.codes_hint = self._hint(self.codes, "Connect, then press Read codes")

        live = self._page("Live data")
        bar = self._bar(live)
        self.live_button = self._button(bar, "Start", self.toggle_live, "Accent.TButton")
        self.tile_area = self._scrollable(live)
        self.live_hint = self._hint(live, "Connect to see the values your car supports")

        modules = self._page("BMW D-CAN")
        bar = self._bar(modules)
        self._button(bar, "Scan main modules", lambda: self.scan_modules(bmw.MODULES), "Accent.TButton")
        self._button(bar, "Full scan", lambda: self.scan_modules(bmw.ALL_ADDRESSES))
        self.stop_button = ttk.Button(bar, text="Stop", command=self.stop_scan, state="disabled")
        self.stop_button.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Search code online", command=self.search_code).pack(side="right")
        self.modules = self._table(modules, ("Module", "Address", "Code", "Status"), (260, 80, 100, 340))
        self.modules.tag_configure("fault", foreground=theme.DANGER)
        self.modules.tag_configure("good", foreground=theme.MUTED)
        self.modules.bind("<Double-1>", lambda _: self.search_code())
        self.modules_hint = self._hint(self.modules, "Connect to a BMW, then scan")

        self._build_e46()

        vehicle = self._page("Vehicle")
        bar = self._bar(vehicle)
        self._button(bar, "Read vehicle info", self.read_info, "Accent.TButton")
        self.info = self._table(vehicle, ("Item", "Value"), (260, 460))
        self.info.tag_configure("bad", foreground=theme.DANGER)
        self.info_hint = self._hint(self.info, "Connect, then press Read vehicle info")

        log = self._page("Log")
        bar = self._bar(log)
        ttk.Button(bar, text="Copy", command=self.copy_log).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Clear log", command=self.clear_log).pack(side="left")
        self.log_text = tk.Text(
            log, state="disabled", font=self.fonts["mono"], background=theme.HEADER,
            foreground="#d7deea", relief="flat", padx=10, pady=8, highlightthickness=0,
        )
        self.log_text.tag_configure("sent", foreground="#7dd3fc")
        self.log_text.pack(fill="both", expand=True, pady=(10, 0))

    def _page(self, title):
        page = ttk.Frame(self.tabs, style="Card.TFrame", padding=12)
        self.tabs.add(page, text=title)
        return page

    def _bar(self, page):
        bar = ttk.Frame(page, style="Card.TFrame")
        bar.pack(fill="x")
        return bar

    def _button(self, parent, text, command, style="TButton"):
        button = ttk.Button(parent, text=text, command=command, style=style, state="disabled")
        button.pack(side="left", padx=(0, 6))
        self.buttons.append(button)
        return button

    def _table(self, parent, columns, widths):
        frame = ttk.Frame(parent, style="Card.TFrame")
        frame.pack(fill="both", expand=True, pady=(10, 0))
        table = ttk.Treeview(frame, columns=columns, show="headings", height=5)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=table.yview)
        table.configure(yscrollcommand=scroll.set)
        for column, width in zip(columns, widths):
            table.heading(column, text=column, anchor="w")
            table.column(column, width=width, anchor="w", stretch=column == columns[-1])
        table.tag_configure("stripe", background=theme.STRIPE)
        scroll.pack(side="right", fill="y")
        table.pack(side="left", fill="both", expand=True)
        return table

    def _fill(self, table, rows, tag=lambda row: ""):
        table.delete(*table.get_children())
        for index, row in enumerate(rows):
            tags = [tag(row), "stripe" if index % 2 else ""]
            table.insert("", "end", values=row, tags=[t for t in tags if t])

    def _hint(self, parent, text):
        """A message shown over an empty area."""
        hint = ttk.Label(parent, text=text, style="Muted.TLabel", background=theme.CARD)
        hint.place(relx=0.5, rely=0.5, anchor="center")
        return hint

    def _show_hint(self, hint, text):
        hint["text"] = text
        hint.place(relx=0.5, rely=0.5, anchor="center")
        hint.lift()

    def _scrollable(self, parent):
        frame = ttk.Frame(parent, style="Card.TFrame")
        frame.pack(fill="both", expand=True, pady=(10, 0))
        canvas = tk.Canvas(frame, background=theme.CARD, highlightthickness=0, height=100)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = ttk.Frame(canvas, style="Card.TFrame")
        window = canvas.create_window(0, 0, window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=(0, 0, e.width, e.height)))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        for column in range(TILE_COLUMNS):
            inner.columnconfigure(column, weight=1, uniform="tile")

        def wheel(event):
            over = str(self.root.winfo_containing(event.x_root, event.y_root))
            if over.startswith(str(canvas)) and inner.winfo_height() > canvas.winfo_height():
                up = event.num == 4 or event.delta > 0
                canvas.yview_scroll(-1 if up else 1, "units")

        for name in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.root.bind_all(name, wheel, add="+")
        return inner

    def _make_tiles(self, codes):
        self._clear_tiles()
        for index, code in enumerate(codes):
            pid = PIDS[code]
            tile = tk.Frame(
                self.tile_area, background=theme.STRIPE, padx=12, pady=8,
                highlightthickness=1, highlightbackground=theme.BORDER,
            )
            tile.grid(row=index // TILE_COLUMNS, column=index % TILE_COLUMNS,
                      sticky="nsew", padx=4, pady=4)
            tk.Label(tile, text=pid.name, background=theme.STRIPE, foreground=theme.MUTED).pack(
                anchor="w"
            )
            row = tk.Frame(tile, background=theme.STRIPE)
            row.pack(anchor="w")
            value = tk.StringVar(value="–")
            tk.Label(
                row, textvariable=value, font=self.fonts["value"],
                background=theme.STRIPE, foreground=theme.TEXT,
            ).pack(side="left")
            tk.Label(row, text=pid.unit, background=theme.STRIPE, foreground=theme.MUTED).pack(
                side="left", anchor="s", padx=4, pady=(0, 5)
            )
            self.tiles[code] = value

    def _clear_tiles(self):
        self.tiles = {}
        for child in self.tile_area.winfo_children():
            child.destroy()

    def _set_state(self, text, colour):
        self.state_label["text"] = text
        self.state_dot.itemconfigure(self.dot, fill=colour)

    def copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.log_text.get("1.0", "end-1c"))
        self.status.set("Log copied (it can contain your VIN)")

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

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
        self.log_text.insert("end", line, "sent" if line.startswith(">") else "")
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
        self.e46_port["values"] = [*self.ports, SIMULATOR]
        for box in (self.port, self.e46_port):
            if not box.get() or box.get() not in box["values"]:
                box.current(0)

    def toggle_connection(self):
        if self.scanner:
            self.disconnect()
            return
        choice = self.port.get()
        self.connect_button["state"] = "disabled"
        self.status.set("Connecting…")
        self._set_state("Connecting…", theme.WARN)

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
            self._set_state("Disconnected", theme.MUTED)
            self.show_error(exc)

        self.run(job, self._connected, failed)

    def _connected(self, result):
        self.scanner, self.supported = result
        self.connect_button.configure(text="Disconnect", state="normal")
        for button in self.buttons:
            button["state"] = "normal"
        self._make_tiles(self.supported)
        if self.supported:
            self.live_hint.place_forget()
        else:
            self._show_hint(self.live_hint, "The car reports no supported values")
        self.codes_hint["text"] = "Press Read codes"
        self.info_hint["text"] = "Press Read vehicle info"
        self._set_state("Connected", theme.GOOD)
        self.status.set(f"Connected: {self.scanner.adapter.protocol_name}")

    def disconnect(self):
        adapter, self.scanner = self.scanner.adapter, None
        self.live = False
        self.scanning = False
        self.module_rows = []
        self.stop_button["state"] = "disabled"
        self.modules.delete(*self.modules.get_children())
        self._show_hint(self.modules_hint, "Connect to a BMW, then scan")
        self.live_button["text"] = "Start"
        self.run(adapter.close, lambda _: None)
        self.connect_button["text"] = "Connect"
        for button in self.buttons:
            button["state"] = "disabled"
        for table in (self.codes, self.info):
            table.delete(*table.get_children())
        self._clear_tiles()
        self._show_hint(self.codes_hint, "Connect, then press Read codes")
        self._show_hint(self.info_hint, "Connect, then press Read vehicle info")
        self._show_hint(self.live_hint, "Connect to see the values your car supports")
        self._set_state("Disconnected", theme.MUTED)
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
            self._fill(self.codes, rows, tag=lambda row: row[0])
            if rows:
                self.codes_hint.place_forget()
            else:
                self._show_hint(self.codes_hint, "No fault codes found")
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
            if value is None:
                text = "–"
            elif PIDS[code].unit == "rpm":
                text = f"{value:.0f}"
            else:
                text = f"{value:.1f}".removesuffix(".0")
            self.tiles[code].set(text)
            self.root.after(20, self._live_step, index + 1, scanner)

        def failed(exc):
            if scanner is self.scanner:
                self.live = False
                self.live_button["text"] = "Start"
                self.show_error(exc)

        self.run(lambda: scanner.read_pid(code), done, failed)

    # -- BMW modules -------------------------------------------------------

    def scan_modules(self, addresses):
        scanner = self.scanner
        addresses = list(addresses)
        self.live = False
        self.live_button["text"] = "Start"
        self.scanning = True
        for button in self.buttons:  # nothing else may talk to the adapter now
            button["state"] = "disabled"
        self.stop_button["state"] = "normal"
        self.module_rows = []
        self.modules.delete(*self.modules.get_children())
        self._show_hint(self.modules_hint, "Scanning…")

        def failed(exc):
            if scanner is self.scanner:
                self._finish_scan(scanner, "Scan failed")
                self.show_error(exc)

        self.run(
            scanner.adapter.start_module_access,
            lambda _: self._scan_step(scanner, addresses, 0, 0),
            failed,
        )

    def _scan_step(self, scanner, addresses, index, found):
        if scanner is not self.scanner:
            return
        if not self.scanning or index >= len(addresses):
            word = "finished" if index >= len(addresses) else "stopped"
            self._finish_scan(scanner, f"Scan {word}: {found} module(s) answered")
            return
        address = addresses[index]
        name = bmw.MODULES.get(address, "Unknown module")
        self.status.set(f"Scanning 0x{address:02X} ({index + 1}/{len(addresses)})…")

        def add(code, status, tag):
            row = (name, f"0x{address:02X}", code, status)
            self.modules_hint.place_forget()
            stripe = "stripe" if len(self.module_rows) % 2 else ""
            self.module_rows.append(row)
            self.modules.insert("", "end", values=row, tags=[t for t in (tag, stripe) if t])

        def done(faults):
            if scanner is not self.scanner:
                return
            if faults:
                for code, status in faults:
                    add(code, status, "fault")
            elif faults is not None:
                add("–", "no faults", "good")
            self._scan_step(scanner, addresses, index + 1, found + (faults is not None))

        def failed(exc):
            if scanner is self.scanner:  # one bad module must not end the scan
                add("–", str(exc), "good")
                self._scan_step(scanner, addresses, index + 1, found + 1)

        self.run(lambda: bmw.read_faults(scanner.adapter, address), done, failed)

    def _finish_scan(self, scanner, message):
        self.scanning = False
        self.stop_button["state"] = "disabled"

        def restored(_):
            if scanner is self.scanner:
                for button in self.buttons:
                    button["state"] = "normal"
                self.status.set(message)
                if not self.module_rows:
                    self._show_hint(self.modules_hint, "No module answered")

        self.run(scanner.adapter.end_module_access, restored)

    def stop_scan(self):
        self.scanning = False

    def search_code(self):
        self._search(self.modules, "BMW")

    def _search(self, table, car):
        selected = table.selection()
        values = table.item(selected[0], "values") if selected else None
        if not values or values[2] in ("–", "?"):
            self.status.set("Select a fault code first")
            return
        query = quote_plus(f"{car} fault code {values[2]} {values[0]}")
        webbrowser.open(f"https://www.google.com/search?q={query}")

    # -- BMW E46 over K-line (its own cable, not the ELM327) -----------------

    def _build_e46(self):
        page = self._page("E46 K-line")
        bar = self._bar(page)
        ttk.Label(bar, text="K+DCAN cable", style="Muted.TLabel", background=theme.CARD).pack(
            side="left"
        )
        self.e46_port = ttk.Combobox(bar, state="readonly")
        self.e46_port.pack(side="left", padx=8, fill="x", expand=True)
        bar = self._bar(page)
        bar.pack_configure(pady=(8, 0))
        self.e46_buttons = []
        for text, addresses, style in (
            ("Scan main modules", e46.MODULES, "Accent.TButton"),
            ("Full scan", e46.ALL_ADDRESSES, "TButton"),
        ):
            button = ttk.Button(
                bar, text=text, style=style, command=lambda a=addresses: self.scan_e46(a)
            )
            button.pack(side="left", padx=(0, 6))
            self.e46_buttons.append(button)
        self.e46_stop = ttk.Button(bar, text="Stop", command=self.stop_e46, state="disabled")
        self.e46_stop.pack(side="left")
        ttk.Button(
            bar, text="Search code online",
            command=lambda: self._search(self.e46_table, "BMW E46"),
        ).pack(side="right")
        self.e46_table = self._table(page, ("Module", "Address", "Code", "Details"), (250, 80, 70, 380))
        self.e46_table.tag_configure("fault", foreground=theme.DANGER)
        self.e46_table.tag_configure("good", foreground=theme.MUTED)
        self.e46_table.bind("<Double-1>", lambda _: self._search(self.e46_table, "BMW E46"))
        self.e46_hint = self._hint(self.e46_table, "Plug in the cable, ignition on, then scan")

    def scan_e46(self, addresses):
        choice = self.e46_port.get()
        addresses = list(addresses)
        self.e46_scanning = True
        for button in self.e46_buttons:
            button["state"] = "disabled"
        self.e46_stop["state"] = "normal"
        self.e46_rows = []
        self.e46_table.delete(*self.e46_table.get_children())
        self._show_hint(self.e46_hint, "Scanning…")

        def job():
            transport = SimulatedKLine() if choice == SIMULATOR else open_kline(self.ports[choice])
            return KLine(transport, log=self._log)

        def failed(exc):
            self._finish_e46(None, "Scan failed")
            self.show_error(exc)

        self.run(job, lambda link: self._e46_step(link, addresses, 0, 0), failed)

    def _e46_step(self, link, addresses, index, found):
        if not self.e46_scanning or index >= len(addresses):
            word = "finished" if index >= len(addresses) else "stopped"
            self._finish_e46(link, f"E46 scan {word}: {found} module(s) answered")
            return
        address = addresses[index]
        name = e46.MODULES.get(address, "Unknown module")
        self.status.set(f"Scanning 0x{address:02X} ({index + 1}/{len(addresses)})…")

        def add(code, detail, tag):
            row = (name, f"0x{address:02X}", code, detail)
            self.e46_hint.place_forget()
            stripe = "stripe" if len(self.e46_rows) % 2 else ""
            self.e46_rows.append(row)
            self.e46_table.insert("", "end", values=row, tags=[t for t in (tag, stripe) if t])

        def done(faults):
            if faults:
                for code, detail in faults:
                    add(code, detail, "fault")
            elif faults is not None:
                add("–", "no faults", "good")
            self._e46_step(link, addresses, index + 1, found + (faults is not None))

        def failed(exc):
            if str(exc).startswith(("No echo", "Connection")):  # the cable, not a module
                self._finish_e46(link, "Scan failed")
                self.show_error(exc)
            else:
                add("–", str(exc), "good")
                self._e46_step(link, addresses, index + 1, found + 1)

        self.run(lambda: e46.read_faults(link, address), done, failed)

    def _finish_e46(self, link, message):
        self.e46_scanning = False
        if link:
            self.run(link.close, lambda _: None)
        for button in self.e46_buttons:
            button["state"] = "normal"
        self.e46_stop["state"] = "disabled"
        self.status.set(message)
        if not self.e46_rows:
            self._show_hint(self.e46_hint, "No module answered")

    def stop_e46(self):
        self.e46_scanning = False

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
            def tag(row):
                return "bad" if row[1] in ("ON", "NOT ready") else ""

            self._fill(self.info, rows, tag)
            self.info_hint.place_forget()

        self.run(job, done)


def main():
    theme.enable_high_dpi()
    root = tk.Tk()
    App(root)
    root.mainloop()
