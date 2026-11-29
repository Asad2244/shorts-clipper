"""Shorts Clipper - simple window around clipper.py"""
import os, sys, queue, threading, traceback, subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from urllib.parse import urlparse, parse_qs, unquote

q = queue.Queue()


class Pipe:
    """Send print()/stderr text to the log box."""
    def write(self, s):
        if s: q.put(s)
        return len(s or "")
    def flush(self): pass
    def isatty(self): return False


sys.stdout = Pipe(); sys.stderr = Pipe()
import clipper  # noqa: E402  (after stdout redirect so nothing is lost)

MODELS = {"Fast captions (recommended)": "small", "Accurate captions (slow, best for Urdu/Hindi)": "large-v3-turbo"}
LANGS = {"Auto detect": "auto", "Urdu": "ur", "Hindi": "hi", "English": "en"}


KEYFILE = os.path.join(os.path.expanduser("~"), ".shorts_clipper_key")


def load_key():
    try: return open(KEYFILE, encoding="utf-8").read().strip()
    except OSError: return ""


def save_key(k):
    try: open(KEYFILE, "w", encoding="utf-8").write(k)
    except OSError: pass


class App(tk.Tk):
    def __init__(self, preset=""):
        super().__init__()
        self.title("Shorts Clipper")
        self.geometry("760x600")
        self.minsize(680, 520)
        pad = {"padx": 10, "pady": 5}
        f = ttk.Frame(self); f.pack(fill="x", **pad)
        ttk.Label(f, text="YouTube/Twitch link or video file:").grid(row=0, column=0, sticky="w", columnspan=3)
        self.src = tk.StringVar(value=preset)
        ttk.Entry(f, textvariable=self.src).grid(row=1, column=0, columnspan=2, sticky="ew", padx=(0, 6))
        ttk.Button(f, text="Browse…", command=self.pick_file).grid(row=1, column=2)
        ttk.Label(f, text="Save clips to:").grid(row=2, column=0, sticky="w", pady=(8, 0), columnspan=3)
        self.out = tk.StringVar(value=os.path.join(os.path.expanduser("~"), "Videos", "ShortsClipper"))
        ttk.Entry(f, textvariable=self.out).grid(row=3, column=0, columnspan=2, sticky="ew", padx=(0, 6))
        ttk.Button(f, text="Change…", command=self.pick_out).grid(row=3, column=2)
        f.columnconfigure(0, weight=1)

        o = ttk.LabelFrame(self, text="Options"); o.pack(fill="x", **pad)
        self.cap = tk.StringVar(value=list(MODELS)[0]); self.lang = tk.StringVar(value="Auto detect")
        self.len = tk.StringVar(value="30"); self.max = tk.StringVar(value="5")
        self.mode = tk.StringVar(value="Full frame + blur")
        def row(r, c, label, var, vals, w=26):
            ttk.Label(o, text=label).grid(row=r, column=c * 2, sticky="w", padx=8, pady=4)
            ttk.Combobox(o, textvariable=var, values=vals, state="readonly", width=w).grid(row=r, column=c * 2 + 1, padx=4)
        row(0, 0, "Captions", self.cap, list(MODELS), 30)
        row(0, 1, "Language", self.lang, list(LANGS), 14)
        row(1, 0, "Clip length (sec)", self.len, ["15", "20", "30", "45", "60"], 8)
        row(1, 1, "Max clips", self.max, ["3", "4", "5"], 8)
        row(2, 0, "Vertical style", self.mode, ["Full frame + blur", "Center crop"], 18)
        self.q = tk.StringVar(value="Fast 720p")
        ttk.Label(o, text="Quality").grid(row=4, column=2, sticky="w", padx=8)
        ttk.Combobox(o, textvariable=self.q, values=["Fast 720p", "HD 1080p (slower)"], state="readonly", width=16).grid(row=4, column=3, padx=4)
        self.enh = tk.BooleanVar(value=True)
        ttk.Checkbutton(o, text="Enhance video (sharper, richer colour, even volume)", variable=self.enh).grid(row=2, column=2, columnspan=2, sticky="w", padx=8)
        self.rank = tk.BooleanVar(value=False)
        ttk.Checkbutton(o, text="Smarter moment picking (slower)", variable=self.rank).grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=2)
        ttk.Label(o, text="Gemini key (optional)").grid(row=3, column=0, sticky="w", padx=8, pady=4)
        self.key = tk.StringVar(value=load_key())
        ttk.Entry(o, textvariable=self.key, show="•", width=34).grid(row=3, column=1, padx=4, sticky="w")
        ttk.Label(o, text="free key from aistudio.google.com: smarter moment picking", foreground="#777").grid(row=3, column=2, columnspan=2, sticky="w", padx=8)

        b = ttk.Frame(self); b.pack(fill="x", **pad)
        self.go = ttk.Button(b, text="Start", command=self.start); self.go.pack(side="left")
        self.open_btn = ttk.Button(b, text="Open clips folder", command=self.open_out); self.open_btn.pack(side="left", padx=8)
        self.bar = ttk.Progressbar(b, mode="indeterminate", length=180); self.bar.pack(side="right")

        self.log = tk.Text(self, height=14, bg="#111418", fg="#d8dde6", insertbackground="#fff", wrap="word")
        self.log.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log.insert("end", "Paste a link (or pick a file) and press Start.\n"
                               "The app finds the best moments, makes HD 9:16 clips and adds captions.\n"
                               "First run with accurate captions downloads a ~1.6 GB speech model once.\n"
                               "Long videos take a while: accurate captions are slow on older PCs (pick 'Fast' to speed up).\n"
                               "Only use videos you own or have permission to clip.\n")
        self.after(150, self.pump)

    def pick_file(self):
        p = filedialog.askopenfilename(filetypes=[("Video", "*.mp4 *.mov *.mkv *.webm *.avi"), ("All", "*.*")])
        if p: self.src.set(p)

    def pick_out(self):
        p = filedialog.askdirectory()
        if p: self.out.set(p)

    def open_out(self):
        os.makedirs(self.out.get(), exist_ok=True)
        os.startfile(self.out.get())

    def pump(self):
        try:
            while True:
                s = q.get_nowait()
                if "\r" in s and "\n" not in s:  # progress line: replace last line
                    self.log.delete("end-1c linestart", "end-1c")
                    s = s.split("\r")[-1]
                self.log.insert("end", s.replace("\r", "")); self.log.see("end")
        except queue.Empty:
            pass
        self.after(150, self.pump)

    def start(self):
        src = self.src.get().strip().strip('"')
        if not src:
            messagebox.showinfo("Shorts Clipper", "Paste a link or choose a video file first."); return
        model = MODELS[self.cap.get()]
        args = [src, "--out", self.out.get(), "--len", self.len.get(), "--max", self.max.get(),
                "--lang", LANGS[self.lang.get()], "--mode", "crop" if self.mode.get() == "Center crop" else "blur"]
        if model: args += ["--model", model]
        else: args += ["--no-captions"]
        if not self.enh.get(): args += ["--no-enhance"]
        if self.rank.get(): args += ["--rank"]
        if self.q.get().startswith("HD"): args += ["--hd"]
        k = self.key.get().strip()
        if k: args += ["--gemini-key", k]; save_key(k)
        self.go.config(state="disabled"); self.bar.start(12)
        self.log.insert("end", "\n--- Starting ---\n")
        threading.Thread(target=self.work, args=(args,), daemon=True).start()

    def work(self, args):
        try:
            clipper.main(args)
            print("\nFinished. Press 'Open clips folder'.")
        except Exception as e:
            traceback.print_exc()
            print(f"\nStopped: {e}")
        finally:
            self.after(0, lambda: (self.go.config(state="normal"), self.bar.stop()))


def preset_from_argv():
    if len(sys.argv) > 1:
        a = sys.argv[1]
        if a.lower().startswith("clipper://"):
            qs = parse_qs(urlparse(a).query)
            return unquote(qs.get("url", [""])[0])
        return a
    return ""


if __name__ == "__main__":
    import multiprocessing; multiprocessing.freeze_support()
    if len(sys.argv) > 2 and sys.argv[1] == "--cli":   # headless mode (also used for self-tests)
        _log = open(os.path.join(os.path.expanduser("~"), "ShortsClipper-cli.log"), "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = _log
        clipper.main(sys.argv[2:]); sys.exit(0)
    App(preset_from_argv()).mainloop()
