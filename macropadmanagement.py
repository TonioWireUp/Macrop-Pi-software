import ctypes
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import serial
import serial.tools.list_ports

# Enable crisp High-DPI rendering on Windows
if sys.platform.startswith("win"):
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

WIFI_TARGET_LABEL = "WiFi (192.168.42.1)"
WIFI_CFG_URL = "http://192.168.42.1/cfg"
WIFI_OTA_URL = "http://192.168.42.1/update"

ACTION_PRESETS = [
    "NONE",
    "KEY:s", "KEY:r", "KEY:c", "KEY:y", "KEY:e", "KEY:l", "KEY:d",
    "CTRL:z", "CTRL:y", "CTRL:c", "CTRL:v", "CTRL:s",
    "MEDIA:PLAY", "MEDIA:NEXT", "MEDIA:PREV", "MEDIA:MUTE",
    "APP:spotify:", "APP:calc", "APP:notepad", "APP:chrome", "APP:code"
]

KNOB_ACTIONS = ["VOL", "ZOOM"]

# Modern Dark Slate Palette
BG_APP      = "#13141f"
BG_PANEL    = "#1b1d2b"
BG_CARD     = "#24273a"
BG_CARD_HOV = "#2f334d"
BG_INPUT    = "#161824"
BORDER_SUB  = "#363a54"
ACCENT_BLUE = "#7aa2f7"
ACCENT_CYAN = "#7dcfff"
ACCENT_GRN  = "#9ece6a"
ACCENT_RED  = "#f7768e"
ACCENT_YLW  = "#e0af68"
TEXT_PRI    = "#e2e8f0"
TEXT_SEC    = "#94a3b8"
TEXT_DARK   = "#0f172a"


class MacropadStudioApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Pico Macropad Studio")
        self.root.configure(bg=BG_APP)

        scale = self._get_dpi_scale()
        win_w = int(980 * scale)
        win_h = int(640 * scale)
        self.root.geometry(f"{win_w}x{win_h}")
        self.root.minsize(int(880 * scale), int(580 * scale))

        self.modes = [
            {
                "name": "PLAYER",
                "knob": "VOL",
                "labels": ["--", "--", "<<", "||", ">>", "--", "--", "--", "--", "--"],
                "actions": [
                    "NONE", "NONE", "MEDIA:PREV", "MEDIA:PLAY", "MEDIA:NEXT",
                    "NONE", "NONE", "NONE", "NONE", "NONE"
                ]
            },
            {
                "name": "FUSION",
                "knob": "ZOOM",
                "labels": ["s", "r", "c", "y", "e", "--", "--", "--", "--", "--"],
                "actions": [
                    "KEY:s", "KEY:r", "KEY:c", "KEY:y", "KEY:e",
                    "NONE", "NONE", "NONE", "NONE", "NONE"
                ]
            }
        ]
        self.active_mode_idx = 0
        self.selected_target = ("KEY", 0)
        self._busy = False
        self.active_page = "MODES"  # "MODES" | "OTA"
        self.ota_bin_path = ""

        self._setup_styles()
        self._build_header_bar()

        # Container principale delle due pagine (MODES & KEYS vs FIRMWARE OTA)
        self.pages_root = tk.Frame(self.root, bg=BG_APP)
        self.pages_root.pack(fill="both", expand=True)

        self.modes_page = tk.Frame(self.pages_root, bg=BG_APP)
        self.ota_page = tk.Frame(self.pages_root, bg=BG_APP)

        self._build_mode_tabs(self.modes_page)
        self._build_workspace(self.modes_page)
        self._build_inspector(self.modes_page)

        self._build_ota_page(self.ota_page)

        self.switch_page("MODES")
        self.refresh_ui()

    def _get_dpi_scale(self):
        try:
            dpi = self.root.winfo_fpixels("1i")
            return max(1.0, dpi / 96.0)
        except Exception:
            return 1.0

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")

        style.configure("App.TFrame", background=BG_APP)
        style.configure("Panel.TFrame", background=BG_PANEL)
        style.configure("Card.TFrame", background=BG_CARD)

        style.configure(
            "CardLabel.TLabel",
            background=BG_CARD,
            foreground=TEXT_SEC,
            font=("Segoe UI", 9, "bold")
        )

        style.configure(
            "Modern.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_CARD,
            foreground=TEXT_PRI,
            arrowcolor=ACCENT_BLUE,
            bordercolor=BORDER_SUB,
            lightcolor=BORDER_SUB,
            darkcolor=BORDER_SUB,
            padding=5
        )
        style.map(
            "Modern.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", TEXT_PRI)],
            selectbackground=[("readonly", BG_INPUT)],
            selectforeground=[("readonly", TEXT_PRI)]
        )

        style.configure(
            "Modern.TEntry",
            fieldbackground=BG_INPUT,
            foreground=TEXT_PRI,
            insertcolor=ACCENT_BLUE,
            bordercolor=BORDER_SUB,
            lightcolor=BORDER_SUB,
            darkcolor=BORDER_SUB,
            padding=5
        )

        style.configure(
            "OTA.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT_BLUE,
            bordercolor=BORDER_SUB,
            lightcolor=ACCENT_BLUE,
            darkcolor=ACCENT_BLUE,
            thickness=14
        )

    def _make_flat_btn(self, parent, text, bg, fg, cmd, padx=12, pady=6):
        btn = tk.Button(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            activebackground=ACCENT_CYAN if bg == ACCENT_BLUE else BG_CARD_HOV,
            activeforeground=TEXT_DARK if bg in (ACCENT_BLUE, ACCENT_GRN, ACCENT_RED, ACCENT_YLW) else TEXT_PRI,
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            bd=0,
            padx=padx,
            pady=pady,
            cursor="hand2",
            command=cmd
        )
        return btn

    def _build_header_bar(self):
        header = tk.Frame(self.root, bg=BG_PANEL, padx=18, pady=12)
        header.pack(fill="x")

        left = tk.Frame(header, bg=BG_PANEL)
        left.pack(side="left")

        tk.Label(
            left, text="PICO MACROPAD STUDIO",
            bg=BG_PANEL, fg=ACCENT_BLUE, font=("Segoe UI", 11, "bold")
        ).pack(anchor="w")

        self.storage_var = tk.StringVar()
        tk.Label(
            left, textvariable=self.storage_var,
            bg=BG_PANEL, fg=TEXT_SEC, font=("Consolas", 9)
        ).pack(anchor="w", pady=(2, 0))

        # Selettore principale scheda: MODES & KEYS | FIRMWARE OTA
        nav_grp = tk.Frame(header, bg=BG_INPUT, padx=4, pady=4, highlightthickness=1, highlightbackground=BORDER_SUB)
        nav_grp.pack(side="left", padx=(24, 0))

        self.nav_modes_btn = self._make_flat_btn(
            nav_grp, "MODES & KEYS", ACCENT_BLUE, TEXT_DARK, lambda: self.switch_page("MODES"), padx=12, pady=5
        )
        self.nav_modes_btn.pack(side="left", padx=(0, 4))

        self.nav_ota_btn = self._make_flat_btn(
            nav_grp, "FIRMWARE OTA", BG_INPUT, TEXT_SEC, lambda: self.switch_page("OTA"), padx=12, pady=5
        )
        self.nav_ota_btn.pack(side="left")

        right = tk.Frame(header, bg=BG_PANEL)
        right.pack(side="right")

        self.file_grp = tk.Frame(right, bg=BG_PANEL)
        self.file_grp.pack(side="left", padx=(0, 14))

        self._make_flat_btn(
            self.file_grp, "Import JSON", BG_CARD, TEXT_PRI, self.import_json_file
        ).pack(side="left", padx=3)

        self._make_flat_btn(
            self.file_grp, "Export JSON", BG_CARD, TEXT_PRI, self.export_json_file
        ).pack(side="left", padx=3)

        self.sep_bar = tk.Frame(right, bg=BORDER_SUB, width=1, height=28)
        self.sep_bar.pack(side="left", padx=6)

        self.hw_grp = tk.Frame(right, bg=BG_PANEL)
        self.hw_grp.pack(side="left", padx=(8, 0))

        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(
            self.hw_grp, textvariable=self.port_var, width=19,
            state="readonly", style="Modern.TCombobox", font=("Segoe UI", 9)
        )
        self.port_combo.pack(side="left", padx=4)
        self.refresh_ports()

        self._make_flat_btn(
            self.hw_grp, "↻", BG_CARD, TEXT_PRI, self.refresh_ports, padx=8
        ).pack(side="left", padx=2)

        self.read_btn = self._make_flat_btn(
            self.hw_grp, "Read Pico", BG_CARD, ACCENT_CYAN, self.load_from_device
        )
        self.read_btn.pack(side="left", padx=4)

        self.flash_btn = self._make_flat_btn(
            self.hw_grp, "Flash to Pico", ACCENT_BLUE, TEXT_DARK, self.save_to_device
        )
        self.flash_btn.pack(side="left", padx=(4, 0))

        tk.Frame(self.root, bg=BORDER_SUB, height=1).pack(fill="x")

    def switch_page(self, page_name):
        if self._busy:
            return
        self.active_page = page_name
        if page_name == "MODES":
            self.ota_page.pack_forget()
            self.modes_page.pack(fill="both", expand=True)
            self.nav_modes_btn.config(bg=ACCENT_BLUE, fg=TEXT_DARK)
            self.nav_ota_btn.config(bg=BG_INPUT, fg=TEXT_SEC)
            self.file_grp.pack(side="left", padx=(0, 14))
            self.sep_bar.pack(side="left", padx=6)
            self.hw_grp.pack(side="left", padx=(8, 0))
        else:
            self.modes_page.pack_forget()
            self.ota_page.pack(fill="both", expand=True)
            self.nav_modes_btn.config(bg=BG_INPUT, fg=TEXT_SEC)
            self.nav_ota_btn.config(bg=ACCENT_YLW, fg=TEXT_DARK)
            self.file_grp.pack_forget()
            self.sep_bar.pack_forget()
            self.hw_grp.pack_forget()

    def _build_mode_tabs(self, parent):
        tab_bar = tk.Frame(parent, bg=BG_APP, padx=18, pady=10)
        tab_bar.pack(fill="x")

        self.tabs_container = tk.Frame(tab_bar, bg=BG_APP)
        self.tabs_container.pack(side="left", fill="x", expand=True)

        actions = tk.Frame(tab_bar, bg=BG_APP)
        actions.pack(side="right")

        self._make_flat_btn(
            actions, "+ New Mode", ACCENT_GRN, TEXT_DARK, self.add_mode
        ).pack(side="left", padx=4)

        self._make_flat_btn(
            actions, "Delete Mode", BG_CARD, ACCENT_RED, self.delete_mode
        ).pack(side="left", padx=(4, 0))

    def _build_workspace(self, parent):
        outer = tk.Frame(parent, bg=BG_APP, padx=18, pady=4)
        outer.pack(fill="both", expand=True)

        deck = tk.Frame(
            outer, bg=BG_PANEL, padx=22, pady=20,
            highlightthickness=1, highlightbackground=BORDER_SUB
        )
        deck.pack(fill="both", expand=True)

        left_col = tk.Frame(deck, bg=BG_PANEL)
        left_col.pack(side="left", padx=(0, 28), fill="y")

        tk.Label(
            left_col, text="OLED LIVE PREVIEW",
            bg=BG_PANEL, fg=TEXT_SEC, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", pady=(0, 6))

        self.oled_canvas = tk.Canvas(
            left_col, width=192, height=96, bg="#090a10",
            highlightthickness=2, highlightbackground=BORDER_SUB
        )
        self.oled_canvas.pack(pady=(0, 18))

        tk.Label(
            left_col, text="ROTARY ENCODER",
            bg=BG_PANEL, fg=TEXT_SEC, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", pady=(0, 6))

        self.knob_canvas = tk.Canvas(
            left_col, width=192, height=150, bg=BG_PANEL,
            highlightthickness=0, cursor="hand2"
        )
        self.knob_canvas.pack()
        self.knob_canvas.bind("<Button-1>", lambda e: self.select_target("KNOB", 0))

        right_col = tk.Frame(deck, bg=BG_PANEL)
        right_col.pack(side="left", fill="both", expand=True)

        tk.Label(
            right_col, text="2x5 MECHANICAL SWITCH MATRIX (CLICK A KEY TO CONFIGURE)",
            bg=BG_PANEL, fg=TEXT_SEC, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", pady=(0, 8))

        grid_box = tk.Frame(right_col, bg=BG_PANEL)
        grid_box.pack(fill="both", expand=True)

        self.key_tiles = []
        for r in range(2):
            for c in range(5):
                idx = r * 5 + c
                tile = tk.Frame(
                    grid_box, bg=BG_CARD, padx=10, pady=10,
                    highlightthickness=2, highlightbackground=BORDER_SUB,
                    cursor="hand2"
                )
                tile.grid(row=r, column=c, padx=6, pady=6, sticky="nsew")

                top_lbl = tk.Label(
                    tile, text=f"K{idx+1}", bg=BG_CARD, fg=TEXT_SEC,
                    font=("Segoe UI", 8, "bold"), cursor="hand2"
                )
                top_lbl.pack(anchor="w")

                mid_lbl = tk.Label(
                    tile, text="--", bg=BG_CARD, fg=TEXT_PRI,
                    font=("Segoe UI", 14, "bold"), cursor="hand2"
                )
                mid_lbl.pack(expand=True, pady=(4, 4))

                bot_lbl = tk.Label(
                    tile, text="NONE", bg=BG_CARD, fg=ACCENT_CYAN,
                    font=("Consolas", 8), cursor="hand2"
                )
                bot_lbl.pack(anchor="s")

                for widget in (tile, top_lbl, mid_lbl, bot_lbl):
                    widget.bind("<Button-1>", lambda e, i=idx: self.select_target("KEY", i))

                self.key_tiles.append((tile, top_lbl, mid_lbl, bot_lbl))

        for c in range(5):
            grid_box.columnconfigure(c, weight=1, uniform="col")
        for r in range(2):
            grid_box.rowconfigure(r, weight=1, uniform="row")

    def _build_inspector(self, parent):
        outer = tk.Frame(parent, bg=BG_APP, padx=18)
        outer.pack(fill="x", pady=(8, 16))

        insp = tk.Frame(
            outer, bg=BG_CARD, padx=18, pady=14,
            highlightthickness=1, highlightbackground=BORDER_SUB
        )
        insp.pack(fill="x")

        ttk.Label(insp, text="MODE NAME", style="CardLabel.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.mode_name_var = tk.StringVar()
        mode_entry = ttk.Entry(insp, textvariable=self.mode_name_var, width=12, style="Modern.TEntry", font=("Segoe UI", 10, "bold"))
        mode_entry.grid(row=0, column=1, padx=(0, 22))
        mode_entry.bind("<KeyRelease>", self.on_mode_name_change)

        self.target_title_var = tk.StringVar(value="KEY K1")
        tk.Label(
            insp, textvariable=self.target_title_var,
            bg=BG_CARD, fg=ACCENT_YLW, font=("Segoe UI", 10, "bold")
        ).grid(row=0, column=2, padx=(0, 22))

        self.lbl_caption = ttk.Label(insp, text="OLED LABEL", style="CardLabel.TLabel")
        self.lbl_caption.grid(row=0, column=3, padx=(0, 8))
        self.key_label_var = tk.StringVar()
        self.key_label_entry = ttk.Entry(insp, textvariable=self.key_label_var, width=8, style="Modern.TEntry", font=("Segoe UI", 10))
        self.key_label_entry.grid(row=0, column=4, padx=(0, 22))
        self.key_label_entry.bind("<KeyRelease>", self.on_control_change)

        ttk.Label(insp, text="HID ACTION", style="CardLabel.TLabel").grid(row=0, column=5, padx=(0, 8))
        self.action_var = tk.StringVar()
        self.action_combo = ttk.Combobox(insp, textvariable=self.action_var, width=20, style="Modern.TCombobox", font=("Consolas", 10))
        self.action_combo.grid(row=0, column=6)
        self.action_combo.bind("<<ComboboxSelected>>", self.on_control_change)
        self.action_combo.bind("<KeyRelease>", self.on_control_change)

    # --- Scheda FIRMWARE OTA ---
    def _build_ota_page(self, parent):
        outer = tk.Frame(parent, bg=BG_APP, padx=18, pady=18)
        outer.pack(fill="both", expand=True)

        card = tk.Frame(
            outer, bg=BG_PANEL, padx=32, pady=28,
            highlightthickness=1, highlightbackground=BORDER_SUB
        )
        card.place(relx=0.5, rely=0.5, anchor="center", width=620)

        tk.Label(
            card, text="RP2040W WIRELESS FIRMWARE UPDATER",
            bg=BG_PANEL, fg=ACCENT_YLW, font=("Segoe UI", 9, "bold")
        ).pack(anchor="w")

        tk.Label(
            card, text="Flash New Firmware (.bin)",
            bg=BG_PANEL, fg=TEXT_PRI, font=("Segoe UI", 16, "bold")
        ).pack(anchor="w", pady=(4, 10))

        steps_box = tk.Frame(
            card, bg=BG_CARD, padx=16, pady=14,
            highlightthickness=1, highlightbackground=BORDER_SUB
        )
        steps_box.pack(fill="x", pady=(0, 18))

        instructions = (
            "1. In Arduino IDE export the binary via  Sketch -> Export Compiled Binary (.bin).\n"
            "2. On the macropad rotate to  SYS INFO  and press  K1  (WiFi AP [K1]: ON).\n"
            "3. Connect your PC Wi-Fi to  PicoW-Macropad-OTA  (password: 12345678)."
        )
        tk.Label(
            steps_box, text=instructions, justify="left",
            bg=BG_CARD, fg=TEXT_SEC, font=("Segoe UI", 9)
        ).pack(anchor="w")

        file_row = tk.Frame(
            card, bg=BG_INPUT, padx=14, pady=14,
            highlightthickness=1, highlightbackground=BORDER_SUB
        )
        file_row.pack(fill="x", pady=(0, 18))

        info_col = tk.Frame(file_row, bg=BG_INPUT)
        info_col.pack(side="left", fill="x", expand=True)

        self.ota_file_var = tk.StringVar(value="No .bin firmware file selected")
        tk.Label(
            info_col, textvariable=self.ota_file_var,
            bg=BG_INPUT, fg=TEXT_PRI, font=("Segoe UI", 10, "bold")
        ).pack(anchor="w")

        self.ota_meta_var = tk.StringVar(value="Max size: 700 KB  •  Target: http://192.168.42.1/update")
        tk.Label(
            info_col, textvariable=self.ota_meta_var,
            bg=BG_INPUT, fg=TEXT_SEC, font=("Consolas", 8)
        ).pack(anchor="w", pady=(3, 0))

        self.ota_browse_btn = self._make_flat_btn(
            file_row, "Select .bin", BG_CARD, ACCENT_CYAN, self.select_ota_bin, padx=14, pady=8
        )
        self.ota_browse_btn.pack(side="right")

        self.ota_flash_btn = self._make_flat_btn(
            card, "Upload & Flash Firmware", ACCENT_BLUE, TEXT_DARK, self.start_ota_flash, padx=16, pady=10
        )
        self.ota_flash_btn.pack(fill="x")
        self.ota_flash_btn.config(state="disabled")

        self.ota_prog_var = tk.DoubleVar(value=0.0)
        self.ota_prog_bar = ttk.Progressbar(
            card, variable=self.ota_prog_var, maximum=100.0,
            style="OTA.Horizontal.TProgressbar"
        )
        self.ota_prog_bar.pack(fill="x", pady=(16, 6))

        self.ota_status_var = tk.StringVar(value="Ready.")
        self.ota_status_lbl = tk.Label(
            card, textvariable=self.ota_status_var,
            bg=BG_PANEL, fg=TEXT_SEC, font=("Segoe UI", 9, "bold")
        )
        self.ota_status_lbl.pack(anchor="w")

    def select_ota_bin(self):
        if self._busy:
            return
        path = filedialog.askopenfilename(
            title="Select Compiled Pico W Firmware (.bin)",
            filetypes=[("Compiled Binary", "*.bin"), ("All Files", "*.*")]
        )
        if not path:
            return
        size_kb = os.path.getsize(path) / 1024.0
        self.ota_bin_path = path
        self.ota_file_var.set(os.path.basename(path))
        if size_kb > 685.0:
            self.ota_meta_var.set(f"Size: {size_kb:.1f} KB (WARNING: exceeds 700 KB partition limit!)")
            self.ota_status_lbl.config(fg=ACCENT_RED)
            self.ota_status_var.set("Binary too large for OTA partition.")
            self.ota_flash_btn.config(state="disabled")
        else:
            self.ota_meta_var.set(f"Size: {size_kb:.1f} KB  •  Target: {WIFI_OTA_URL}")
            self.ota_status_lbl.config(fg=TEXT_SEC)
            self.ota_status_var.set("Firmware ready to flash.")
            self.ota_prog_var.set(0.0)
            self.ota_flash_btn.config(state="normal")

    def start_ota_flash(self):
        if self._busy or not self.ota_bin_path or not os.path.isfile(self.ota_bin_path):
            return

        self._busy = True
        self.ota_browse_btn.config(state="disabled")
        self.ota_flash_btn.config(state="disabled", text="Flashing Firmware...")
        self.ota_status_lbl.config(fg=ACCENT_CYAN)
        self.ota_status_var.set("Connecting to 192.168.42.1 and uploading binary...")
        self.ota_prog_var.set(10.0)

        bin_path = self.ota_bin_path

        def worker():
            try:
                with open(bin_path, "rb") as f:
                    fw_bytes = f.read()

                boundary = "----PicoMacropadBoundary" + uuid.uuid4().hex
                filename = os.path.basename(bin_path)
                header_part = (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="firmware"; filename="{filename}"\r\n'
                    f"Content-Type: application/octet-stream\r\n\r\n"
                ).encode("utf-8")
                footer_part = f"\r\n--{boundary}--\r\n".encode("utf-8")
                body = header_part + fw_bytes + footer_part

                self.root.after(0, lambda: self.ota_prog_var.set(35.0))
                self.root.after(0, lambda: self.ota_status_var.set("Writing firmware to RP2040W flash..."))

                req = urllib.request.Request(
                    WIFI_OTA_URL,
                    data=body,
                    headers={
                        "Content-Type": f"multipart/form-data; boundary={boundary}",
                        "Content-Length": str(len(body))
                    },
                    method="POST"
                )

                with urllib.request.urlopen(req, timeout=25.0) as resp:
                    reply = resp.read().decode("utf-8", errors="ignore").strip()

                def on_done():
                    self._busy = False
                    self.ota_browse_btn.config(state="normal")
                    self.ota_flash_btn.config(state="normal", text="Upload & Flash Firmware")
                    if reply == "OK":
                        self.ota_prog_var.set(100.0)
                        self.ota_status_lbl.config(fg=ACCENT_GRN)
                        self.ota_status_var.set("Flash complete! Pico W is rebooting with the new firmware.")
                        messagebox.showinfo("OTA Complete", "Firmware flashed successfully!\nThe Pico W is rebooting now.")
                    else:
                        self.ota_prog_var.set(0.0)
                        self.ota_status_lbl.config(fg=ACCENT_RED)
                        self.ota_status_var.set(f"OTA Error: {reply}")
                        messagebox.showerror("OTA Failed", f"Pico W returned error: {reply}")

                self.root.after(0, on_done)

            except Exception as e:
                err_msg = str(e)
                def on_err():
                    self._busy = False
                    self.ota_browse_btn.config(state="normal")
                    self.ota_flash_btn.config(state="normal", text="Upload & Flash Firmware")
                    self.ota_prog_var.set(0.0)
                    self.ota_status_lbl.config(fg=ACCENT_RED)
                    self.ota_status_var.set("Connection failed. Verify WiFi AP [K1]: ON and Wi-Fi connection.")
                    messagebox.showerror(
                        "OTA Upload Failed",
                        "Could not upload firmware to 192.168.42.1.\n\n"
                        "1. Set WiFi AP [K1]: ON in SYS INFO on the macropad.\n"
                        "2. Connect your PC to 'PicoW-Macropad-OTA' (pass: 12345678).\n\n"
                        f"Details: {err_msg}"
                    )
                self.root.after(0, on_err)

        threading.Thread(target=worker, daemon=True).start()

    def refresh_ports(self):
        targets = [WIFI_TARGET_LABEL]
        for p in serial.tools.list_ports.comports():
            if "BTHENUM" not in (p.hwid or "").upper():
                targets.append(f"{p.device} (USB)")
        self.port_combo["values"] = targets
        if self.port_var.get() not in targets:
            self.port_var.set(targets[0])

    def add_mode(self):
        new_num = len(self.modes) + 1
        self.modes.append({
            "name": f"MODE{new_num}"[:6],
            "knob": "VOL",
            "labels": [f"K{i+1}" for i in range(10)],
            "actions": ["NONE"] * 10
        })
        self.active_mode_idx = len(self.modes) - 1
        self.refresh_ui()

    def delete_mode(self):
        if len(self.modes) <= 1:
            messagebox.showwarning("Minimum Reached", "At least one user mode must remain.")
            return
        del self.modes[self.active_mode_idx]
        self.active_mode_idx = max(0, self.active_mode_idx - 1)
        self.refresh_ui()

    def switch_mode(self, idx):
        self.active_mode_idx = idx
        self.refresh_ui()

    def select_target(self, kind, index):
        self.selected_target = (kind, index)
        self.refresh_ui()

    def on_mode_name_change(self, event=None):
        mode = self.modes[self.active_mode_idx]
        mode["name"] = (self.mode_name_var.get().strip()[:6] or f"M{self.active_mode_idx}")
        self._render_tabs()
        self._render_oled_and_knob()
        self._update_storage_badge()

    def on_control_change(self, event=None):
        mode = self.modes[self.active_mode_idx]
        kind, idx = self.selected_target
        if kind == "KNOB":
            mode["knob"] = self.action_var.get().strip() or "VOL"
        else:
            mode["labels"][idx] = self.key_label_var.get().strip()[:3] or "--"
            mode["actions"][idx] = self.action_var.get().strip() or "NONE"
        self._render_keys()
        self._render_oled_and_knob()
        self._update_storage_badge()

    def _update_storage_badge(self):
        raw_bytes = len(json.dumps({"modes": self.modes}, separators=(",", ":")).encode("utf-8"))
        self.storage_var.set(f"{len(self.modes)} User Modes + SYS INFO  |  Config Payload: {raw_bytes} B")

    def refresh_ui(self):
        mode = self.modes[self.active_mode_idx]
        self.mode_name_var.set(mode["name"])

        kind, idx = self.selected_target
        if kind == "KNOB":
            self.target_title_var.set("EDITING: ROTARY KNOB")
            self.lbl_caption.grid_remove()
            self.key_label_entry.grid_remove()
            self.action_combo["values"] = KNOB_ACTIONS
            self.action_var.set(mode["knob"])
        else:
            self.target_title_var.set(f"EDITING: KEY K{idx+1}")
            self.lbl_caption.grid()
            self.key_label_entry.grid()
            self.key_label_var.set(mode["labels"][idx])
            self.action_combo["values"] = ACTION_PRESETS
            self.action_var.set(mode["actions"][idx])

        self._render_tabs()
        self._render_keys()
        self._render_oled_and_knob()
        self._update_storage_badge()

    def _render_tabs(self):
        for w in self.tabs_container.winfo_children():
            w.destroy()

        for i, m in enumerate(self.modes):
            is_active = (i == self.active_mode_idx)
            bg = ACCENT_BLUE if is_active else BG_CARD
            fg = TEXT_DARK if is_active else TEXT_PRI
            tk.Button(
                self.tabs_container,
                text=f"  {i}  |  {m['name']}  ",
                bg=bg, fg=fg,
                activebackground=ACCENT_CYAN,
                activeforeground=TEXT_DARK,
                font=("Segoe UI", 9, "bold"),
                relief="flat", bd=0, pady=6, cursor="hand2",
                command=lambda idx=i: self.switch_mode(idx)
            ).pack(side="left", padx=(0, 6), pady=2)

        tk.Label(
            self.tabs_container,
            text=f"  {len(self.modes)}  |  SYS INFO (Built-in)  ",
            bg=BG_PANEL, fg=TEXT_SEC,
            font=("Segoe UI", 9, "italic"), pady=6, padx=6
        ).pack(side="left", padx=(4, 0), pady=2)

    def _render_keys(self):
        mode = self.modes[self.active_mode_idx]
        kind, sel_idx = self.selected_target

        for i, (tile, top_lbl, mid_lbl, bot_lbl) in enumerate(self.key_tiles):
            is_selected = (kind == "KEY" and sel_idx == i)
            lbl = mode["labels"][i]
            act = mode["actions"][i]

            bg = BG_CARD_HOV if is_selected else BG_CARD
            border = ACCENT_BLUE if is_selected else BORDER_SUB

            tile.config(bg=bg, highlightbackground=border)
            top_lbl.config(bg=bg, fg=ACCENT_BLUE if is_selected else TEXT_SEC)
            mid_lbl.config(text=lbl, bg=bg, fg=TEXT_PRI if lbl != "--" else TEXT_SEC)
            bot_lbl.config(text=act, bg=bg, fg=ACCENT_GRN if act != "NONE" else TEXT_SEC)

    def _render_oled_and_knob(self):
        mode = self.modes[self.active_mode_idx]
        kind, _ = self.selected_target

        self.oled_canvas.delete("all")
        self.oled_canvas.create_text(
            10, 15, anchor="w", fill=ACCENT_CYAN, font=("Consolas", 10, "bold"),
            text=f"{self.active_mode_idx}:{mode['name']}  [{mode['knob']}]"
        )
        self.oled_canvas.create_line(8, 28, 184, 28, fill="#2e3440", width=1)
        self.oled_canvas.create_text(
            10, 48, anchor="w", fill=TEXT_PRI, font=("Consolas", 9),
            text="  ".join(f"{x:<3}" for x in mode["labels"][:5])
        )
        self.oled_canvas.create_text(
            10, 72, anchor="w", fill=TEXT_PRI, font=("Consolas", 9),
            text="  ".join(f"{x:<3}" for x in mode["labels"][5:])
        )

        self.knob_canvas.delete("all")
        is_selected = (kind == "KNOB")
        ring_color = ACCENT_BLUE if is_selected else BORDER_SUB
        fill_color = BG_CARD_HOV if is_selected else BG_CARD

        cx, cy, r = 96, 75, 56
        self.knob_canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            fill=fill_color, outline=ring_color, width=3
        )
        self.knob_canvas.create_oval(
            cx - r + 8, cy - r + 8, cx + r - 8, cy + r - 8,
            outline="#3b4261", width=1
        )
        self.knob_canvas.create_line(cx, cy - r + 6, cx, cy - r + 20, fill=ACCENT_YLW, width=3, capstyle="round")
        self.knob_canvas.create_text(cx, cy - 6, text="ENCODER", fill=TEXT_SEC, font=("Segoe UI", 8, "bold"))
        self.knob_canvas.create_text(cx, cy + 14, text=mode["knob"], fill=ACCENT_GRN, font=("Segoe UI", 12, "bold"))

    # --- Local JSON Profile Export & Import ---
    def export_json_file(self):
        path = filedialog.asksaveasfilename(
            title="Save Macropad Configuration",
            defaultextension=".json",
            initialfile="macropad_profile.json",
            filetypes=[("JSON Configuration", "*.json"), ("All Files", "*.*")]
        )
        if not path:
            return
        try:
            payload = {"modes": self.modes}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            messagebox.showinfo("Exported", f"Configuration saved to:\n{path}")
        except Exception as e:
            messagebox.showerror("Export Failed", f"Could not save JSON file:\n{e}")

    def import_json_file(self):
        path = filedialog.askopenfilename(
            title="Load Macropad Configuration",
            filetypes=[("JSON Configuration", "*.json"), ("All Files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if "modes" not in data or not isinstance(data["modes"], list) or len(data["modes"]) == 0:
                raise ValueError("Invalid JSON structure: missing non-empty 'modes' list.")

            validated = []
            for idx, m in enumerate(data["modes"]):
                name = str(m.get("name", f"MODE{idx}"))[:6]
                knob = str(m.get("knob", "VOL"))
                labels = [str(x)[:3] for x in m.get("labels", ["--"] * 10)][:10]
                actions = [str(x) for x in m.get("actions", ["NONE"] * 10)][:10]
                while len(labels) < 10:
                    labels.append("--")
                while len(actions) < 10:
                    actions.append("NONE")
                validated.append({
                    "name": name,
                    "knob": knob,
                    "labels": labels,
                    "actions": actions
                })

            self.modes = validated
            self.active_mode_idx = 0
            self.selected_target = ("KEY", 0)
            self.refresh_ui()
            messagebox.showinfo("Imported", f"Loaded {len(self.modes)} modes from file.\nClick 'Flash to Pico' to apply to hardware.")
        except Exception as e:
            messagebox.showerror("Import Failed", f"Could not load JSON file:\n{e}")

    # --- Sync with Pico W (Wi-Fi AP 192.168.42.1 or USB Serial) ---
    def _set_busy(self, busy):
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.read_btn.config(state=state, text="Syncing..." if busy else "Read Pico")
        self.flash_btn.config(state=state)

    def load_from_device(self):
        if self._busy:
            return
        target = self.port_var.get()
        if not target:
            messagebox.showwarning("No Target Selected", "Select WiFi or a USB COM port first.")
            return

        self._set_busy(True)

        def worker():
            try:
                if target == WIFI_TARGET_LABEL:
                    req = urllib.request.Request(WIFI_CFG_URL, method="GET")
                    try:
                        with urllib.request.urlopen(req, timeout=4.0) as resp:
                            line = resp.read().decode("utf-8", errors="ignore").strip()
                    except (urllib.error.URLError, TimeoutError) as net_err:
                        raise ConnectionError(
                            "Impossibile raggiungere 192.168.42.1.\n\n"
                            "1. Sul macropad vai su SYS INFO e premi K1 (WiFi AP [K1]: ON).\n"
                            "2. Collega il PC alla rete Wi-Fi 'PicoW-Macropad-OTA' (pass: 12345678).\n"
                            f"Dettagli: {net_err}"
                        )
                else:
                    com_port = target.split(" ")[0]
                    with serial.Serial(com_port, 115200, timeout=2.5, write_timeout=2.5) as ser:
                        time.sleep(0.3)
                        ser.reset_input_buffer()
                        ser.write(b"GET_CFG\n")
                        ser.flush()
                        line = ser.readline().decode("utf-8", errors="ignore").strip()

                if not line:
                    raise TimeoutError("Empty response from Pico W.")
                data = json.loads(line)
                if "modes" not in data or len(data["modes"]) == 0:
                    raise ValueError("Invalid configuration payload received.")

                def on_ok():
                    self.modes = data["modes"]
                    self.active_mode_idx = 0
                    self.selected_target = ("KEY", 0)
                    self.refresh_ui()
                    self._set_busy(False)
                    messagebox.showinfo("Read Complete", f"Loaded {len(self.modes)} modes from Pico!")

                self.root.after(0, on_ok)
            except Exception as e:
                err_msg = str(e)
                def on_err():
                    self._set_busy(False)
                    messagebox.showerror("Read Failed", f"Could not read from Pico:\n{err_msg}")
                self.root.after(0, on_err)

        threading.Thread(target=worker, daemon=True).start()

    def save_to_device(self):
        if self._busy:
            return
        target = self.port_var.get()
        if not target:
            messagebox.showwarning("No Target Selected", "Select WiFi or a USB COM port first.")
            return

        payload_str = json.dumps({"modes": self.modes}, separators=(",", ":"))
        self._set_busy(True)

        def worker():
            try:
                if target == WIFI_TARGET_LABEL:
                    req = urllib.request.Request(
                        WIFI_CFG_URL,
                        data=payload_str.encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST"
                    )
                    try:
                        with urllib.request.urlopen(req, timeout=4.0) as resp:
                            reply = resp.read().decode("utf-8", errors="ignore").strip()
                    except (urllib.error.URLError, TimeoutError) as net_err:
                        raise ConnectionError(
                            "Impossibile raggiungere 192.168.42.1.\n\n"
                            "1. Sul macropad vai su SYS INFO e premi K1 (WiFi AP [K1]: ON).\n"
                            "2. Collega il PC alla rete Wi-Fi 'PicoW-Macropad-OTA' (pass: 12345678).\n"
                            f"Dettagli: {net_err}"
                        )
                else:
                    com_port = target.split(" ")[0]
                    with serial.Serial(com_port, 115200, timeout=2.5, write_timeout=2.5) as ser:
                        time.sleep(0.3)
                        ser.reset_input_buffer()
                        ser.write(("SET_CFG:" + payload_str + "\n").encode("utf-8"))
                        ser.flush()
                        reply = ser.readline().decode("utf-8", errors="ignore").strip()

                def on_done():
                    self._set_busy(False)
                    if reply == "OK":
                        messagebox.showinfo("Flashed", f"Saved {len(self.modes)} modes to Pico flash memory!")
                    else:
                        messagebox.showerror("Save Error", f"Pico responded: {reply or 'No response'}")

                self.root.after(0, on_done)
            except Exception as e:
                err_msg = str(e)
                def on_err():
                    self._set_busy(False)
                    messagebox.showerror("Write Failed", f"Could not write to Pico:\n{err_msg}")
                self.root.after(0, on_err)

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    MacropadStudioApp(root)
    root.mainloop()