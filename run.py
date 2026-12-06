"""Start 写字台. From source:  .venv\Scripts\python run.py   Installed: the shortcut runs this as 写字台.exe.

The server runs in the background and the page opens in the default browser. A small window stays open
as the control panel: closing it (or 退出) stops the server and releases the machine's serial port."""
import socket
import sys
import threading
import webbrowser

import uvicorn

PORT = 8790
URL = f"http://127.0.0.1:{PORT}"


def already_running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def main() -> None:
    if already_running():          # a second launch just brings the page up again
        webbrowser.open(URL)
        return
    from xiezitai.app import app
    from xiezitai.fleet import fleet      # imported late so a second launch stays instant
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning", log_config=None))
    threading.Thread(target=server.run, daemon=True).start()
    threading.Timer(1.5, lambda: webbrowser.open(URL)).start()

    import tkinter as tk
    from tkinter import messagebox

    def quit_app() -> None:
        if fleet.any_writing():
            if not messagebox.askyesno("写字台", "有机器还在写字，现在退出会停下来。确定退出吗？"):
                return
        fleet.disconnect_all()
        server.should_exit = True
        root.destroy()

    root = tk.Tk()
    root.title("写字台")
    root.configure(bg="#fbf6ee")
    root.resizable(False, False)
    tk.Label(root, text="写字台", font=("KaiTi", 22, "bold"), bg="#fbf6ee", fg="#5a4632").pack(padx=40, pady=(18, 0))
    tk.Label(root, text="小抄铺的写字机 · 见字如面\n界面在浏览器里打开，用完点“退出”", bg="#fbf6ee", fg="#a8917a", justify="center").pack(pady=6)
    row = tk.Frame(root, bg="#fbf6ee")
    row.pack(pady=(4, 18))
    tk.Button(row, text="打开界面", command=lambda: webbrowser.open(URL), bg="#8b5e3c", fg="white", relief="flat", padx=14, pady=4).pack(side="left", padx=6)
    tk.Button(row, text="退出", command=quit_app, bg="#fffdf8", fg="#8b5e3c", relief="flat", padx=18, pady=4).pack(side="left", padx=6)
    root.protocol("WM_DELETE_WINDOW", quit_app)
    try:
        import os
        ico = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(__file__)), "xiezitai.ico")
        if os.path.exists(ico):
            root.iconbitmap(ico)
    except Exception:  # noqa: BLE001
        pass
    root.mainloop()


if __name__ == "__main__":
    main()
