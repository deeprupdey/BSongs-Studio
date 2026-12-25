from datetime import datetime
from pathlib import Path
import queue
import re
import subprocess
import threading
import customtkinter as ctk
from tkinter import filedialog
from PIL import Image

PROGRESS_RE = re.compile(
    r"\[download\]\s+(?P<pct>\d+(?:\.\d+)?)%\s+of\s+~?\s*(?P<total>[0-9.]+\s*[KMGTP]?i?B)"
)

def safe_stem(title: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", title).strip()
    return cleaned or "track"

def fmt_size(num_bytes: float) -> str:
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.2f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"

def parse_size_to_bytes(text: str) -> float | None:
    m = re.match(r"^\s*([0-9.]+)\s*([KMGTP]?i?B)\s*$", text, re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).upper()
    factors = {
        "B": 1,
        "KB": 1024, "KIB": 1024,
        "MB": 1024**2, "MIB": 1024**2,
        "GB": 1024**3, "GIB": 1024**3,
    }
    return val * factors.get(unit, 1)


def _apply_windows_app_icon(window, ico_path: Path) -> None:
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('BSongs.Studio.App')
        if not ico_path.is_file(): return
        window.update_idletasks()
        raw=window.winfo_id()
        hwnd=ctypes.windll.user32.GetAncestor(raw,2) or ctypes.windll.user32.GetParent(raw) or raw
        sh=(ctypes.c_void_p*1)(); lh=(ctypes.c_void_p*1)()
        if ctypes.windll.shell32.ExtractIconExW(str(ico_path),0,lh,sh,1)>0:
            if sh[0]: ctypes.windll.user32.SendMessageW(hwnd,0x0080,0,sh[0])
            if lh[0]: ctypes.windll.user32.SendMessageW(hwnd,0x0080,1,lh[0])
    except Exception: pass
class DownloaderApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")

        self.title("Bsongs Studio ")
        self.geometry("820x620")
        icon_path = Path(__file__).resolve().parent / "BSongs.ico"
        if icon_path.is_file():
            def _apply_icon():
                try:
                    self.iconbitmap(str(icon_path))
                    self.wm_iconbitmap(str(icon_path))
                except Exception:
                    pass
            self.after(150, _apply_icon)
            self.after(600, _apply_icon)
        self.minsize(720, 540)

        self.ui_queue: queue.Queue[tuple] = queue.Queue()
        self.stop_event = threading.Event()
        self.current_proc: subprocess.Popen | None = None
        self.worker_thread: threading.Thread | None = None

        base = Path.cwd()
        self.songs_var = ctk.StringVar(value=str(base / "songs.txt"))
        self.out_var = ctk.StringVar(value=str(base / "output_songs"))
        self.failed_var = ctk.StringVar(value=str(base / "failed.txt"))
        self.quality_var = ctk.StringVar(value="2 (VBR ~190k)")
        self.skip_var = ctk.BooleanVar(value=True)

        self._build_ui()
        _ico = Path(__file__).resolve().parent / 'BSongs.ico'
        self.after(150, lambda: _apply_windows_app_icon(self, _ico))
        self.after(700, lambda: _apply_windows_app_icon(self, _ico))
        self.after(80, self._drain_queue)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)
        app_dir = Path(__file__).resolve().parent
        # Header
        header = ctk.CTkFrame(self, corner_radius=10)
        header.grid(row=0, column=0, padx=14, pady=(14, 8), sticky="ew")
        app_dir = Path(__file__).resolve().parent
        logo_file = next(
            (p for ext in (".png", ".jpg", ".jpeg", ".webp") for p in (app_dir / f"logo{ext}",) if p.is_file()),
            None,
        )
        if logo_file is not None:
            try:
                img = Image.open(logo_file)
                logo_img = ctk.CTkImage(light_image=img, dark_image=img, size=(28, 28))
                ctk.CTkLabel(header, image=logo_img, text="").pack(side="left", padx=(14, 0), pady=10)
            except Exception:
                pass
        ctk.CTkLabel(header, text="BSongs Studio", font=ctk.CTkFont(size=18, weight="bold")).pack(side="left", padx=14, pady=10)
        ctk.CTkLabel(header, text="yt-dlp + ffmpeg", text_color="#94A3B8").pack(side="right", padx=14)
        # Paths card
        paths = ctk.CTkFrame(self, corner_radius=10)
        paths.grid(row=1, column=0, padx=14, pady=6, sticky="ew")
        paths.grid_columnconfigure(1, weight=1)

        self._path_row(paths, 0, "Songs List (.txt)", self.songs_var, self._pick_songs)
        self._path_row(paths, 1, "Output Folder", self.out_var, self._pick_out)
        self._path_row(paths, 2, "Failed Log (.txt)", self.failed_var, self._pick_failed)

        # Options card
        opts = ctk.CTkFrame(self, corner_radius=10)
        opts.grid(row=2, column=0, padx=14, pady=6, sticky="ew")

        ctk.CTkLabel(opts, text="MP3 Quality:").pack(side="left", padx=(14, 6), pady=10)
        ctk.CTkOptionMenu(
            opts,
            variable=self.quality_var,
            values=["0 (Best VBR)", "2 (VBR ~190k)", "5 (Fast ~130k)"],
            width=160,
        ).pack(side="left", padx=6, pady=10)

        ctk.CTkCheckBox(opts, text="Skip existing MP3s", variable=self.skip_var).pack(side="left", padx=18, pady=10)

        # Controls
        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.grid(row=3, column=0, padx=14, pady=8, sticky="ew")
        controls.grid_columnconfigure((0, 1, 2), weight=1)

        self.start_btn = ctk.CTkButton(controls, text="Start Processing", height=40, font=ctk.CTkFont(weight="bold"), command=self.start_batch)
        self.start_btn.grid(row=0, column=0, padx=(0, 6), sticky="ew")

        self.stop_btn = ctk.CTkButton(controls, text="Stop", height=40, fg_color="#991B1B", hover_color="#7F1D1D", state="disabled", command=self.stop_batch)
        self.stop_btn.grid(row=0, column=1, padx=6, sticky="ew")

        self.retry_btn = ctk.CTkButton(controls, text="Retry failed.txt", height=40, fg_color="#334155", hover_color="#475569", command=self.retry_failed)
        self.retry_btn.grid(row=0, column=2, padx=(6, 0), sticky="ew")

        # Progress + Console card
        work = ctk.CTkFrame(self, corner_radius=10)
        work.grid(row=4, column=0, padx=14, pady=(4, 14), sticky="nsew")
        work.grid_columnconfigure(0, weight=1)
        work.grid_rowconfigure(4, weight=1)

        self.overall_label = ctk.CTkLabel(work, text="Overall: [0/0] Idle", anchor="w", font=ctk.CTkFont(weight="bold"))
        self.overall_label.grid(row=0, column=0, padx=14, pady=(12, 4), sticky="ew")

        self.overall_bar = ctk.CTkProgressBar(work)
        self.overall_bar.set(0)
        self.overall_bar.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="ew")

        self.track_label = ctk.CTkLabel(work, text="Ready.", anchor="w", text_color="#E2E8F0")
        self.track_label.grid(row=2, column=0, padx=14, pady=(2, 2), sticky="ew")

        self.track_bar = ctk.CTkProgressBar(work)
        self.track_bar.set(0)
        self.track_bar.grid(row=3, column=0, padx=14, pady=(0, 10), sticky="ew")

        self.log_box = ctk.CTkTextbox(work, font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.grid(row=4, column=0, padx=14, pady=(0, 14), sticky="nsew")

    def _path_row(self, parent, row: int, label: str, var: ctk.StringVar, cmd) -> None:
        ctk.CTkLabel(parent, text=label, width=130, anchor="w").grid(row=row, column=0, padx=(12, 6), pady=6)
        ctk.CTkEntry(parent, textvariable=var).grid(row=row, column=1, padx=6, pady=6, sticky="ew")
        ctk.CTkButton(parent, text="Browse", width=80, command=cmd).grid(row=row, column=2, padx=(6, 12), pady=6)

    def _pick_songs(self) -> None:
        p = filedialog.askopenfilename(filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if p:
            self.songs_var.set(p)

    def _pick_out(self) -> None:
        p = filedialog.askdirectory()
        if p:
            self.out_var.set(p)

    def _pick_failed(self) -> None:
        p = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text files", "*.txt")])
        if p:
            self.failed_var.set(p)

    def _log(self, msg: str) -> None:
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    def retry_failed(self) -> None:
        failed_path = Path(self.failed_var.get())
        songs_path = Path(self.songs_var.get())
        if not failed_path.exists():
            self._log("No failed.txt found to retry.")
            return
        titles = []
        for line in failed_path.read_text(encoding="utf-8").splitlines():
            title = line.split("|", 1)[0].strip()
            if title:
                titles.append(title)
        if not titles:
            self._log("failed.txt is empty.")
            return
        songs_path.write_text("\n".join(dict.fromkeys(titles)) + "\n", encoding="utf-8")
        self._log(f"Loaded {len(titles)} failed songs into {songs_path.name} and starting...")
        self.start_batch()

    def start_batch(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return
        self.stop_event.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.log_box.delete("1.0", "end")

        songs_path = Path(self.songs_var.get())
        out_dir = Path(self.out_var.get())
        failed_path = Path(self.failed_var.get())
        quality = self.quality_var.get().split(" ", 1)[0]
        skip_existing = self.skip_var.get()

        self.worker_thread = threading.Thread(
            target=self._run_worker,
            args=(songs_path, out_dir, failed_path, quality, skip_existing),
            daemon=True,
        )
        self.worker_thread.start()

    def stop_batch(self) -> None:
        self.stop_event.set()
        if self.current_proc and self.current_proc.poll() is None:
            self.current_proc.terminate()
        self.ui_queue.put(("log", "Stopping after current track..."))

    def _run_worker(self, songs_path: Path, out_dir: Path, failed_path: Path, quality: str, skip_existing: bool) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        failed_path.parent.mkdir(parents=True, exist_ok=True)

        if not songs_path.exists():
            self.ui_queue.put(("log", f"Missing songs file: {songs_path}"))
            self.ui_queue.put(("done", 0, 0, 0))
            return

        raw = [
            ln.strip() for ln in songs_path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        songs = list(dict.fromkeys(raw))
        total = len(songs)
        failures: list[str] = []
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        for idx, title in enumerate(songs, start=1):
            if self.stop_event.is_set():
                break

            self.ui_queue.put(("overall", idx - 1, total, title))
            self.ui_queue.put(("track_bar", 0.0, f"[{idx}/{total}] {title}\n[0.00 KB / 0.00 KB] 0.0%"))
            self.ui_queue.put(("log", f"[{idx}/{total}] {title}"))

            stem = safe_stem(title)
            expected_mp3 = out_dir / f"{stem}.mp3"

            if skip_existing and expected_mp3.exists() and expected_mp3.stat().st_size > 0:
                sz = fmt_size(expected_mp3.stat().st_size)
                self.ui_queue.put(("track_bar", 1.0, f"[{idx}/{total}] {title}\n[{sz} / {sz}] SKIPPED"))
                self.ui_queue.put(("log", f"  -> Skipped ({sz})"))
                continue

            out_template = str(out_dir / f"{stem}.%(ext)s")
            cmd = [
                "yt-dlp", "--no-playlist", "--no-warnings", "--newline",
                "--extract-audio", "--audio-format", "mp3", "--audio-quality", quality,
                "--output", out_template, f"ytsearch1:{title}",
            ]

            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            self.current_proc = proc
            last_err = ""

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if self.stop_event.is_set():
                    break
                line = raw_line.strip()
                m = PROGRESS_RE.search(line)
                if m:
                    pct = float(m.group("pct"))
                    total_b = parse_size_to_bytes(m.group("total"))
                    if total_b is not None:
                        dl_str = fmt_size(total_b * (pct / 100.0))
                        tot_str = fmt_size(total_b)
                    else:
                        dl_str, tot_str = "0.00 KB", m.group("total")
                    self.ui_queue.put(("track_bar", pct / 100.0, f"[{idx}/{total}] {title}\n[{dl_str} / {tot_str}] {pct:5.1f}%"))
                elif "ERROR:" in line:
                    last_err = line

            rc = proc.wait()
            self.current_proc = None

            if not self.stop_event.is_set() and rc == 0 and expected_mp3.exists() and expected_mp3.stat().st_size > 0:
                sz = fmt_size(expected_mp3.stat().st_size)
                self.ui_queue.put(("track_bar", 1.0, f"[{idx}/{total}] {title}\n[{sz} / {sz}] DONE"))
                self.ui_queue.put(("log", f"  -> Saved: {expected_mp3.name} ({sz})"))
            else:
                reason = "Stopped by user" if self.stop_event.is_set() else (last_err or f"yt-dlp exit {rc}")
                self.ui_queue.put(("log", f"  -> Failed: {reason}"))
                failures.append(f"{title} | {reason} | {stamp}")

        failed_path.write_text("\n".join(failures) + ("\n" if failures else ""), encoding="utf-8")
        self.ui_queue.put(("overall", total if not self.stop_event.is_set() else 0, total, "Finished"))
        self.ui_queue.put(("done", total, len(failures), str(failed_path)))

    def _drain_queue(self) -> None:
        while not self.ui_queue.empty():
            item = self.ui_queue.get_nowait()
            kind = item[0]
            if kind == "log":
                self._log(item[1])
            elif kind == "overall":
                _, done, total, current = item
                self.overall_bar.set(done / total if total else 0)
                self.overall_label.configure(text=f"Overall: [{done}/{total}] {current}")
            elif kind == "track_bar":
                _, ratio, text = item
                self.track_bar.set(ratio)
                self.track_label.configure(text=text)
            elif kind == "done":
                _, total, fail_cnt, fail_file = item
                self.start_btn.configure(state="normal")
                self.stop_btn.configure(state="disabled")
                if total:
                    self._log(f"Finished. Failures ({fail_cnt}) -> {fail_file}")

        self.after(80, self._drain_queue)

if __name__ == "__main__":
    DownloaderApp().mainloop()
