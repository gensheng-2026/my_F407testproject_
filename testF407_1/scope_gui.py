import tkinter as tk
from tkinter import ttk, messagebox
import matplotlib
matplotlib.use('TkAgg')
import matplotlib.font_manager as fm
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import serial
import serial.tools.list_ports
import time
import threading
import queue
from collections import deque
import numpy as np

try:
    fm.fontManager.addfont('C:/Windows/Fonts/msyh.ttc')
    matplotlib.rcParams['font.family'] = 'Microsoft YaHei'
except:
    pass

MAX_DISPLAY = 1024
DIVS_X = 10
DIVS_Y = 8
TRIG_PRE = 256
VREF = 3.3
ADC_MAX = 4095.0

C_BG = '#0d1117'
C_PANEL = '#161b22'
C_BORDER = '#30363d'
C_ACCENT = '#1f6feb'
C_RED = '#f85149'
C_GREEN = '#3fb950'
C_YELLOW = '#d2991d'
C_TEXT = '#e6edf3'
C_TEXT2 = '#8b949e'
C_PLOT_BG = '#0d1117'
C_SIGNAL = '#58a6ff'
C_GRID_MAJOR = '#21262d'
C_GRID_MINOR = '#161b22'
C_CURSOR = '#f0883e'

TIMEBASE_PRESETS = [
    (500, "500us"),
    (1000, "1ms"),
    (2000, "2ms"),
    (5000, "5ms"),
    (10000, "10ms"),
    (20000, "20ms"),
    (50000, "50ms"),
    (100000, "100ms"),
]

VDIV_PRESETS = [
    ("Auto", 0),
    ("0.1V", 0.1),
    ("0.2V", 0.2),
    ("0.5V", 0.5),
    ("1.0V", 1.0),
    ("2.0V", 2.0),
    ("3.3V", 3.3),
]


class ScopeApp:
    def __init__(self, root):
        self.root = root
        self.root.title("F407 Oscilloscope v2.1")
        self.root.configure(bg=C_BG)
        self.root.geometry("1420x900")
        self.root.minsize(1200, 700)

        self.ser = None
        self.wlock = threading.Lock()
        self.data_queue = queue.Queue()
        self.running = False
        self.scope_active = False

        self.wave_data = deque(maxlen=MAX_DISPLAY * 2)
        self.total_samples = 0
        self.frame_count = 0
        self.sample_rate = 100000
        self.trigger_level = 2048
        self.trigger_edge = 'rising'
        self.trigger_mode = 'auto'
        self.frozen = False
        self.frozen_data = []

        self.vdiv_vpv = 0.5
        self.vdiv_auto = True
        self.y_offset = 0

        self.reader_thread = None
        self.poll_id = None
        self.last_fps_time = time.time()
        self.fps_frames = 0
        self.fps = 0

        self.cursor_t1 = MAX_DISPLAY // 3
        self.cursor_t2 = MAX_DISPLAY * 2 // 3
        self.cursor_v1 = 1024
        self.cursor_v2 = 3072

        self.build_ui()
        self.refresh_ports()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def build_ui(self):
        s = ttk.Style()
        s.theme_use('clam')
        s.configure('.', background=C_BG, foreground=C_TEXT, font=('Microsoft YaHei', 9))
        s.configure('TFrame', background=C_BG)
        s.configure('TLabelframe', background=C_PANEL, foreground=C_TEXT, bordercolor=C_BORDER)
        s.configure('TLabelframe.Label', background=C_PANEL, foreground=C_ACCENT, font=('Microsoft YaHei', 10, 'bold'))
        s.configure('TLabel', background=C_BG, foreground=C_TEXT, font=('Microsoft YaHei', 9))
        s.configure('TCombobox', font=('Microsoft YaHei', 9))
        s.configure('TScale', background=C_BG)

        top_bar = tk.Frame(self.root, bg=C_PANEL, height=36)
        top_bar.pack(fill=tk.X)
        top_bar.pack_propagate(False)

        tk.Label(top_bar, text="F407 示波器 v2.1", bg=C_PANEL, fg=C_ACCENT,
                 font=('Microsoft YaHei', 12, 'bold')).pack(side=tk.LEFT, padx=15, pady=5)

        self.hdiv_label = tk.Label(top_bar, text="-- us/div", bg=C_PANEL, fg=C_ACCENT,
                                   font=('Consolas', 12, 'bold'))
        self.hdiv_label.pack(side=tk.LEFT, padx=30, pady=5)

        self.vdiv_label = tk.Label(top_bar, text="Auto V/div", bg=C_PANEL, fg=C_GREEN,
                                   font=('Consolas', 10))
        self.vdiv_label.pack(side=tk.LEFT, padx=15)

        self.fps_label = tk.Label(top_bar, text="FPS: --", bg=C_PANEL, fg=C_TEXT2,
                                  font=('Consolas', 10))
        self.fps_label.pack(side=tk.RIGHT, padx=15, pady=5)

        self.status_lbl = tk.Label(top_bar, text="● 未连接", bg=C_PANEL, fg=C_RED,
                                   font=('Consolas', 10))
        self.status_lbl.pack(side=tk.RIGHT, padx=10, pady=5)

        tk.Label(top_bar, text="|", bg=C_PANEL, fg=C_BORDER).pack(side=tk.RIGHT, padx=2)

        body = tk.Frame(self.root, bg=C_BG)
        body.pack(fill=tk.BOTH, expand=True)

        left = tk.Frame(body, bg=C_BG, width=310)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(5, 0), pady=5)
        left.pack_propagate(False)

        self.plot_frame = tk.Frame(body, bg=C_BG)
        self.plot_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)

        self._build_left(left)
        self._build_plot()

    def _build_left(self, parent):
        cw = tk.Canvas(parent, bg=C_BG, highlightthickness=0)
        sb = tk.Scrollbar(parent, orient=tk.VERTICAL, command=cw.yview)
        sf = tk.Frame(cw, bg=C_BG)
        sf.bind('<Configure>', lambda e: cw.configure(scrollregion=cw.bbox('all')))
        cw.create_window((0, 0), window=sf, anchor='nw')
        cw.configure(yscrollcommand=sb.set)

        def _mw(event):
            cw.itemconfig('all', width=cw.winfo_width())
        cw.bind('<Configure>', _mw)
        cw.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        def on_mousewheel(event):
            cw.yview_scroll(int(-1 * (event.delta / 120)), "units")
        cw.bind_all("<MouseWheel>", on_mousewheel)

        self._section(sf, "串口连接")
        r0 = tk.Frame(sf, bg=C_BG)
        r0.pack(fill=tk.X, pady=2, padx=8)
        tk.Label(r0, text="端口", fg=C_TEXT2, bg=C_BG, width=5).pack(side=tk.LEFT)
        self.port_cb = ttk.Combobox(r0, width=8, state='readonly')
        self.port_cb.pack(side=tk.LEFT, padx=5)
        tk.Label(r0, text="波特率", fg=C_TEXT2, bg=C_BG, width=6).pack(side=tk.LEFT, padx=(5, 0))
        self.baud_cb = ttk.Combobox(r0, width=8, values=['460800', '921600', '115200'], state='readonly')
        self.baud_cb.current(0)
        self.baud_cb.pack(side=tk.LEFT, padx=5)

        r1 = tk.Frame(sf, bg=C_BG)
        r1.pack(fill=tk.X, pady=5, padx=8)
        self.connect_btn = tk.Button(r1, text="打 开 串 口", command=self.toggle_serial,
                                     bg=C_GREEN, fg='#000', font=('Microsoft YaHei', 9, 'bold'),
                                     relief=tk.FLAT, padx=10, pady=4, cursor='hand2')
        self.connect_btn.pack(side=tk.LEFT, padx=2)
        tk.Button(r1, text="刷新", command=self.refresh_ports, bg=C_ACCENT, fg=C_TEXT,
                  font=('Microsoft YaHei', 9), relief=tk.FLAT, padx=8, pady=4, cursor='hand2').pack(side=tk.LEFT, padx=3)

        self._section(sf, "运行控制")
        r2 = tk.Frame(sf, bg=C_BG)
        r2.pack(fill=tk.X, pady=2, padx=8)
        self.run_btn = tk.Button(r2, text="▶  开 始 采 集", command=self.toggle_scope,
                                 bg=C_GREEN, fg='#000', font=('Microsoft YaHei', 9, 'bold'),
                                 relief=tk.FLAT, padx=10, pady=5, cursor='hand2', state=tk.DISABLED)
        self.run_btn.pack(fill=tk.X, pady=1)
        self.freeze_btn = tk.Button(r2, text="⏸  冻 结", command=self.toggle_freeze,
                                    bg=C_PANEL, fg=C_YELLOW, font=('Microsoft YaHei', 9),
                                    relief=tk.FLAT, padx=10, pady=4, cursor='hand2', state=tk.DISABLED)
        self.freeze_btn.pack(fill=tk.X, pady=1)

        self._section(sf, "水平时基 (Time/Div)")
        tb_frame = tk.Frame(sf, bg=C_BG)
        tb_frame.pack(fill=tk.X, padx=8, pady=3)
        for i, (sr, label) in enumerate(TIMEBASE_PRESETS):
            col = i % 4
            row = i // 4
            f = tk.Frame(tb_frame, bg=C_BG)
            f.grid(row=row, column=col, sticky='ew', padx=1, pady=1)
            tb_frame.grid_columnconfigure(col, weight=1)
            btn = tk.Button(f, text=label, width=10, font=('Consolas', 9),
                            bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=2, pady=3,
                            cursor='hand2', activebackground=C_ACCENT, activeforeground='#fff',
                            command=lambda sr=sr: self._set_timebase(sr))
            btn.pack(fill=tk.X, expand=True)

        self._section(sf, "垂直档位 (Volts/Div)")
        vd_frame = tk.Frame(sf, bg=C_BG)
        vd_frame.pack(fill=tk.X, padx=8, pady=3)
        self.vbtn_refs = []
        for i, (txt, vpv) in enumerate(VDIV_PRESETS):
            f = tk.Frame(vd_frame, bg=C_BG)
            f.grid(row=0, column=i, sticky='ew', padx=1, pady=1)
            vd_frame.grid_columnconfigure(i, weight=1)
            btn = tk.Button(f, text=txt, width=6, font=('Consolas', 8),
                            bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=2, pady=3,
                            cursor='hand2', activebackground=C_ACCENT, activeforeground='#fff',
                            command=lambda v=txt, pv=vpv: self._set_vdiv(v, pv))
            btn.pack(fill=tk.X, expand=True)
            self.vbtn_refs.append((btn, txt, vpv))

        tk.Label(sf, text="  Y偏移:", fg=C_TEXT2, bg=C_BG, font=('Microsoft YaHei', 9)).pack(anchor='w', padx=15, pady=(3, 0))
        self.y_off_var = tk.IntVar(value=0)
        self.yoff_scale = tk.Scale(sf, from_=-2048, to=2047, orient=tk.HORIZONTAL,
                                   variable=self.y_off_var, resolution=10,
                                   bg=C_BG, fg=C_TEXT, troughcolor=C_PANEL,
                                   highlightbackground=C_BG, length=260,
                                   command=lambda v: setattr(self, 'y_offset', int(float(v))))
        self.yoff_scale.pack(fill=tk.X, padx=15)
        tk.Button(sf, text="置零", command=lambda: [self.y_off_var.set(0), setattr(self, 'y_offset', 0)],
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=6, pady=1,
                  font=('Microsoft YaHei', 8), cursor='hand2').pack(pady=2)

        self._section(sf, "触发")
        r4 = tk.Frame(sf, bg=C_BG)
        r4.pack(fill=tk.X, pady=2, padx=8)
        tk.Label(r4, text="模式", fg=C_TEXT2, bg=C_BG, width=5).pack(side=tk.LEFT)
        self.trig_mode_cb = ttk.Combobox(r4, width=6, values=['Auto', 'Rise', 'Fall'], state='readonly')
        self.trig_mode_cb.current(0)
        self.trig_mode_cb.pack(side=tk.LEFT, padx=5)
        self.trig_mode_cb.bind('<<ComboboxSelected>>', lambda e: self._on_trig_change())

        r5 = tk.Frame(sf, bg=C_BG)
        r5.pack(fill=tk.X, pady=3, padx=8)
        tk.Label(r5, text="电平", fg=C_TEXT2, bg=C_BG, width=5).pack(side=tk.LEFT)
        self.trig_var = tk.IntVar(value=2048)
        self.trig_scale = tk.Scale(r5, from_=0, to=4095, orient=tk.HORIZONTAL,
                                   variable=self.trig_var, resolution=10,
                                   bg=C_BG, fg=C_TEXT, troughcolor=C_PANEL,
                                   highlightbackground=C_BG, length=180,
                                   command=lambda v: self._on_trig_level_change())
        self.trig_scale.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)

        self._section(sf, "光标")
        r6 = tk.Frame(sf, bg=C_BG)
        r6.pack(fill=tk.X, pady=2, padx=8)
        self.cur_t_label = tk.Label(r6, text="ΔT: --", fg=C_CURSOR, bg=C_BG, font=('Consolas', 9))
        self.cur_t_label.pack(side=tk.LEFT, padx=(0, 15))
        self.cur_v_label = tk.Label(r6, text="ΔV: --", fg=C_CURSOR, bg=C_BG, font=('Consolas', 9))
        self.cur_v_label.pack(side=tk.LEFT)

        r7 = tk.Frame(sf, bg=C_BG)
        r7.pack(fill=tk.X, pady=2, padx=8)
        tk.Button(r7, text="T1◀", command=lambda: self._move_cursor('t1', -10),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)
        tk.Button(r7, text="T1▶", command=lambda: self._move_cursor('t1', 10),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)
        tk.Label(r7, text=" T2:", fg=C_TEXT2, bg=C_BG).pack(side=tk.LEFT, padx=(10, 0))
        tk.Button(r7, text="◀", command=lambda: self._move_cursor('t2', -10),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)
        tk.Button(r7, text="▶", command=lambda: self._move_cursor('t2', 10),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)

        r8 = tk.Frame(sf, bg=C_BG)
        r8.pack(fill=tk.X, pady=2, padx=8)
        tk.Button(r8, text="V1▲", command=lambda: self._move_cursor('v1', 20),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)
        tk.Button(r8, text="V1▼", command=lambda: self._move_cursor('v1', -20),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)
        tk.Label(r8, text=" V2:", fg=C_TEXT2, bg=C_BG).pack(side=tk.LEFT, padx=(10, 0))
        tk.Button(r8, text="▲", command=lambda: self._move_cursor('v2', 20),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)
        tk.Button(r8, text="▼", command=lambda: self._move_cursor('v2', -20),
                  bg=C_PANEL, fg=C_TEXT, relief=tk.FLAT, padx=4, pady=1, cursor='hand2',
                  font=('Consolas', 8)).pack(side=tk.LEFT, padx=1)

        self._section(sf, "自动测量")
        self.meas_text = tk.Text(sf, height=6, bg=C_PLOT_BG, fg=C_GREEN,
                                 font=('Consolas', 9), relief=tk.FLAT, state=tk.DISABLED)
        self.meas_text.pack(fill=tk.X, padx=8, pady=3)

        self._section(sf, "信号发生器 (DAC)")
        sc = tk.Frame(sf, bg=C_BG)
        sc.pack(fill=tk.X, padx=8, pady=2)

        wf = tk.Frame(sc, bg=C_BG)
        wf.pack(fill=tk.X)
        self.wave_var = tk.StringVar(value='SIN')
        for txt, val in [('正弦', 'SIN'), ('方波', 'SQU'), ('三角', 'TRI'), ('锯齿', 'SAW')]:
            tk.Radiobutton(wf, text=txt, variable=self.wave_var, value=val,
                           bg=C_BG, fg=C_TEXT, selectcolor=C_ACCENT,
                           activebackground=C_BG, activeforeground=C_ACCENT,
                           font=('Microsoft YaHei', 8)).pack(side=tk.LEFT)

        pf = tk.Frame(sc, bg=C_BG)
        pf.pack(fill=tk.X, pady=3)
        tk.Label(pf, text="f:", fg=C_TEXT2, bg=C_BG).pack(side=tk.LEFT)
        self.freq_var = tk.IntVar(value=1000)
        tk.Spinbox(pf, from_=1, to=100000, textvariable=self.freq_var, width=7,
                   font=('Consolas', 9), bg=C_PLOT_BG, fg=C_TEXT).pack(side=tk.LEFT, padx=3)
        tk.Label(pf, text="A%:", fg=C_TEXT2, bg=C_BG).pack(side=tk.LEFT, padx=(8, 0))
        self.amp_var = tk.IntVar(value=100)
        tk.Spinbox(pf, from_=1, to=100, textvariable=self.amp_var, width=4,
                   font=('Consolas', 9), bg=C_PLOT_BG, fg=C_TEXT).pack(side=tk.LEFT, padx=3)

        bf = tk.Frame(sc, bg=C_BG)
        bf.pack(fill=tk.X, pady=3)
        self.sig_start_btn = tk.Button(bf, text="输出", command=self.start_signal,
                                       bg=C_GREEN, fg='#000', font=('Microsoft YaHei', 9, 'bold'),
                                       relief=tk.FLAT, padx=10, pady=3, cursor='hand2', state=tk.DISABLED)
        self.sig_start_btn.pack(side=tk.LEFT, padx=2)
        self.sig_stop_btn = tk.Button(bf, text="停止", command=self.stop_signal,
                                      bg=C_RED, fg='#fff', font=('Microsoft YaHei', 9, 'bold'),
                                      relief=tk.FLAT, padx=10, pady=3, cursor='hand2', state=tk.DISABLED)
        self.sig_stop_btn.pack(side=tk.LEFT, padx=5)

    def _section(self, parent, title):
        tk.Label(parent, text="", bg=C_BORDER, height=1).pack(fill=tk.X, padx=8, pady=(6, 0))
        tk.Label(parent, text=f"  {title}", bg=C_BG, fg=C_ACCENT,
                 font=('Microsoft YaHei', 9, 'bold')).pack(anchor='w', padx=8, pady=(2, 0))

    def _build_plot(self):
        self.fig = Figure(figsize=(10, 6), dpi=100, facecolor=C_BG)
        self.ax = self.fig.add_subplot(111)
        self.ax.set_facecolor(C_PLOT_BG)

        for i in range(DIVS_X + 1):
            lw = 0.8 if i % 5 == 0 else 0.3
            self.ax.axvline(x=i * (MAX_DISPLAY / DIVS_X),
                            color=C_GRID_MAJOR if i % 5 == 0 else C_GRID_MINOR,
                            linewidth=lw, linestyle='-')
        for i in range(DIVS_Y + 1):
            lw = 0.8 if i % 4 == 0 else 0.3
            self.ax.axhline(y=i * (ADC_MAX / DIVS_Y),
                            color=C_GRID_MAJOR if i % 4 == 0 else C_GRID_MINOR,
                            linewidth=lw, linestyle='-')

        self.ax.set_xlim(0, MAX_DISPLAY)
        self.ax.set_ylim(0, ADC_MAX)
        self.ax.tick_params(colors=C_TEXT2, labelsize=8, labelcolor=C_TEXT2, pad=2)
        for spine in self.ax.spines.values():
            spine.set_color(C_BORDER)

        (self.line,) = self.ax.plot([], [], color=C_SIGNAL, linewidth=1.3,
                                    antialiased=True, zorder=5)
        self.cur_t1_line = self.ax.axvline(x=self.cursor_t1, color=C_CURSOR, linewidth=0.8,
                                           linestyle='--', alpha=0.7, visible=False)
        self.cur_t2_line = self.ax.axvline(x=self.cursor_t2, color=C_CURSOR, linewidth=0.8,
                                           linestyle='--', alpha=0.7, visible=False)
        self.cur_v1_line = self.ax.axhline(y=self.cursor_v1, color=C_CURSOR, linewidth=0.8,
                                           linestyle='--', alpha=0.7, visible=False)
        self.cur_v2_line = self.ax.axhline(y=self.cursor_v2, color=C_CURSOR, linewidth=0.8,
                                           linestyle='--', alpha=0.7, visible=False)
        self.trig_line = self.ax.axhline(y=self.trigger_level, color=C_RED, linewidth=0.6,
                                         linestyle=':', alpha=0.5, visible=False)

        self.fig.tight_layout(pad=2.0)

        self.canvas = FigureCanvasTkAgg(self.fig, master=self.plot_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _set_timebase(self, tdiv_us):
        sps = MAX_DISPLAY / DIVS_X
        rate = int(sps / (tdiv_us / 1e6))
        rate = max(500, min(100000, rate))
        self.sample_rate = rate
        self._raw_write(f'ADC:RATE {rate}\r\n'.encode())

        actual_tdiv = sps / rate * 1e6
        if actual_tdiv >= 1000:
            self.hdiv_label.configure(text=f"{actual_tdiv / 1000:.2f} ms/div")
        else:
            self.hdiv_label.configure(text=f"{actual_tdiv:.0f} us/div")
        self._update_vdiv_label()

    def _set_vdiv(self, label, vpv):
        if vpv == 0:
            self.vdiv_auto = True
        else:
            self.vdiv_auto = False
            self.vdiv_vpv = vpv
        self._update_vdiv_label()
        if self.wave_data:
            self._redraw()

    def _update_vdiv_label(self):
        if self.vdiv_auto:
            self.vdiv_label.configure(text="Auto V/div", fg=C_GREEN)
        else:
            self.vdiv_label.configure(text=f"{self.vdiv_vpv:.1f}V/div", fg=C_YELLOW)

    def refresh_ports(self):
        ports = [p.device for p in serial.tools.list_ports.comports()]
        self.port_cb['values'] = ports
        if ports:
            self.port_cb.current(len(ports) - 1 if 'COM6' in ports else 0)

    def toggle_serial(self):
        if self.ser:
            self._close()
        else:
            self._open()

    def _open(self):
        port = self.port_cb.get()
        baud = int(self.baud_cb.get())
        if not port:
            messagebox.showwarning("警告", "请选择串口")
            return
        try:
            self.ser = serial.Serial(port, baud, timeout=0.02)
            time.sleep(0.2)
            self.ser.reset_input_buffer()
            self.running = True
            self.reader_thread = threading.Thread(target=self._reader, daemon=True)
            self.reader_thread.start()
            self.poll_id = self.root.after(30, self._poll)

            self.connect_btn.configure(text="断 开 连 接", bg=C_RED, fg='#fff')
            self.run_btn.configure(state=tk.NORMAL)
            self.freeze_btn.configure(state=tk.NORMAL)
            self.sig_start_btn.configure(state=tk.NORMAL)
            self.sig_stop_btn.configure(state=tk.NORMAL)
            self.status_lbl.configure(text=f"● {port}", fg=C_GREEN)

            resp = self._write_and_read('*IDN?')
        except Exception as e:
            messagebox.showerror("错误", f"打开串口失败: {e}")
            self.ser = None

    def _close(self):
        self.running = False
        if self.scope_active:
            self.scope_active = False
            self._raw_write(b'ADC:STOP\r\n')
        if self.poll_id:
            self.root.after_cancel(self.poll_id)
            self.poll_id = None
        if self.reader_thread:
            self.reader_thread.join(timeout=1)
        if self.ser:
            try:
                self.ser.close()
            except:
                pass
            self.ser = None
        self.status_lbl.configure(text="● 未连接", fg=C_RED)
        self.connect_btn.configure(text="打 开 串 口", bg=C_GREEN, fg='#000')
        self.run_btn.configure(state=tk.DISABLED)
        self.freeze_btn.configure(state=tk.DISABLED)
        self.sig_start_btn.configure(state=tk.DISABLED)
        self.sig_stop_btn.configure(state=tk.DISABLED)

    def _raw_write(self, data):
        if self.ser:
            with self.wlock:
                self.ser.write(data)

    def _write_and_read(self, cmd):
        if not self.ser:
            return ""
        with self.wlock:
            self.ser.write((cmd + '\r\n').encode())
            time.sleep(0.15)
            resp = self.ser.read(self.ser.in_waiting or 1)
            t0 = time.time()
            while time.time() - t0 < 0.3:
                n = self.ser.in_waiting
                if n:
                    resp += self.ser.read(n)
                time.sleep(0.02)
        return resp.decode(errors='replace').strip()

    def _reader(self):
        buf = b''
        while self.running:
            try:
                if self.ser and self.ser.in_waiting:
                    buf += self.ser.read(self.ser.in_waiting)

                if self.scope_active and not self.frozen and len(buf) > 5:
                    idx = buf.find(b'\xaa\x55')
                    while idx >= 0 and len(buf) >= idx + 6:
                        if idx > 0:
                            buf = buf[idx:]
                            idx = 0
                        cnt = (buf[2] << 8) | buf[3]
                        expect = 4 + cnt * 2
                        if len(buf) < expect:
                            break
                        frame = buf[4:expect]
                        samples = []
                        n = min(len(frame), cnt * 2)
                        for i in range(0, n - 1, 2):
                            samples.append((frame[i + 1] << 8) | frame[i])
                        if samples:
                            self.data_queue.put(samples)
                        buf = buf[expect:]
                        idx = buf.find(b'\xaa\x55') if len(buf) > 5 else -1
                elif len(buf) > 8192:
                    buf = buf[-512:]

                time.sleep(0.002)
            except Exception:
                time.sleep(0.05)

    def _poll(self):
        if not self.running:
            return

        got = False
        while not self.data_queue.empty():
            try:
                samples = self.data_queue.get_nowait()
                self.wave_data.extend(samples)
                self.total_samples += len(samples)
                self.frame_count += 1
                self.fps_frames += 1
                got = True
            except queue.Empty:
                break

        now = time.time()
        if now - self.last_fps_time >= 1.0:
            self.fps = self.fps_frames
            self.fps_frames = 0
            self.last_fps_time = now
            self.fps_label.configure(text=f"FPS: {self.fps}")

        if got:
            if not self.frozen:
                self._redraw()
            if self.frame_count % 10 == 1:
                self._update_meas()

        self.poll_id = self.root.after(30, self._poll)

    def _find_trigger(self, data):
        n = len(data)
        if n < 2:
            return 0
        lvl = self.trigger_level
        for i in range(1, n):
            prev = data[i - 1]
            cur = data[i]
            if self.trigger_edge == 'rising':
                if prev < lvl and cur >= lvl:
                    return i
            else:
                if prev > lvl and cur <= lvl:
                    return i
        return -1

    def _redraw(self):
        data = list(self.wave_data)
        if not data:
            return

        display_data = data
        n = len(data)

        if self.trigger_mode == 'normal' and n > 2:
            ti = self._find_trigger(data)
            if ti >= 0:
                start = max(0, ti - TRIG_PRE)
                display_data = data[start:start + MAX_DISPLAY]
            else:
                return
        else:
            if n > MAX_DISPLAY:
                display_data = data[-MAX_DISPLAY:]

        if not display_data:
            return

        data_arr = np.array(display_data, dtype=np.float64)

        if self.vdiv_auto:
            vmin_adc = np.min(data_arr)
            vmax_adc = np.max(data_arr)
            margin = max((vmax_adc - vmin_adc) * 0.15, 50)
            ylo = max(0, vmin_adc - margin)
            yhi = min(ADC_MAX, vmax_adc + margin)
        else:
            v_center = (self.vdiv_vpv * DIVS_Y / 2) / VREF * ADC_MAX
            v_half = self.vdiv_vpv * DIVS_Y / 2 / VREF * ADC_MAX
            ylo = max(0, v_center - v_half + self.y_offset)
            yhi = min(ADC_MAX, v_center + v_half + self.y_offset)

        if yhi <= ylo:
            yhi = ylo + 100

        if not self.frozen:
            x = np.arange(len(display_data))
            self.line.set_data(x, display_data)
            self.line.set_color(C_SIGNAL)

        self.ax.set_xlim(0, max(len(display_data), 10))
        self.ax.set_ylim(max(0, ylo), min(ADC_MAX, yhi))

        self.cur_t1_line.set_xdata([self.cursor_t1, self.cursor_t1])
        self.cur_t2_line.set_xdata([self.cursor_t2, self.cursor_t2])
        self.cur_t1_line.set_visible(self.scope_active)
        self.cur_t2_line.set_visible(self.scope_active)
        self.cur_v1_line.set_ydata([self.cursor_v1, self.cursor_v1])
        self.cur_v2_line.set_ydata([self.cursor_v2, self.cursor_v2])
        self.cur_v1_line.set_visible(self.scope_active)
        self.cur_v2_line.set_visible(self.scope_active)
        self.trig_line.set_ydata([self.trigger_level, self.trigger_level])
        self.trig_line.set_visible(self.scope_active)

        self.canvas.draw()

        spd = (MAX_DISPLAY / DIVS_X) / max(self.sample_rate, 1)
        if spd >= 0.001:
            self.hdiv_label.configure(text=f"{spd * 1000:.2f} ms/div")
        else:
            self.hdiv_label.configure(text=f"{spd * 1e6:.0f} us/div")

        self._update_vdiv_label()

        if self.sample_rate > 0:
            dt_samples = abs(self.cursor_t2 - self.cursor_t1)
            dt_sec = dt_samples / self.sample_rate
            if dt_sec < 0.001:
                self.cur_t_label.configure(text=f"ΔT: {dt_sec * 1e6:.1f}us")
            elif dt_sec < 1:
                self.cur_t_label.configure(text=f"ΔT: {dt_sec * 1000:.2f}ms")
            else:
                self.cur_t_label.configure(text=f"ΔT: {dt_sec:.3f}s")

            dv_adc = abs(self.cursor_v2 - self.cursor_v1)
            dv_volt = dv_adc * VREF / ADC_MAX
            freq_str = ""
            if dt_sec > 0:
                freq_str = f"  1/ΔT:{1.0 / dt_sec:.1f}Hz"
            self.cur_v_label.configure(text=f"ΔV: {dv_volt:.3f}V{freq_str}")

    def _update_meas(self):
        data = list(self.wave_data)
        if len(data) < 10:
            return
        arr = np.array(data, dtype=np.float64)
        vmin = np.min(arr)
        vmax = np.max(arr)
        vavg = np.mean(arr)
        vpp = vmax - vmin
        vrms = np.sqrt(np.mean((arr - vavg) ** 2))

        mv = VREF / ADC_MAX
        lines = [
            f"Vpp : {vpp * mv:.3f}V   Vrms: {vrms * mv:.3f}V",
            f"Vmax: {vmax * mv:.3f}V   Vmin: {vmin * mv:.3f}V",
            f"Vavg: {vavg * mv:.3f}V  样本: {self.total_samples:,}",
        ]

        crossings = 0
        mid = (vmax + vmin) / 2
        prev = arr[0] > mid
        for v in arr:
            cur = v > mid
            if cur != prev:
                crossings += 1
                prev = cur
        if self.sample_rate > 0 and len(data) > 0:
            freq = (crossings / 2) * self.sample_rate / len(data)
            lines.append(f"频率: {freq:.1f} Hz  占空比: {(np.sum(arr > mid) / len(arr) * 100):.1f}%")

        self.meas_text.configure(state=tk.NORMAL)
        self.meas_text.delete('1.0', tk.END)
        self.meas_text.insert(tk.END, '\n'.join(lines))
        self.meas_text.configure(state=tk.DISABLED)

    def _on_trig_change(self):
        mode = self.trig_mode_cb.get()
        if mode == 'Rise':
            self.trigger_edge = 'rising'
            self.trigger_mode = 'normal'
        elif mode == 'Fall':
            self.trigger_edge = 'falling'
            self.trigger_mode = 'normal'
        else:
            self.trigger_mode = 'auto'
            self.trigger_edge = 'rising'

    def _on_trig_level_change(self):
        self.trigger_level = self.trig_var.get()

    def _move_cursor(self, which, delta):
        if which == 't1':
            self.cursor_t1 = max(0, min(MAX_DISPLAY - 1, self.cursor_t1 + delta))
        elif which == 't2':
            self.cursor_t2 = max(0, min(MAX_DISPLAY - 1, self.cursor_t2 + delta))
        elif which == 'v1':
            self.cursor_v1 = max(0, min(int(ADC_MAX), self.cursor_v1 + delta))
        elif which == 'v2':
            self.cursor_v2 = max(0, min(int(ADC_MAX), self.cursor_v2 + delta))

    def toggle_scope(self):
        if self.scope_active:
            self._raw_write(b'ADC:STOP\r\n')
            self.scope_active = False
            self.run_btn.configure(text="▶  开 始 采 集", bg=C_GREEN)
        else:
            self.wave_data.clear()
            self.total_samples = 0
            self.frame_count = 0
            self.fps_frames = 0
            self.last_fps_time = time.time()
            self.frozen = False
            self.frozen_data = []
            self.freeze_btn.configure(text="⏸  冻 结", bg=C_PANEL, fg=C_YELLOW)
            self._raw_write(b'ADC:START\r\n')
            self.scope_active = True
            self.run_btn.configure(text="■  停 止 采 集", bg=C_RED, fg='#fff')

    def toggle_freeze(self):
        self.frozen = not self.frozen
        if self.frozen:
            self.frozen_data = list(self.wave_data)
            self.freeze_btn.configure(text="▶  解 冻", bg=C_ACCENT, fg=C_TEXT)
            if self.frozen_data:
                x = np.arange(len(self.frozen_data))
                self.line.set_data(x, self.frozen_data)
                self.line.set_color('#ffaa00')
                self.canvas.draw()
        else:
            self.frozen_data = []
            self.freeze_btn.configure(text="⏸  冻 结", bg=C_PANEL, fg=C_YELLOW)
            self.line.set_color(C_SIGNAL)

    def start_signal(self):
        self._write_and_read(f'DAC:{self.wave_var.get()} {self.freq_var.get()} {self.amp_var.get()}')

    def stop_signal(self):
        self._write_and_read('DAC:STOP')

    def on_close(self):
        self.running = False
        if self.poll_id:
            self.root.after_cancel(self.poll_id)
        if self.ser:
            try:
                self._raw_write(b'ADC:STOP\r\n')
                self.ser.close()
            except:
                pass
            self.ser = None
        self.root.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    app = ScopeApp(root)
    root.mainloop()
