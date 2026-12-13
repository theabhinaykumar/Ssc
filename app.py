"""Theabhinaykumar desktop and explicit session approval."""
import json
import queue
import socket
import threading
import time
import tkinter as tk
from io import BytesIO
from tkinter import filedialog, messagebox

import customtkinter as ctk

from PIL import Image, ImageTk

from session import Session
from screen_view import MAX_FRAME_PIXELS, ZOOM_LEVELS, normalized_pointer, valid_frame_size, view_geometry
from transport import PORT, client_handshake, connect, host_handshake, local_ip, new_code, normalize_code, tailnet_ip, verify_peer

Image.MAX_IMAGE_PIXELS = MAX_FRAME_PIXELS

KEYS = {"Return": "enter", "Escape": "esc", "BackSpace": "backspace",
        "Control_L": "ctrl", "Control_R": "ctrl", "Shift_L": "shift",
        "Shift_R": "shift", "Alt_L": "alt", "Alt_R": "alt",
        "Prior": "pageup", "Next": "pagedown", "Super_L": "win",
        "Super_R": "win", "Delete": "delete"}


class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue(256)
        self.stop = threading.Event()
        self.listener = None
        self.pending = None
        self.session = None
        self.generation = 0
        self.approval = None
        self.held_keys = set()
        self.held_buttons = set()
        self.last_motion = 0
        self.screen_size = None
        self.photo = None
        self.frame_image = None
        self.screen_item = None
        self.screen_layout = None
        self.resize_pending = False
        self.zoom = "Fit"
        self.focus_view = False
        self.view_only = False
        self.remote_input_active = False
        self.reconnect_job = None
        self.network_refresh = 0
        self.input_api = None

        self.camera_photo = None
        self.screen_origin = (0, 0)
        self.root.title("Theabhinaykumar")
        root.geometry("1200x810")
        root.minsize(900, 680)
        root.configure(fg_color="#eef2f8")
        root.protocol("WM_DELETE_WINDOW", self.quit)

        header = self.card(root)
        header.pack(fill="x", padx=20, pady=(18, 10))
        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.pack(side="left", padx=17, pady=11)
        self.label(brand, "Theabhinaykumar", 25, True).pack(anchor="w")
        self.label(brand, "SCREEN SHARE SECURE CONECTION", 11, color="#566680").pack(anchor="w")
        self.button(header, "End session", self.end, danger=True).pack(side="right", padx=16)

        connection = self.card(root)
        self.connection_panel = connection
        connection.pack(fill="x", padx=20, pady=(0, 10))
        self.invite = tk.StringVar()
        self.button(connection, "Host this laptop", self.host).grid(row=0, column=0, padx=12, pady=(12, 6), sticky="ew")
        ctk.CTkEntry(connection, textvariable=self.invite, state="readonly", corner_radius=10,
                     border_color="#d7e0ee").grid(row=0, column=1, padx=(0, 8), pady=(12, 6), sticky="ew")
        self.button(connection, "Copy invite", self.copy_invite, secondary=True).grid(row=0, column=2, padx=(0, 12), pady=(12, 6), sticky="ew")
        self.label(connection, "Join a session", 13, True).grid(row=1, column=0, padx=12, pady=(0, 10))
        self.peer = ctk.CTkEntry(connection, placeholder_text="Paste the invite from the other laptop",
                                 corner_radius=10, border_color="#d7e0ee")
        self.peer.grid(row=1, column=1, padx=(0, 8), pady=(0, 10), sticky="ew")
        self.peer.bind("<Return>", lambda event: self.join())
        self.button(connection, "Connect", self.join).grid(row=1, column=2, padx=(0, 12), pady=(0, 10), sticky="ew")
        self.host_key = tk.StringVar(value=new_code())
        self.host_key.trace_add("write", self.lowercase_key)
        self.label(connection, "Host key", 13, True).grid(row=2, column=0, padx=12, pady=(0, 10))
        ctk.CTkEntry(connection, textvariable=self.host_key, corner_radius=10).grid(
            row=2, column=1, padx=(0, 8), pady=(0, 10), sticky="ew")
        self.button(connection, "New key", lambda: self.host_key.set(new_code()), secondary=True).grid(
            row=2, column=2, padx=(0, 12), pady=(0, 10), sticky="ew")
        connection.columnconfigure(1, weight=1)

        self.status = tk.StringVar(value="Idle. Host this laptop or paste an invite.")
        self.status_label = ctk.CTkLabel(root, textvariable=self.status, text_color="#42536b", anchor="w",
                                         wraplength=850)
        self.status_label.pack(fill="x", padx=23, pady=(0, 7))
        self.network_label = self.label(root, "● Offline", 12, True, "#64748b")
        self.network_label.pack(anchor="w", padx=23, pady=(0, 5))
        self.approval_bar = self.card(root)
        self.request_text = self.label(self.approval_bar, "", 13, True)
        self.request_text.pack(side="left", padx=12, pady=9)
        self.button(self.approval_bar, "Accept", lambda: self.answer(True)).pack(side="left", padx=5)
        self.button(self.approval_bar, "Reject", lambda: self.answer(False), secondary=True).pack(side="left", padx=5)

        self.workspace = ctk.CTkFrame(root, fg_color="transparent")
        self.workspace.pack(fill="both", expand=True, padx=20, pady=(0, 18))
        self.workspace.rowconfigure(0, weight=1)
        self.workspace.columnconfigure(0, weight=1)
        self.workspace.columnconfigure(1, minsize=310)

        stage = ctk.CTkFrame(self.workspace, corner_radius=18, fg_color="#162238")
        stage.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.label(stage, "Screen share", 16, True, "#f3f6fb").pack(anchor="w", padx=15, pady=(8, 3))
        viewbar = ctk.CTkFrame(stage, fg_color="transparent")
        viewbar.pack(fill="x", padx=10, pady=(0, 5))
        self.zoom_menu = ctk.CTkOptionMenu(viewbar, values=list(ZOOM_LEVELS),
                                          command=self.change_zoom, width=86)
        self.zoom_menu.set("Fit")
        self.zoom_menu.pack(side="left", padx=(0, 4))
        self.focus_button = self.button(viewbar, "Focus view", self.toggle_focus, secondary=True)
        self.focus_button.pack(side="left", padx=4)
        self.view_button = self.button(viewbar, "View only", self.toggle_view_only, secondary=True)
        self.view_button.pack(side="left", padx=4)
        self.frame_label = self.label(viewbar, "", 11, color="#dce6f8")
        self.frame_label.pack(side="right", padx=4)
        viewport = tk.Frame(stage, background="#10192b")
        viewport.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        viewport.rowconfigure(0, weight=1)
        viewport.columnconfigure(0, weight=1)
        self.screen = tk.Canvas(viewport, background="#10192b", highlightthickness=0, takefocus=True)
        self.screen.grid(row=0, column=0, sticky="nsew")
        xscroll = tk.Scrollbar(viewport, orient="horizontal", command=self.screen.xview)
        yscroll = tk.Scrollbar(viewport, orient="vertical", command=self.screen.yview)
        xscroll.grid(row=1, column=0, sticky="ew")
        yscroll.grid(row=0, column=1, sticky="ns")
        self.screen.configure(xscrollcommand=xscroll.set, yscrollcommand=yscroll.set)
        self.screen.bind("<Configure>", self.resize_view)
        toolbar = ctk.CTkFrame(stage, fg_color="transparent")
        toolbar.pack(fill="x", padx=10, pady=(0, 10))
        self.muted = tk.BooleanVar()
        self.mic_button = ctk.CTkSwitch(toolbar, text="Mute mic", variable=self.muted,
                                        command=self.mute, text_color="#ffffff", state="disabled")
        self.mic_button.pack(side="left", padx=8)
        self.camera_button = self.button(toolbar, "Camera on", self.toggle_camera, secondary=True)
        self.camera_button.pack(side="left", padx=8)
        self.share_button = self.button(toolbar, "Pause screen", self.toggle_share, secondary=True)
        self.share_button.pack(side="left", padx=8)
        self.control_button = self.button(toolbar, "Pause control", self.toggle_control, secondary=True)
        self.control_button.pack(side="left", padx=8)
        self.quality_menu = ctk.CTkOptionMenu(stage, values=["Standard", "HD"],
                                             command=self.change_quality, width=100)
        self.quality_menu.set("Standard")

        sidebar = self.card(self.workspace)
        self.sidebar = sidebar
        sidebar.grid(row=0, column=1, sticky="nsew")
        self.label(sidebar, "Video call", 16, True).pack(anchor="w", padx=13, pady=(9, 4))
        self.remote_video = self.label(sidebar, "Peer camera off", 13, color="#c2d0e7")
        self.remote_video.configure(fg_color="#19263c", corner_radius=12, height=147, width=282)
        self.remote_video.pack(fill="x", padx=12)
        self.label(sidebar, "Chat & files", 16, True).pack(anchor="w", padx=13, pady=(8, 4))
        self.history = ctk.CTkTextbox(sidebar, height=100, state="disabled", wrap="word",
                                      corner_radius=12, fg_color="#edf2f8", text_color="#233552")
        self.history.pack(fill="both", expand=True, padx=12)
        self.message = ctk.CTkEntry(sidebar, placeholder_text="Type a message", corner_radius=10,
                                    border_color="#d7e0ee")
        self.message.pack(fill="x", padx=12, pady=(8, 5))
        self.message.bind("<Return>", lambda event: self.chat())
        actions = ctk.CTkFrame(sidebar, fg_color="transparent")
        actions.pack(fill="x", padx=12, pady=(0, 11))
        self.file_button = self.button(actions, "Share file", self.share_file, secondary=True)
        self.file_button.pack(side="left")
        self.chat_button = self.button(actions, "Send", self.chat)
        self.chat_button.pack(side="right")
        self.set_session_controls()
        self.placeholder()
        self.screen.bind("<Motion>", lambda event: self.pointer(event, "move"))
        self.screen.bind("<ButtonPress>", lambda event: self.pointer(event, "down"))
        self.screen.bind("<ButtonRelease>", lambda event: self.pointer(event, "up"))
        self.screen.bind("<MouseWheel>", lambda event: self.pointer(event, "wheel"))
        self.screen.bind("<KeyPress>", lambda event: self.key(event, "kd"))
        self.screen.bind("<KeyRelease>", lambda event: self.key(event, "ku"))
        self.screen.bind("<FocusOut>", self.deactivate_input)
        self.screen.bind("<Leave>", self.deactivate_input)
        self.root.after(25, self.poll)

    @staticmethod
    def card(parent):
        return ctk.CTkFrame(parent, corner_radius=18, fg_color="#ffffff",
                            border_color="#e1e8f2", border_width=1)

    @staticmethod
    def label(parent, text, size, bold=False, color="#15243c"):
        return ctk.CTkLabel(parent, text=text, text_color=color,
                            font=ctk.CTkFont(size=size, weight="bold" if bold else "normal"))

    @staticmethod
    def button(parent, text, command, secondary=False, danger=False):
        fill, hover, ink = "#275de5", "#1d49ba", "#ffffff"
        if danger:
            fill, hover, ink = "#fce7e9", "#f8d1d6", "#921d36"
        elif secondary:
            fill, hover, ink = "#e9effb", "#d9e4f7", "#233f77"
        return ctk.CTkButton(parent, text=text, command=command, corner_radius=10,
                             fg_color=fill, hover_color=hover, text_color=ink, width=90)

    def set_session_controls(self):
        state = "normal" if self.session else "disabled"
        for widget in (self.mic_button, self.camera_button, self.file_button, self.chat_button):
            widget.configure(state=state)
        host_state = "normal" if self.session and self.session.host else "disabled"
        self.share_button.configure(state=host_state)
        self.control_button.configure(state=host_state if self.input_api else "disabled")
        viewer_state = "normal" if self.session and not self.session.host else "disabled"
        for widget in (self.zoom_menu, self.focus_button, self.view_button):
            widget.configure(state=viewer_state)
        self.quality_menu.configure(state=host_state)
        if host_state == "normal":
            self.quality_menu.pack(anchor="w", padx=15, pady=(0, 8))
        else:
            self.quality_menu.pack_forget()

    def toggle_camera(self):
        if self.session:
            if self.session.camera_enabled.is_set():
                self.session.camera_enabled.clear()
                self.camera_button.configure(text="Camera on")
            else:
                self.session.camera_enabled.set()
                self.camera_button.configure(text="Camera off")

    def toggle_share(self):
        if self.session and self.session.host:
            self.session.sharing = not self.session.sharing
            self.share_button.configure(text="Pause screen" if self.session.sharing else "Share screen")
            if not self.session.sharing:
                self.release_inputs()

    def toggle_control(self):
        if self.session and self.session.host:
            self.session.controlling = not self.session.controlling
            self.control_button.configure(text="Pause control" if self.session.controlling else "Allow control")
            if not self.session.controlling:
                self.release_inputs()

    def share_file(self):
        session = self.session
        if not session:
            return
        path = filedialog.askopenfilename(parent=self.root, title="Select a file to share")
        if path and self.session is session and not session.closed.is_set():
            try:
                session.files.send_file(path)
                self.log("File offered. Waiting for the peer to accept.")
            except (ValueError, OSError) as error:
                self.log(str(error))

    def receive_file(self, session, offer):
        name, size = offer
        accepted = messagebox.askyesno("Incoming file", f"Save {name}? ({size:,} bytes)", parent=self.root)
        path = filedialog.asksaveasfilename(parent=self.root, initialfile=name,
                                           title="Save shared file") if accepted else None
        if self.session is session and not session.closed.is_set():
            try:
                session.files.answer(path)
            except (ValueError, OSError, queue.Full) as error:
                self.log(str(error) or "Could not respond to the file offer.")
            else:
                if path:
                    self.log(f"Receiving {name}…")

    def draw_camera(self):
        try:
            data = self.session.incoming_video.get_nowait()
        except queue.Empty:
            return
        if not data:
            self.camera_photo = None
            self.remote_video.configure(image=None, text="Peer camera off")
            return
        try:
            with Image.open(BytesIO(data), formats=["JPEG"]) as image:
                if image.width > 640 or image.height > 480:
                    return
                image.thumbnail((264, 143))
                self.camera_photo = ctk.CTkImage(image.copy(), size=image.size)
            self.remote_video.configure(image=self.camera_photo, text="")
        except (OSError, ValueError, Image.DecompressionBombError):
            return

    def clear_screen(self, message):
        self.frame_image = None
        self.screen_size = None
        self.photo = None
        self.screen_item = None
        self.screen_layout = None
        self.screen.delete("all")
        self.screen.configure(scrollregion=(0, 0, 1, 1))
        self.screen.xview_moveto(0)
        self.screen.yview_moveto(0)
        self.frame_label.configure(text="")
        self.screen.create_text(20, 20, anchor="nw", fill="white", text=message)

    def placeholder(self):
        self.clear_screen("The remote screen appears here after approval.")

    def change_zoom(self, zoom):
        self.send_input(["release"])
        self.zoom = zoom
        self.screen_layout = None
        self.screen.xview_moveto(0)
        self.screen.yview_moveto(0)
        self.render_frame()

    def resize_view(self, event=None):
        if not self.resize_pending:
            self.resize_pending = True
            self.root.after_idle(self.finish_resize)

    def finish_resize(self):
        self.resize_pending = False
        self.render_frame()

    def toggle_focus(self):
        self.send_input(["release"])
        self.focus_view = not self.focus_view
        if self.focus_view:
            self.sidebar.grid_remove()
            self.connection_panel.pack_forget()
            self.workspace.columnconfigure(1, minsize=0)
        else:
            self.workspace.columnconfigure(1, minsize=310)
            self.sidebar.grid()
            self.connection_panel.pack(before=self.status_label, fill="x", padx=20, pady=(0, 10))
        self.focus_button.configure(text="Restore panels" if self.focus_view else "Focus view")
        self.resize_view()

    def toggle_view_only(self):
        self.send_input(["release"])
        self.view_only = not self.view_only
        self.view_button.configure(text="Enable input" if self.view_only else "View only")
        self.screen.configure(cursor="arrow" if self.view_only else "crosshair")

    def change_quality(self, quality):
        if self.session and self.session.host:
            self.session.screen_hd = quality == "HD"

    def render_frame(self):
        if self.frame_image is None:
            return
        viewport = (self.screen.winfo_width(), self.screen.winfo_height())
        size, origin, extent = view_geometry(self.frame_image.size, viewport, self.zoom)
        layout = size, origin, extent
        image = self.frame_image
        if size != image.size:
            image = image.resize(size, Image.Resampling.BILINEAR)
        self.photo = ImageTk.PhotoImage(image)
        self.screen_size, self.screen_origin = size, origin
        if self.screen_item is None:
            self.screen.delete("all")
            self.screen_item = self.screen.create_image(*origin, anchor="nw", image=self.photo)
        else:
            self.screen.coords(self.screen_item, *origin)
            self.screen.itemconfigure(self.screen_item, image=self.photo)
        if layout != self.screen_layout:
            self.screen.configure(scrollregion=(0, 0, *extent))
            if self.zoom == "Fit":
                self.screen.xview_moveto(0)
                self.screen.yview_moveto(0)
            self.screen_layout = layout
        fw, fh = self.frame_image.size
        percent = round(100 * size[0] / fw)
        self.frame_label.configure(text=f"{fw}×{fh} | {percent}%")

    def copy_invite(self):
        if self.invite.get():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.invite.get())

    def lowercase_key(self, *_):
        value = self.host_key.get()
        if value != value.lower():
            self.host_key.set(value.lower())

    def start_job(self, job, *args, retry=False):
        self.end()
        self.reconnect_job = (job, args)
        if job == self.serve and len(args) == 3:
            self.listener = args[2]
        self.stop = threading.Event()
        self.status.set("Reconnecting with the same key; host approval required…" if retry else
                        "Checking Tailscale and preparing connection…")
        if retry:
            self.network_label.configure(text="● Reconnecting", text_color="#dc2626")
        threading.Thread(target=self.worker, args=(self.generation, self.stop, job, args, retry),
                         daemon=True).start()

    def host(self):
        try:
            code = normalize_code(self.host_key.get())
        except ValueError as error:
            self.status.set(str(error))
            return
        self.start_job(self.serve, code, None)

    def join(self):
        try:
            ip, code = self.peer.get().split()
            tailnet_ip(ip)
            code = normalize_code(code)
        except ValueError:
            self.status.set("Paste the complete invite from the other laptop.")
            return
        self.start_job(self.dial, ip, code)

    def worker(self, generation, stopped, job, args, retry=False):
        def emit(event, payload):
            self.events.put((event, (generation, payload)))

        deadline = time.monotonic() + 90 if retry else None
        while not stopped.is_set():
            try:
                job(stopped, emit, local_ip(), *args, deadline=deadline)
                return
            except Exception as error:
                if stopped.is_set():
                    return
                if not retry or isinstance(error, ValueError) or time.monotonic() >= deadline:
                    emit("failed", str(error))
                    return
                stopped.wait(2)

    def serve(self, stopped, emit, source, code, expected_peer, listener=None, deadline=None):
        attempts = {}
        transferred = False
        existing = listener is not None
        listener = listener if existing else socket.socket()
        try:
            if not existing:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((source, PORT))
                listener.listen(2)
            elif listener.getsockname()[0] != source:
                raise ValueError("Tailscale address changed. Start a new session.")
            listener.settimeout(0.35)
            emit("hosting", (listener, f"{source} {code}"))
            while not stopped.is_set():
                if deadline is not None and time.monotonic() >= deadline:
                    raise ValueError("Reconnect window expired. Start a new session.")
                try:
                    conn, (peer, _) = listener.accept()
                except TimeoutError:
                    continue
                try:
                    if expected_peer is not None and peer != expected_peer:
                        continue
                    now = time.monotonic()
                    recent = [t for t in attempts.get(peer, []) if now - t < 60]
                    if len(recent) >= 5:
                        continue
                    attempts[peer] = recent + [now]
                    emit("pending", conn)
                    verify_peer(peer)
                    if host_handshake(conn, code, lambda: self.ask(stopped, emit, peer)):
                        session = Session(conn, True, self.events)
                        session.approved_peer = peer
                        session.host_listener = listener
                        emit("connected", session)
                        transferred = True
                        conn = None
                        return
                except (ValueError, OSError, EOFError):
                    pass
                finally:
                    if conn is not None:
                        conn.close()
        finally:
            if not transferred:
                listener.close()

    @staticmethod
    def ask(stopped, emit, peer):
        reply = queue.Queue(1)
        deadline = time.monotonic() + 35
        emit("approval", (peer, reply, deadline))
        while not stopped.is_set() and time.monotonic() < deadline:
            try:
                return reply.get(timeout=0.25)
            except queue.Empty:
                pass
        return False

    def dial(self, stopped, emit, source, peer, code, deadline=None):
        conn = connect(source, peer)
        emit("pending", conn)
        try:
            if not stopped.is_set() and client_handshake(conn, code):
                emit("connected", Session(conn, False, self.events))
                return
            raise ValueError("Invite rejected, expired or no longer valid.")
        except Exception:
            conn.close()
            raise

    def answer(self, accepted):
        if self.approval:
            reply, deadline = self.approval
            if time.monotonic() < deadline:
                reply.put_nowait(accepted)
        self.approval = None
        self.approval_bar.pack_forget()

    def end(self):
        self.reconnect_job = None
        self.remote_input_active = False
        self.network_label.configure(text="● Offline", text_color="#64748b")
        self.answer(False)
        self.generation += 1
        self.stop.set()
        if self.listener:
            self.listener.close()
            self.listener = None
        if self.pending:
            try:
                self.pending.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.pending.close()
            self.pending = None
        if self.session:
            if not self.session.closed.is_set():
                self.session.end_gracefully()
            self.session = None
        self.release_inputs()
        self.invite.set("")
        if self.focus_view:
            self.toggle_focus()
        self.zoom = "Fit"
        self.zoom_menu.set("Fit")
        self.view_only = False
        self.view_button.configure(text="View only")
        self.screen.configure(cursor="arrow")
        self.quality_menu.set("Standard")
        self.screen_size = None
        self.photo = None
        self.camera_photo = None
        self.remote_video.configure(image=None, text="Peer camera off")
        self.camera_button.configure(text="Camera on")
        self.share_button.configure(text="Pause screen")
        self.control_button.configure(text="Pause control")
        self.set_session_controls()
        self.placeholder()
        self.status.set("Idle. Host this laptop or paste an invite.")

    def quit(self):
        self.end()
        self.root.destroy()

    def mute(self):
        if self.session:
            self.session.mic = not self.muted.get()

    def log(self, text):
        self.history.configure(state="normal")
        self.history.insert("end", text + "\n")
        self.history.see("end")
        self.history.configure(state="disabled")

    def chat(self):
        text = self.message.get().strip()
        if text and self.session:
            data = text.encode("utf-8")
            if len(data) > 4096:
                self.log("Message is too long.")
                return
            self.session.send(b"C", data)
            self.log("You: " + text)
            self.message.delete(0, "end")

    def send_input(self, items):
        if (self.session and not self.session.host and self.screen_size
                and (not self.view_only or items == ["release"])):
            self.session.send(b"I", json.dumps(items).encode())

    def deactivate_input(self, event=None):
        if self.remote_input_active:
            self.send_input(["release"])
        self.remote_input_active = False

    def cursor_in_image(self):
        if not self.screen_size or self.view_only:
            return False
        x, y = self.screen.winfo_pointerxy()
        if self.screen.winfo_containing(x, y) is not self.screen:
            return False
        return normalized_pointer(self.screen.canvasx(x - self.screen.winfo_rootx()),
                                  self.screen.canvasy(y - self.screen.winfo_rooty()),
                                  self.screen_size, self.screen_origin) is not None

    def pointer(self, event, action):
        if not self.screen_size or self.view_only:
            self.deactivate_input()
            return
        if not (0 <= event.x < self.screen.winfo_width() and 0 <= event.y < self.screen.winfo_height()):
            self.deactivate_input()
            return
        point = normalized_pointer(self.screen.canvasx(event.x), self.screen.canvasy(event.y),
                                   self.screen_size, self.screen_origin)
        if point is None:
            self.deactivate_input()
            return
        self.remote_input_active = True
        if action == "up" and event.num in (4, 5):
            return
        if action == "down":
            self.screen.focus_set()
        if action == "move":
            now = time.monotonic()
            if now - self.last_motion < 0.04:
                return
            self.last_motion = now
        if action == "down" and event.num in (4, 5):
            action, button = "wheel", 1 if event.num == 4 else -1
        elif action == "wheel":
            button = 1 if event.delta > 0 else -1
        else:
            button = event.num if action in ("up", "down") else 0
        self.send_input([action, *point, button])

    def key(self, event, action):
        if not self.cursor_in_image():
            self.deactivate_input()
            return "break"
        self.remote_input_active = True
        self.send_input([action, KEYS.get(event.keysym, event.keysym.lower())])
        return "break"

    def release_inputs(self):
        if self.input_api:
            api = self.input_api
            failsafe = api.FAILSAFE
            api.FAILSAFE = False
            try:
                for key in self.held_keys:
                    api.keyUp(key, _pause=False)
                for button in self.held_buttons:
                    api.mouseUp(button=button, _pause=False)
            finally:
                api.FAILSAFE = failsafe
                self.held_keys.clear()
                self.held_buttons.clear()

    def apply_input(self, command):
        api = self.input_api
        if not isinstance(command, list) or not command:
            return
        if command == ["release"]:
            self.release_inputs()
        elif len(command) == 2 and command[0] in ("kd", "ku"):
            action, key = command
            if isinstance(key, str) and key in api.KEYBOARD_KEYS:
                if action == "kd":
                    api.keyDown(key, _pause=False)
                    self.held_keys.add(key)
                else:
                    api.keyUp(key, _pause=False)
                    self.held_keys.discard(key)
        elif len(command) == 4 and command[0] in ("move", "down", "up", "wheel"):
            action, x, y, button = command
            if not all(type(v) in (float, int) and 0 <= v <= 1 for v in (x, y)) or type(button) is not int:
                return
            width, height = api.size()
            api.moveTo(max(1, min(width - 2, round(x * (width - 1)))),
                       max(1, min(height - 2, round(y * (height - 1)))), _pause=False)
            buttons = {1: "left", 2: "middle", 3: "right"}
            if action == "wheel" and button in (-1, 1):
                api.scroll(button, _pause=False)
            elif action == "down" and button in buttons:
                api.mouseDown(button=buttons[button], _pause=False)
                self.held_buttons.add(buttons[button])
            elif action == "up" and button in buttons:
                api.mouseUp(button=buttons[button], _pause=False)
                self.held_buttons.discard(buttons[button])

    def draw_frame(self):
        try:
            data = self.session.incoming_frame.get_nowait()
        except queue.Empty:
            return
        if not data:
            self.send_input(["release"])
            self.clear_screen("Peer paused screen sharing.")
            return
        try:
            with Image.open(BytesIO(data), formats=["JPEG"]) as image:
                if not valid_frame_size(image.size):
                    raise ValueError("Unexpected screen size.")
                self.frame_image = image.copy()
            self.render_frame()
        except (OSError, ValueError, Image.DecompressionBombError):
            self.end()
            self.status.set("Session ended after an invalid screen frame.")

    def process(self, event, data):
        if event in ("input", "chat", "file_offer", "file_note", "camera_error", "screen_error", "audio_error"):
            session, payload = data
            if session is not self.session or session.closed.is_set():
                return
            if event == "chat":
                self.log("Peer: " + payload)
            elif event == "file_offer":
                self.root.after_idle(self.receive_file_if_current, session, payload)
            elif event == "file_note":
                self.log(payload)
            elif event == "camera_error":
                self.camera_button.configure(text="Camera on")
                self.log(f"Camera unavailable: {payload}")
            elif event == "screen_error":
                session.controlling = False
                self.share_button.configure(text="Screen unavailable", state="disabled")
                self.control_button.configure(state="disabled")
                self.release_inputs()
                self.log(f"Screen unavailable: {payload}")
            elif event == "audio_error":
                self.mic_button.configure(state="disabled")
                self.log(f"Voice unavailable: {payload}")
            elif session.sharing and session.controlling:
                try:
                    self.apply_input(payload)
                except Exception as error:
                    session.controlling = False
                    self.control_button.configure(text="Allow control")
                    try:
                        self.release_inputs()
                    except Exception as release_error:
                        self.log(f"Could not release desktop input: {release_error}")
                    self.log(f"Remote control paused: {error}")
                    self.status.set("Connected • Remote control paused after an input error")
            return
        generation, payload = data
        if generation != self.generation:
            if event == "connected":
                payload.close()
                if payload.host:
                    payload.host_listener.close()
            elif event == "hosting":
                payload[0].close()
            elif event == "pending":
                payload.close()
            return
        if event == "failed":
            self.end()
            self.status.set("Connection failed. " + payload)
        elif event == "hosting":
            self.listener, invite = payload
            self.invite.set(invite)
            self.status.set("Hosting. Share the invite privately. Voice, screen and control require your approval.")
        elif event == "pending":
            self.pending = payload
        elif event == "approval":
            peer, reply, deadline = payload
            self.approval = (reply, deadline)
            self.request_text.configure(text=f"{peer} requests screen, control, mic and chat. Camera and files are optional.")
            self.approval_bar.pack(before=self.workspace, fill="x", padx=20, pady=(0, 8))
        elif event == "connected":
            self.session = payload
            if payload.host and self.reconnect_job:
                job, args = self.reconnect_job
                self.reconnect_job = (job, (args[0], payload.approved_peer, payload.host_listener))
            self.pending = None
            self.listener = payload.host_listener if payload.host else None
            self.invite.set("")
            self.input_api = None
            self.mute()
            try:
                # Start the socket workers before potentially slow desktop imports.
                payload.start()
            except (OSError, RuntimeError) as error:
                self.end()
                self.status.set(f"Session startup failed: {type(error).__name__}: {error}")
                return
            try:
                if payload.host:
                    import pyautogui
                    self.input_api = pyautogui
            except Exception as error:
                payload.controlling = False
                self.input_api = None
                self.log(f"Desktop control unavailable: {error}")
            self.set_session_controls()
            self.status.set("Connected • Microphone follows Mute mic • End session disconnects both laptops")
            if payload.host:
                self.clear_screen("Your screen is being shared. Use the controls below to pause access.")

    def receive_file_if_current(self, session, payload):
        if self.session is session and not session.closed.is_set():
            self.receive_file(session, payload)

    def poll(self):
        for _ in range(32):
            try:
                event, data = self.events.get_nowait()
            except queue.Empty:
                break
            self.process(event, data)
        if self.approval and time.monotonic() >= self.approval[1]:
            self.answer(False)
        if self.session:
            if self.session.closed.is_set():
                reason = self.session.disconnect_reason or "Peer disconnected."
                # Retry only unexpected transport failure, never protocol violations or deliberate end.
                retry = (self.reconnect_job if not self.session.peer_ended and
                         any(term in reason for term in ("TimeoutError", "ConnectionResetError",
                             "BrokenPipeError", "ConnectionAbortedError", "EOFError", "OSError")) else None)
                if retry and self.session.host:
                    # Retain the bound listening socket to avoid Windows rebind/TIME_WAIT.
                    self.listener = None
                self.end()
                self.log(f"Session disconnected: {reason}")
                if retry:
                    self.start_job(retry[0], *retry[1], retry=True)
                else:
                    self.status.set(f"Session disconnected: {reason}")
            else:
                now = time.monotonic()
                if now - self.network_refresh >= 1:
                    self.network_refresh = now
                    state, rtt, rx, tx, fps = self.session.link.snapshot()
                    color = {"green": "#16a34a", "yellow": "#ca8a04", "red": "#dc2626"}[state]
                    name = {"green": "Good", "yellow": "Slow", "red": "Network issue"}[state]
                    latency = f"{rtt:.0f} ms" if rtt is not None else "measuring"
                    self.network_label.configure(text=f"● {name} | {latency} | ↓ {rx:.2f} ↑ {tx:.2f} Mbps | {fps:.1f} FPS", text_color=color)
                self.draw_camera()
                if not self.session.host:
                    if self.remote_input_active and not self.cursor_in_image():
                        self.deactivate_input()
                    self.draw_frame()
        self.root.after(25, self.poll)


if __name__ == "__main__":
    ctk.set_appearance_mode("light")
    root = ctk.CTk()
    App(root)
    root.mainloop()
