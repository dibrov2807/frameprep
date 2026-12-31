#!/usr/bin/env python3
"""Local desktop front end for the FramePrep CLI. No media libraries required."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading

CLI = Path(__file__).resolve().with_name("frameprep.py")


def parse_expect(text):
    text = text.strip()
    if not text:
        return None
    if not text.isascii() or not text.isdecimal():
        raise ValueError("Введите целое число от 0 или оставьте поле пустым.")
    return int(text)


def new_destination(parent, name, source):
    name = name.strip()
    if (not name or name in {".", ".."} or any(ch in name for ch in "/\\")
            or any(ord(ch) < 32 for ch in name) or Path(name).anchor):
        raise ValueError("Введите имя одной новой папки, без пути и разделителей.")
    parent = Path(parent).resolve(strict=True)
    source = Path(source).resolve(strict=True)
    dest = parent / name
    if not parent.is_dir() or parent == source or source in parent.parents:
        raise ValueError("Выберите папку за пределами исходной папки.")
    if os.path.lexists(str(dest)):
        raise ValueError("Это имя уже занято. Существующую папку не перезаписываем.")
    return dest


def run_cli(verb, source, expect=None, probe=False, destination=None, allow=False):
    """No shell interpolation; run our bundled CLI using this Python."""
    args = [sys.executable, "-B", str(CLI), verb, str(source)]
    if verb == "scan":
        args += ["--json"]
    elif verb == "export" and destination:
        args += [str(destination)]
        if allow:
            args += ["--allow-warnings"]
    else:
        raise ValueError("Некорректная команда FramePrep.")
    if expect is not None:
        args += ["--expect", str(expect)]
    if probe:
        args += ["--probe"]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env, encoding="utf-8", errors="replace", check=False)
    if verb == "scan" and result.returncode in (0, 1):
        try:
            report = json.loads(result.stdout)
            if (isinstance(report["count"], int) and isinstance(report["files"], list)
                    and isinstance(report["issues"], list) and report["count"] == len(report["files"])):
                return report
        except (ValueError, KeyError, TypeError):
            pass
    elif verb == "export" and result.returncode == 0:
        return
    message = result.stderr.strip() or result.stdout.strip()
    if "requires ffprobe" in message:
        message = "ffprobe не найден. Снимите отметку «Сведения о видео» и повторите проверку."
    raise ValueError(message or "Команда не завершилась. Попробуйте проверить папку ещё раз.")


def export_reviewed(source, expect, probe, destination, reviewed):
    # A renamed, replaced or added file invalidates the operator's preview.
    if run_cli("scan", source, expect, probe) != reviewed:
        raise ValueError("После проверки состав или содержимое папки изменились. Проверьте её заново.")
    run_cli("export", source, expect, probe, destination, allow=bool(reviewed["issues"]))


def issue_text(issue):
    code = issue.get("code")
    if code == "no_media":
        return "Не найдено поддерживаемых фото или видео. Подпапки не проверяются."
    if code == "count_mismatch":
        return "Ожидалось: {expected}; найдено: {found}.".format(**issue)
    if code == "empty_file":
        return "Пустой файл: " + issue["source"]
    if code == "probe_failed":
        return "Не удалось прочитать параметры видео: " + issue["source"]
    if code == "missing_numbers":
        return "Пропуски в исходной нумерации: " + ", ".join(
            str(a) if a == b else "{}–{}".format(a, b) for a, b in issue["ranges"])
    if code == "duplicate_number":
        return "Один номер ({}): {}".format(issue["number"], ", ".join(issue["files"]))
    if code == "duplicate_content":
        return "Одинаковое содержимое: " + ", ".join(issue["files"])
    return json.dumps(issue, ensure_ascii=False)


def report_text(report):
    lines = ["Файлов: {} • Предупреждений: {}".format(report["count"], len(report["issues"])), ""]
    lines += ["• " + issue_text(x) for x in report["issues"]] or ["Предупреждений нет."]
    if report["files"]:
        lines += ["", "ИМЯ КОПИИ   ←   ИСХОДНЫЙ ФАЙЛ"]
        for row in report["files"]:
            info = row.get("probe") or {}
            details = []
            if info.get("codec_name"):
                details.append(str(info["codec_name"]))
            if info.get("width") and info.get("height"):
                details.append("{}×{}".format(info["width"], info["height"]))
            if "duration_seconds" in info:
                details.append("{:.1f} с".format(info["duration_seconds"]))
            suffix = "   [" + " · ".join(details) + "]" if details else ""
            lines.append("{}   ←   {}{}".format(row["exported"], row["source"], suffix))
    return "\n".join(lines)


class FramePrepUI:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import filedialog, messagebox, simpledialog, ttk
        from tkinter.scrolledtext import ScrolledText
        self.root, self.fd, self.mb, self.sd = root, filedialog, messagebox, simpledialog
        root.title("FramePrep • Подготовка медиапапки")
        root.geometry("765x555")
        root.minsize(545, 430)
        self.events = queue.Queue()
        self.busy, self.reviewed = False, None
        self.source = tk.StringVar(root)
        self.expected = tk.StringVar(root)
        self.probe = tk.BooleanVar(root, False)
        self.status = tk.StringVar(root, "Выберите папку с фотографиями или видео.")
        box = ttk.Frame(root, padding=16)
        box.pack(expand=True, fill="both")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(5, weight=1)
        ttk.Label(box, text="Проверка и нумерация файлов",
                  font=("TkDefaultFont", 17, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(box, text="Только файлы верхнего уровня. Исходники остаются на месте; сети нет.").grid(
            row=1, column=0, sticky="w", pady=(2, 12))
        row = ttk.Frame(box)
        row.grid(row=2, column=0, sticky="ew")
        row.columnconfigure(1, weight=1)
        self.choose_btn = ttk.Button(row, text="Выбрать папку…", command=self.choose_source)
        self.choose_btn.grid(row=0, column=0, padx=(0, 8))
        ttk.Entry(row, textvariable=self.source, state="readonly").grid(row=0, column=1, sticky="ew")
        row = ttk.Frame(box)
        row.grid(row=3, column=0, sticky="w", pady=8)
        ttk.Label(row, text="Ожидается файлов (необязательно):").pack(side="left")
        self.count_field = ttk.Entry(row, textvariable=self.expected, width=7)
        self.count_field.pack(side="left", padx=6)
        self.probe_btn = ttk.Checkbutton(row, text="Сведения о видео (ffprobe)", variable=self.probe)
        self.probe_btn.pack(side="left", padx=4)
        row = ttk.Frame(box)
        row.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        self.scan_btn = ttk.Button(row, text="1. Проверить", command=self.scan)
        self.scan_btn.pack(side="left")
        self.save_btn = ttk.Button(row, text="2. Сохранить копии…", command=self.save)
        self.save_btn.pack(side="left", padx=8)
        self.log = ScrolledText(box, wrap="word", height=12, state="disabled", padx=8, pady=8)
        self.log.grid(row=5, column=0, sticky="nsew")
        ttk.Label(box, textvariable=self.status, wraplength=620).grid(row=6, column=0, sticky="w", pady=(9, 0))
        for var in (self.source, self.expected, self.probe):
            var.trace_add("write", self.invalidate)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.controls()
        root.after(100, self.poll)

    def set_log(self, text):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("end", text)
        self.log.configure(state="disabled")

    def invalidate(self, *_):
        self.reviewed = None
        self.set_log("")
        self.status.set("Проверьте выбранную папку." if self.source.get() else "Выберите папку.")
        self.controls()

    def controls(self):
        for widget in (self.choose_btn, self.probe_btn, self.count_field):
            widget.state(["disabled"] if self.busy else ["!disabled"])
        self.scan_btn.state(["!disabled"] if self.source.get() and not self.busy else ["disabled"])
        self.save_btn.state(["!disabled"] if self.reviewed and self.reviewed["files"] and not self.busy
                            else ["disabled"])

    def choose_source(self):
        folder = self.fd.askdirectory(parent=self.root, title="Папка исходников", mustexist=True)
        if folder:
            self.source.set(folder)

    def background(self, kind, func):
        self.busy = True
        self.controls()
        def work():
            try:
                result = func()
                self.events.put((kind, result, None))
            except Exception as exc:
                self.events.put((kind, None, str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def scan(self):
        if self.busy or not self.source.get():
            return
        try:
            expected = parse_expect(self.expected.get())
        except ValueError as exc:
            self.mb.showwarning("Ожидаемое количество", str(exc), parent=self.root)
            return
        source, probe = self.source.get(), self.probe.get()
        self.reviewed = None
        self.set_log("")
        self.status.set("Проверяю имена и содержимое файлов. Ничего не записываю…")
        self.background("scan", lambda: run_cli("scan", source, expected, probe))

    def save(self):
        if self.busy or not self.reviewed or not self.reviewed["files"]:
            return
        report = self.reviewed
        source = Path(self.source.get())
        expected, probe = parse_expect(self.expected.get()), self.probe.get()
        parent = self.fd.askdirectory(parent=self.root, title="Где создать новую папку?",
                                      initialdir=str(source.parent), mustexist=True)
        if not parent:
            return
        name = self.sd.askstring("Новая папка", "Имя новой папки с копиями:", parent=self.root,
                                 initialvalue=source.name + " — FramePrep")
        if not name:
            return
        try:
            dest = new_destination(parent, name, source)
        except (OSError, ValueError) as exc:
            self.mb.showerror("Нельзя сохранить сюда", str(exc), parent=self.root)
            return
        if report["issues"] and not self.mb.askyesno("Предупреждения",
                "В отчёте предупреждений: {}. Вы просмотрели их и хотите всё равно сохранить копии?".format(
                len(report["issues"])), default="no", parent=self.root):
            return
        if not self.mb.askyesno("Подтверждение", "Скопировать {} файлов в новую папку?\n\n{}".format(
                report["count"], dest), default="no", parent=self.root):
            return
        self.status.set("Проверяю актуальность списка и копирую файлы…")
        def export():
            export_reviewed(source, expected, probe, dest, report)
            return str(dest)
        self.background("export", export)

    def poll(self):
        try:
            kind, data, error = self.events.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            if error:
                self.reviewed = None
                self.status.set("Не удалось завершить. Повторите проверку.")
                self.set_log(error)
                self.mb.showerror("FramePrep", error, parent=self.root)
            elif kind == "scan":
                self.reviewed = data
                self.set_log(report_text(data))
                self.status.set("Проверено. Копии ещё не создавались.")
            else:
                self.status.set("Копии сохранены: " + data)
                self.mb.showinfo("Готово", "Копии и отчёты сохранены:\n" + data, parent=self.root)
            self.controls()
        self.root.after(100, self.poll)

    def close(self):
        if self.busy:
            self.mb.showinfo("Операция в процессе", "Дождитесь окончания операции перед закрытием.",
                             parent=self.root)
        else:
            self.root.destroy()


def main():
    try:
        import tkinter as tk
        root = tk.Tk()
    except (ImportError, RuntimeError) as exc:
        print("Нужен Python 3 с Tk. Также доступен CLI: python3 frameprep.py --help.\n" + str(exc),
              file=sys.stderr)
        return 2
    except Exception as exc:
        print("Не удалось открыть окно FramePrep: " + str(exc), file=sys.stderr)
        return 2
    FramePrepUI(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
