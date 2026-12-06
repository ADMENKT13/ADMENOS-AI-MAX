import json
import os
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
import webbrowser
from urllib.parse import quote_plus

PS_SCAN = r"""
$ErrorActionPreference = 'SilentlyContinue'
$all = Get-CimInstance Win32_PnPEntity
$signed = Get-CimInstance Win32_PnPSignedDriver
$result = foreach ($d in $all) {
  $drv = $signed | Where-Object { $_.DeviceID -eq $d.PNPDeviceID } | Select-Object -First 1
  $ids = (Get-PnpDeviceProperty -InstanceId $d.PNPDeviceID -KeyName 'DEVPKEY_Device_HardwareIds' -ErrorAction SilentlyContinue).Data
  [pscustomobject]@{
    Name = [string]$d.Name
    DeviceID = [string]$d.PNPDeviceID
    Status = [string]$d.Status
    ErrorCode = [int]$d.ConfigManagerErrorCode
    Manufacturer = [string]$d.Manufacturer
    DriverProvider = [string]$drv.DriverProviderName
    DriverVersion = [string]$drv.DriverVersion
    HardwareId = [string](($ids | Select-Object -First 1))
  }
}
ConvertTo-Json -InputObject @($result) -Depth 4 -Compress
"""

class DriverManager:
    """Safe Windows driver overview, Windows Update hand-off and driver backup."""
    def __init__(self, parent):
        self.parent = parent
        self.win = tk.Toplevel(parent)
        self.win.title("ADMENOS AI MAX — Менеджер драйверов")
        self.win.geometry("1060x680")
        self.win.minsize(820, 520)
        self.win.configure(bg="#080d1c")
        self.devices = []
        self.build()

    def build(self):
        header = tk.Frame(self.win, bg="#0c1530")
        header.pack(fill="x")
        tk.Label(header, text="МЕНЕДЖЕР ДРАЙВЕРОВ", bg="#0c1530", fg="#f4f7ff",
                 font=("Segoe UI", 17, "bold")).pack(side="left", padx=20, pady=17)
        tk.Label(header, text="Сканирование • Hardware ID • Резервная копия",
                 bg="#0c1530", fg="#9aaad4", font=("Segoe UI", 9)).pack(side="left", padx=10)

        bar = tk.Frame(self.win, bg="#080d1c")
        bar.pack(fill="x", padx=16, pady=12)
        self.scan_btn = tk.Button(bar, text="🔎  Проверить устройства", command=self.scan,
                                  bg="#5b4bdb", fg="white", relief="flat",
                                  font=("Segoe UI", 10, "bold"), padx=14, pady=9)
        self.scan_btn.pack(side="left", padx=(0, 8))
        tk.Button(bar, text="Открыть Центр обновления Windows", command=self.open_update,
                  bg="#1b2a4d", fg="#eaf0ff", relief="flat", padx=12, pady=9).pack(side="left", padx=4)
        tk.Button(bar, text="Диспетчер устройств", command=self.open_device_manager,
                  bg="#1b2a4d", fg="#eaf0ff", relief="flat", padx=12, pady=9).pack(side="left", padx=4)
        tk.Button(bar, text="Резервная копия драйверов", command=self.backup,
                  bg="#1b2a4d", fg="#eaf0ff", relief="flat", padx=12, pady=9).pack(side="right")

        self.summary = tk.Label(self.win, text="Нажми «Проверить устройства», чтобы получить список оборудования.",
                                bg="#080d1c", fg="#b9c7eb", anchor="w",
                                font=("Segoe UI", 10))
        self.summary.pack(fill="x", padx=18, pady=(0, 8))

        frame = tk.Frame(self.win, bg="#0e172d", highlightbackground="#26365f", highlightthickness=1)
        frame.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        cols = ("name", "status", "provider", "version", "hardware")
        self.table = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        headings = {"name":"Устройство", "status":"Состояние", "provider":"Поставщик",
                    "version":"Версия драйвера", "hardware":"Hardware ID"}
        widths = {"name":260, "status":110, "provider":140, "version":120, "hardware":300}
        for col in cols:
            self.table.heading(col, text=headings[col])
            self.table.column(col, width=widths[col], minwidth=80, stretch=(col in ("name","hardware")))
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=self.table.yview)
        xscroll = ttk.Scrollbar(frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        bottom = tk.Frame(self.win, bg="#080d1c")
        bottom.pack(fill="x", padx=16, pady=(0, 14))
        tk.Button(bottom, text="Найти официальный драйвер для выбранного устройства",
                  command=self.search_vendor, bg="#273b68", fg="white", relief="flat",
                  padx=12, pady=9).pack(side="left")
        tk.Label(bottom,
                 text="Установка выполняется через Windows Update или официальный сайт производителя.",
                 bg="#080d1c", fg="#8797bd", font=("Segoe UI", 8)).pack(side="right")

    def scan(self):
        if os.name != "nt":
            messagebox.showerror("Недоступно", "Менеджер драйверов работает только в Windows 10/11.", parent=self.win)
            return
        self.scan_btn.configure(state="disabled", text="Сканирование…")
        self.summary.configure(text="Получаю список Plug and Play устройств…")
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self):
        try:
            completed = subprocess.run(
                ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "RemoteSigned", "-Command", PS_SCAN],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            if completed.returncode != 0:
                raise RuntimeError((completed.stderr or completed.stdout or "PowerShell завершился с ошибкой")[:1200])
            data = json.loads(completed.stdout.strip() or "[]")
            self.win.after(0, lambda: self._show_devices(data))
        except Exception as exc:
            self.win.after(0, lambda e=str(exc): self._scan_error(e))

    def _scan_error(self, error):
        self.scan_btn.configure(state="normal", text="🔎  Проверить устройства")
        self.summary.configure(text="Сканирование не удалось.")
        messagebox.showerror("Ошибка сканирования", error, parent=self.win)

    def _show_devices(self, data):
        self.devices = data if isinstance(data, list) else [data]
        for item in self.table.get_children():
            self.table.delete(item)
        problem_count = 0
        for index, d in enumerate(self.devices):
            code = int(d.get("ErrorCode") or 0)
            if code == 0 and (d.get("Status") or "").lower() == "ok":
                state = "Работает"
            elif code == 28:
                state = "Нет драйвера"
                problem_count += 1
            elif code:
                state = f"Ошибка {code}"
                problem_count += 1
            else:
                state = d.get("Status") or "Неизвестно"
                if state.lower() != "ok":
                    problem_count += 1
            self.table.insert("", "end", iid=str(index), values=(
                d.get("Name") or "Неизвестное устройство", state,
                d.get("DriverProvider") or d.get("Manufacturer") or "—",
                d.get("DriverVersion") or "—",
                d.get("HardwareId") or d.get("DeviceID") or "—"
            ))
        self.scan_btn.configure(state="normal", text="🔎  Проверить устройства")
        self.summary.configure(text=f"Найдено устройств: {len(self.devices)}   •   Требуют внимания: {problem_count}")

    def open_update(self):
        try:
            os.startfile("ms-settings:windowsupdate")
        except Exception:
            webbrowser.open("ms-settings:windowsupdate")

    def open_device_manager(self):
        try:
            subprocess.Popen(["devmgmt.msc"], shell=True)
        except Exception as exc:
            messagebox.showerror("Ошибка", str(exc), parent=self.win)

    def backup(self):
        if os.name != "nt":
            return
        target = filedialog.askdirectory(title="Выбери папку для резервной копии драйверов", parent=self.win)
        if not target:
            return
        dest = Path(target) / "ADMENOS-Driver-Backup"
        dest.mkdir(parents=True, exist_ok=True)
        try:
            result = subprocess.run(["pnputil.exe", "/export-driver", "*", str(dest)],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=300)
            if result.returncode == 0:
                messagebox.showinfo("Резервная копия", f"Экспорт завершён.\nПапка:\n{dest}", parent=self.win)
            else:
                messagebox.showerror("Не удалось создать копию",
                    (result.stdout + "\n" + result.stderr)[-1800:] +
                    "\n\nПопробуй запустить ADMENOS AI MAX от имени администратора.",
                    parent=self.win)
        except Exception as exc:
            messagebox.showerror("Ошибка резервного копирования", str(exc), parent=self.win)

    def search_vendor(self):
        selected = self.table.selection()
        if not selected:
            messagebox.showinfo("Выбор устройства", "Сначала выбери устройство в списке.", parent=self.win)
            return
        d = self.devices[int(selected[0])]
        term = d.get("HardwareId") or d.get("Name") or ""
        if not term:
            messagebox.showwarning("Нет данных", "Для этого устройства не удалось получить Hardware ID.", parent=self.win)
            return
        webbrowser.open("https://www.google.com/search?q=" + quote_plus(term + " official driver"))
