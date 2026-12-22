"""Optional graphical LiveTTS recorder. No game state, stored API key or default network request."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from collections.abc import Callable
from functools import partial
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from speech_service import LIVE_VOICES, SAMPLE, build_request, cache_id, download, export_pack

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
LINES: dict[str, str] = json.loads((ROOT / "frontend/src/phrases.json").read_text("utf-8"))
PRICING = "https://aistudio.yandex.ru/ru/docs/speechkit/pricing"
HELP = "https://aistudio.yandex.ru/ru/docs/speechkit/quickstart/tts-quickstart-v3"
ROLES = {"casual": "разговорный", "support": "поддержка", "narrator": "рассказчик"}
PAPER = "#f4eadb"
GOLD = "#f0bc88"
MUTED = "#bfb3aa"
DARK = "#121114"
PANEL = "#1d1b20"
COST = 25  # kopecks per utterance at the documented rate. Verify before use.


def base_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
    directory = (
        Path(base)
        if base
        else Path.home() / ("Library/Caches" if sys.platform == "darwin" else ".cache")
    )
    return directory / "AstraVoice"


def asset(voice: str, key: str) -> Path:
    return base_path() / voice / (cache_id(LINES[key], voice) + ".mp3")


def missing(voice: str, keys: tuple[str, ...]) -> list[str]:
    return [
        k for k in keys if not asset(voice, k).is_file() or asset(voice, k).stat().st_size < 2048
    ]


def estimate(steps: int) -> str:
    return f"{steps * COST / 100:.2f}".replace(".", ",") + " ₽"


def clip(voice: str, key: str, secret: str) -> None:
    req = build_request("livetts", voice, LINES[key], secret)
    data = download("livetts", req)
    path = asset(voice, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".partial")
    temp.write_bytes(data)
    temp.replace(path)


def preview(voice: str) -> Path:
    path = base_path() / voice / "preview.mp3"
    path.write_bytes(b"".join(asset(voice, k).read_bytes() for k in SAMPLE))
    return path


def save(voice: str, dest: Path) -> None:
    export_pack(
        dest, LIVE_VOICES[voice][0], LINES, {k: asset(voice, k).read_bytes() for k in LINES}
    )


def play(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class Window:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.secret = tk.StringVar()
        self.pending: queue.Queue[tuple[str, str]] = queue.Queue()
        self.busy = False
        self.cancel = threading.Event()
        self.status = tk.StringVar()
        self.price = tk.StringVar()
        root.title("Astra | Студия голоса")
        root.configure(bg=DARK)
        root.resizable(False, False)
        self.body = tk.Frame(root, bg=DARK, padx=31, pady=24)
        self.body.pack(fill="both", expand=True)
        self.text("ASTRA    /    ОЗВУЧКА ТРЕНЕРА", 9, GOLD, bold=True)
        self.text("Голоса LiveTTS", 23, PAPER, bold=True)
        self.text(
            "Здесь можно записать ещё один голос через Yandex SpeechKit. Четыре голоса уже входят в игру бесплатно.",
            10,
            MUTED,
            pad=6,
        )
        self.text("1    Выберите голос и манеру речи", 11, PAPER, bold=True, pad=8)
        labels = [f"{label}   ·   {ROLES[role]}" for label, role in LIVE_VOICES.values()]
        self.pick = ttk.Combobox(
            self.body, state="readonly", values=labels, width=44, font=("Arial", 11)
        )
        self.pick.current(0)
        self.pick.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.pick.pack(fill="x", pady=(0, 8), ipady=4)
        self.text("2    Введите API-ключ сервисного аккаунта", 11, PAPER, bold=True, pad=6)
        self.input = tk.Entry(
            self.body,
            show="*",
            textvariable=self.secret,
            bg=PANEL,
            fg=PAPER,
            insertbackground=GOLD,
            font=("Arial", 12),
            relief="flat",
            width=48,
        )
        self.input.pack(fill="x", ipady=6)
        self.text(
            "Ключ остаётся в памяти до закрытия студии. В Яндекс отправляются ключ и готовые тексты. Игровые данные не передаются.",
            10,
            MUTED,
            pad=6,
        )
        row = tk.Frame(self.body, bg=DARK)
        row.pack(fill="x", pady=(3, 8))
        for label, url in [("Как получить доступ", HELP), ("Тариф Яндекса", PRICING)]:
            link = tk.Button(
                row,
                text=label,
                command=partial(webbrowser.open, url),
                cursor="hand2",
                font=("Arial", 10, "underline"),
                bg=DARK,
                fg=GOLD,
                bd=0,
                highlightthickness=0,
                activebackground=DARK,
                activeforeground=PAPER,
            )
            link.pack(side="left", padx=(0, 14))
        self.text("3    Сначала послушайте образец", 11, PAPER, bold=True, pad=7)
        self.text("", 10, MUTED, variable=self.price)
        actions = tk.Frame(self.body, bg=DARK)
        actions.pack(fill="x", pady=(8, 0))
        self.sample = self.button(actions, "Записать пробу", self.try_sample)
        self.listen = self.button(actions, "Послушать", self.listen_now)
        self.all = self.button(actions, "Создать набор", self.request_pack, True)
        self.text("", 10, GOLD, variable=self.status, pad=10)
        self.stop = self.button(self.body, "Остановить после текущей фразы", self.stop_after)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        self.root.after(85, self.poll)

    def text(
        self,
        caption: str,
        size: int,
        color: str,
        *,
        bold: bool = False,
        pad: int = 3,
        variable: tk.StringVar | None = None,
    ) -> None:
        label = tk.Label(
            self.body,
            text=caption,
            bg=DARK,
            fg=color,
            wraplength=500,
            anchor="w",
            justify="left",
            font=("Arial", size, "bold" if bold else "normal"),
        )
        if variable is not None:
            label.configure(textvariable=variable)
        label.pack(fill="x", pady=(pad, pad))

    def button(
        self, frame: tk.Frame, title: str, callback: Callable[[], None], primary: bool = False
    ) -> tk.Button:
        btn = tk.Button(
            frame,
            text=title,
            command=callback,
            bg=GOLD if primary else PANEL,
            fg=DARK if primary else PAPER,
            font=("Arial", 10, "bold"),
            padx=12,
            pady=8,
            relief="flat",
            cursor="hand2",
            disabledforeground="#837973",
            highlightthickness=0,
            activebackground="#f9d1a3",
            activeforeground=DARK,
        )
        btn.pack(side="left", padx=(0, 7))
        return btn

    @property
    def voice(self) -> str:
        return list(LIVE_VOICES)[self.pick.current()]

    def refresh(self, message: str = "") -> None:
        first = missing(self.voice, SAMPLE)
        left = missing(self.voice, tuple(LINES))
        self.price.set(
            f"Проба из 3 фраз ≈ {estimate(len(first))}. Вся озвучка с учётом уже записанного ≈ {estimate(len(left))}. Расчёт по {estimate(1)} за фразу. Проверьте текущий тариф перед запуском."
        )
        self.status.set(
            message
            or (
                "Проба готова. Послушайте её перед полной записью."
                if not first
                else "Запросов без вашего подтверждения не будет."
            )
        )
        self.sample.configure(state="normal" if not self.busy and first else "disabled")
        self.listen.configure(state="disabled" if self.busy or first else "normal")
        self.all.configure(
            state="disabled" if self.busy or first else "normal",
            text="Создать набор" if left else "Сохранить набор",
        )
        self.input.configure(state="disabled" if self.busy else "normal")
        self.pick.configure(state="disabled" if self.busy else "readonly")
        self.stop.configure(state="normal" if self.busy else "disabled")

    def listen_now(self) -> None:
        try:
            play(preview(self.voice))
        except OSError:
            self.status.set(
                "Не удалось открыть проигрыватель. Образец находится в папке AstraVoice."
            )

    def try_sample(self) -> None:
        self.begin(None)

    def request_pack(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Сохранить набор голоса",
            defaultextension=".astra",
            initialfile="Astra-" + self.voice + ".astra",
            filetypes=[("Голос Astra", "*.astra")],
        )
        if path:
            self.begin(Path(path))

    def begin(self, dest: Path | None) -> None:
        if self.busy:
            return
        voice = self.voice
        keys = missing(voice, SAMPLE if dest is None else tuple(LINES))
        token = self.secret.get().strip()
        if keys:
            if not token:
                self.status.set(
                    "Введите API-ключ Яндекса. Подробности по ссылке «Как получить доступ»."
                )
                return
            prompt = (
                f"Сервис Yandex SpeechKit LiveTTS, голос {LIVE_VOICES[voice][0]}.\n"
                f"Отправить {len(keys)} фраз для разовой записи?\n\n"
                f"Оценка {estimate(len(keys))} с вашего платёжного аккаунта Яндекса. "
                "Итог зависит от действующего тарифа. Затраты за уже обработанные фразы сохраняются при остановке."
            )
            if not messagebox.askyesno(
                "Подтверждение платного синтеза", prompt, default=messagebox.NO, parent=self.root
            ):
                return
        self.busy = True
        self.cancel.clear()
        self.refresh("Готовим запись…")
        threading.Thread(target=self.worker, args=(voice, keys, token, dest), daemon=True).start()

    def worker(self, voice: str, keys: list[str], token: str, dest: Path | None) -> None:
        try:
            for i, key in enumerate(keys, 1):
                if self.cancel.is_set():
                    self.pending.put(("done", "Запись остановлена. Готовые фразы сохранены."))
                    return
                self.pending.put(("progress", f"Записываем фразу {i} из {len(keys)}…"))
                clip(voice, key, token)
                time.sleep(0.25)
            if dest is not None:
                save(voice, dest)
                self.pending.put(
                    ("done", "Набор готов. В игре нажмите на имя диктора и выберите «Из файла…».")
                )
            else:
                preview(voice)
                self.pending.put(("done", "Проба готова. Нажмите «Послушать»."))
        except ValueError as exc:
            self.pending.put(("done", str(exc)))
        except Exception:
            self.pending.put(
                ("done", "Операция прервана. Проверьте подключение и доступ к папке сохранения.")
            )

    def stop_after(self) -> None:
        self.cancel.set()
        self.status.set("Останавливаем запись после текущей фразы…")

    def poll(self) -> None:
        while not self.pending.empty():
            kind, text = self.pending.get_nowait()
            if kind == "progress":
                self.status.set(text)
            else:
                self.busy = False
                self.refresh(text)
        self.root.after(85, self.poll)

    def close(self) -> None:
        if self.busy:
            self.stop_after()
            return
        self.secret.set("")
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    if "--self-test" in sys.argv:
        root.withdraw()
    # Keep every control reachable at common laptop screen sizes and high UI scaling.
    original = float(root.tk.call("tk", "scaling"))
    root.tk.call("tk", "scaling", min(original, max(1.0, (root.winfo_screenheight() - 90) / 495)))
    window = Window(root)
    if "--self-test" in sys.argv:
        if len(LINES) != 104 or any(len(text) > 250 for text in LINES.values()):
            raise ValueError("Check the script")
        for i, speaker in enumerate(LIVE_VOICES):
            window.pick.current(i)
            window.refresh()
            if window.voice != speaker or estimate(3) != "0,75 ₽":
                raise ValueError("Studio setup failed")
        root.update_idletasks()
        if root.winfo_reqwidth() > 950 or root.winfo_reqheight() > 1000:
            raise ValueError("Window layout is too large")
        window.close()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
