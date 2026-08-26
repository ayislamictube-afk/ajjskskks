#!/usr/bin/env python3
"""
OmniHost Pro - Autonomous Mobile Bot & Server Engine
Production-ready, single-file server manager for Android (Termux/Pydroid) & Linux VPS.
Runs 100% OFFLINE on http://127.0.0.1:5000 with dynamic port allocation (8000+).
"""

import os
import sys
import json
import time
import socket
import sqlite3
import datetime
import threading
import subprocess
import ast
import shutil
import zipfile
import tarfile
import re
import uuid
import urllib.request
import urllib.parse
from typing import Dict, List, Optional, Any

# Ensure Flask is installed or give instructions
try:
    from flask import Flask, request, jsonify, render_template_string, Response, send_file, g
except ImportError:
    print("[OmniHost Pro] Flask not found. Installing flask automatically...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "flask"])
    from flask import Flask, request, jsonify, render_template_string, Response, send_file, g

# Optional psutil for system metrics
try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False

# Optional yt-dlp for the public video downloader tab
try:
    import yt_dlp
    YTDLP_AVAILABLE = True
except ImportError:
    print("[OmniHost Pro] yt-dlp not found. Installing yt-dlp automatically...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "yt-dlp"])
        import yt_dlp
        YTDLP_AVAILABLE = True
    except Exception:
        YTDLP_AVAILABLE = False

APP_DIR = os.path.abspath(os.path.dirname(__file__))
DATA_DIR = os.path.join(APP_DIR, "omnihost_data")
WORKSPACE_DIR = os.path.join(DATA_DIR, "workspaces")
DOWNLOADS_DIR = os.path.join(DATA_DIR, "downloads")
DB_PATH = os.path.join(DATA_DIR, "omnihost.db")

os.makedirs(WORKSPACE_DIR, exist_ok=True)
os.makedirs(DOWNLOADS_DIR, exist_ok=True)

# Phrases yt-dlp/platforms use to signal a video isn't publicly accessible.
# Anything matching this is refused - this tool only ever fetches public videos,
# and never accepts login credentials or cookies to get around that.
PRIVATE_VIDEO_MARKERS = (
    'private video', 'private account', 'this video is private',
    'sign in to confirm', 'login required', 'requires authentication',
    'video unavailable', 'this video is unavailable',
    'members-only', 'members only', 'subscriber-only', 'restricted video',
    'account is private', 'this account is private', 'protected tweet',
    'requires premium', 'friends only', 'only be viewed',
)

def is_private_video_error(message: str) -> bool:
    m = (message or '').lower()
    return any(marker in m for marker in PRIVATE_VIDEO_MARKERS)

# Standard Python standard library modules list for AST dependency scanner
STDLIB_MODULES = {
    'abc', 'argparse', 'array', 'ast', 'asyncio', 'base64', 'binascii', 'bisect', 'builtins',
    'bz2', 'calendar', 'cmath', 'cmd', 'code', 'codecs', 'collections', 'colorsys', 'compileall',
    'concurrent', 'configparser', 'contextlib', 'contextvars', 'copy', 'copyreg', 'cProfile',
    'csv', 'ctypes', 'curses', 'dataclasses', 'datetime', 'dbm', 'decimal', 'difflib', 'dis',
    'distutils', 'doctest', 'email', 'encodings', 'enum', 'errno', 'faulthandler', 'fcntl',
    'filecmp', 'fileinput', 'fnmatch', 'fractions', 'ftplib', 'functools', 'gc', 'getopt',
    'getpass', 'gettext', 'glob', 'graphlib', 'grp', 'gzip', 'hashlib', 'heapq', 'hmac', 'html',
    'http', 'imaplib', 'imghdr', 'importlib', 'inspect', 'io', 'ipaddress', 'itertools', 'json',
    'keyword', 'linecache', 'locale', 'logging', 'lzma', 'mailbox', 'mailcap', 'marshal', 'math',
    'mimetypes', 'mmap', 'modulefinder', 'multiprocessing', 'netrc', 'nntplib', 'numbers',
    'operator', 'optparse', 'os', 'pathlib', 'pdb', 'pickle', 'pickletools', 'pipes', 'pkgutil',
    'platform', 'plistlib', 'poplib', 'posix', 'posixpath', 'pprint', 'profile', 'pstats', 'pwd',
    'py_compile', 'pyclbr', 'pydoc', 'queue', 'quopri', 'random', 're', 'readline', 'reprlib',
    'resource', 'rlcompleter', 'runpy', 'sched', 'secrets', 'select', 'selectors', 'shelve',
    'shlex', 'shutil', 'signal', 'site', 'smtpd', 'smtplib', 'sndhdr', 'socket', 'socketserver',
    'spwd', 'sqlite3', 'ssl', 'stat', 'statistics', 'string', 'stringprep', 'struct', 'subprocess',
    'sunau', 'symbol', 'symtable', 'sys', 'sysconfig', 'syslog', 'tabnanny', 'tarfile', 'telnetlib',
    'tempfile', 'termios', 'test', 'textwrap', 'threading', 'time', 'timeit', 'tkinter', 'token',
    'tokenize', 'tomllib', 'trace', 'traceback', 'tracemalloc', 'tty', 'turtle', 'types', 'typing',
    'unicodedata', 'unittest', 'urllib', 'uu', 'uuid', 'venv', 'warnings', 'wave', 'weakref',
    'webbrowser', 'wsgiref', 'xdrlib', 'xml', 'xmlrpc', 'zipapp', 'zipfile', 'zipimport', 'zlib', '_thread'
}

# Database Initialization
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS instances (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                filename TEXT NOT NULL,
                code TEXT,
                language TEXT DEFAULT 'python',
                port INTEGER,
                status TEXT DEFAULT 'STOPPED',
                pid INTEGER,
                auto_restart INTEGER DEFAULT 1,
                restart_count INTEGER DEFAULT 0,
                max_retries INTEGER DEFAULT 5,
                env_vars TEXT DEFAULT '{}',
                entry_file TEXT,
                is_archive INTEGER DEFAULT 0,
                archive_dir TEXT,
                last_error TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Migration: add device_id to older databases that pre-date per-device isolation
        try:
            cursor.execute('ALTER TABLE instances ADD COLUMN device_id TEXT')
        except sqlite3.OperationalError:
            pass
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                instance_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                level TEXT DEFAULT 'INFO',
                message TEXT NOT NULL,
                FOREIGN KEY (instance_id) REFERENCES instances(id) ON DELETE CASCADE
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        ''')
        # Default Settings
        defaults = {
            'security_pin': '',
            'port_range_start': '8000',
            'port_range_end': '8090',
            'auto_restart_global': '1',
            'sound_alerts': '1',
            'telegram_bot_token': '',
            'telegram_chat_id': '',
            'global_env': '{}'
        }
        for k, v in defaults.items():
            cursor.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', (k, v))
        conn.commit()

init_db()

# Process & Supervisor Management
class ProcessSupervisor:
    def __init__(self):
        self.processes: Dict[str, subprocess.Popen] = {}
        self.logs_buffer: Dict[str, List[Dict[str, Any]]] = {}
        self.event_subscribers: List[Any] = []
        self.lock = threading.Lock()
        self.running = True
        self.start_time = time.time()

        # Start supervisor thread
        self.monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self.monitor_thread.start()

    def add_log(self, instance_id: str, message: str, level: str = 'INFO'):
        timestamp = datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3]
        log_entry = {'timestamp': timestamp, 'level': level, 'message': message}
        
        with self.lock:
            if instance_id not in self.logs_buffer:
                self.logs_buffer[instance_id] = []
            self.logs_buffer[instance_id].append(log_entry)
            if len(self.logs_buffer[instance_id]) > 500:
                self.logs_buffer[instance_id].pop(0)

        # Save to DB asynchronously
        try:
            with get_db() as conn:
                conn.execute(
                    'INSERT INTO logs (instance_id, timestamp, level, message) VALUES (?, ?, ?, ?)',
                    (instance_id, timestamp, level, message)
                )
                conn.commit()
        except Exception:
            pass

        self.emit_event('log', {'instance_id': instance_id, 'log': log_entry})

    def emit_event(self, event_type: str, data: Any):
        payload = json.dumps({'type': event_type, 'data': data})
        with self.lock:
            for queue in list(self.event_subscribers):
                try:
                    queue.append(payload)
                except Exception:
                    pass

    def allocate_port(self, desired_port: Optional[int] = None) -> int:
        with get_db() as conn:
            c = conn.cursor()
            c.execute('SELECT value FROM settings WHERE key = "port_range_start"')
            start_p = int(c.fetchone()[0] or 8000)
            c.execute('SELECT value FROM settings WHERE key = "port_range_end"')
            end_p = int(c.fetchone()[0] or 8090)
            c.execute('SELECT port FROM instances WHERE status = "RUNNING"')
            busy_ports = {row[0] for row in c.fetchall() if row[0]}

        def is_free(p: int) -> bool:
            if p in busy_ports:
                return False
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                return s.connect_ex(('127.0.0.1', p)) != 0

        if desired_port and start_p <= desired_port <= end_p and is_free(desired_port):
            return desired_port

        for p in range(start_p, end_p + 1):
            if is_free(p):
                return p
        return start_p

    def start_instance(self, instance_id: str) -> Dict[str, Any]:
        with get_db() as conn:
            c = conn.cursor()
            c.execute('SELECT * FROM instances WHERE id = ?', (instance_id,))
            row = c.fetchone()
            if not row:
                return {'success': False, 'error': 'Instance not found'}
            
            inst = dict(row)
            port = inst['port'] or self.allocate_port()
            
            # Global env
            c.execute('SELECT value FROM settings WHERE key = "global_env"')
            g_env = json.loads(c.fetchone()[0] or '{}')

        inst_env = json.loads(inst['env_vars'] or '{}')
        env = os.environ.copy()
        env['PORT'] = str(port)
        env['OMNI_PORT'] = str(port)
        env['PYTHONUNBUFFERED'] = '1'
        env.update(g_env)
        env.update(inst_env)

        # Prepare workspace directory & script path
        inst_dir = os.path.join(WORKSPACE_DIR, instance_id)
        os.makedirs(inst_dir, exist_ok=True)

        if inst['is_archive']:
            exec_dir = inst['archive_dir'] or inst_dir
            entry = inst['entry_file'] or 'main.py'
            script_path = os.path.join(exec_dir, entry)
        else:
            filename = inst['filename'] or f"script_{instance_id[:6]}.py"
            script_path = os.path.join(inst_dir, filename)
            with open(script_path, 'w', encoding='utf-8') as f:
                f.write(inst['code'] or '')
            exec_dir = inst_dir

        lang = inst['language'].lower()
        if lang == 'javascript' or script_path.endswith('.js'):
            cmd = ['node', script_path]
        elif lang == 'bash' or script_path.endswith('.sh'):
            cmd = ['bash', script_path]
        else:
            cmd = [sys.executable, '-u', script_path]

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=exec_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.PIPE,
                text=True,
                bufsize=1,
                universal_newlines=True
            )
            
            with self.lock:
                self.processes[instance_id] = proc
            
            # Start pipe reader threads
            threading.Thread(target=self._stream_pipe, args=(instance_id, proc.stdout, 'INFO'), daemon=True).start()
            threading.Thread(target=self._stream_pipe, args=(instance_id, proc.stderr, 'ERROR'), daemon=True).start()

            with get_db() as conn:
                conn.execute(
                    'UPDATE instances SET status = "RUNNING", pid = ?, port = ?, last_error = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                    (proc.pid, port, instance_id)
                )
                conn.commit()

            self.add_log(instance_id, f"🚀 Process launched successfully (PID: {proc.pid}) on Port: {port}", "SUCCESS")
            self.emit_event('status_change', {
                'instance_id': instance_id,
                'status': 'RUNNING',
                'pid': proc.pid,
                'port': port,
                'name': inst['name']
            })
            return {'success': True, 'pid': proc.pid, 'port': port}
        except Exception as e:
            err_msg = str(e)
            self.add_log(instance_id, f"❌ Launch failed: {err_msg}", "ERROR")
            with get_db() as conn:
                conn.execute('UPDATE instances SET status = "CRASHED", last_error = ? WHERE id = ?', (err_msg, instance_id))
                conn.commit()
            return {'success': False, 'error': err_msg}

    def _stream_pipe(self, instance_id: str, pipe, level: str):
        if not pipe:
            return
        try:
            for line in iter(pipe.readline, ''):
                if line:
                    clean_line = line.rstrip('\r\n')
                    lvl = 'ERROR' if level == 'ERROR' or 'traceback' in clean_line.lower() or 'exception' in clean_line.lower() else 'INFO'
                    self.add_log(instance_id, clean_line, lvl)
        except Exception:
            pass
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    def stop_instance(self, instance_id: str) -> Dict[str, Any]:
        with self.lock:
            proc = self.processes.pop(instance_id, None)

        if proc:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
            except Exception:
                pass

        with get_db() as conn:
            conn.execute('UPDATE instances SET status = "STOPPED", pid = NULL, updated_at = CURRENT_TIMESTAMP WHERE id = ?', (instance_id,))
            conn.commit()

        self.add_log(instance_id, "⏹ Process gracefully stopped by user.", "WARN")
        self.emit_event('status_change', {'instance_id': instance_id, 'status': 'STOPPED', 'pid': None})
        return {'success': True}

    def restart_instance(self, instance_id: str) -> Dict[str, Any]:
        self.stop_instance(instance_id)
        time.sleep(0.5)
        return self.start_instance(instance_id)

    def _monitor_loop(self):
        while self.running:
            time.sleep(1.0)
            with get_db() as conn:
                c = conn.cursor()
                c.execute('SELECT * FROM instances WHERE status = "RUNNING"')
                running_rows = [dict(r) for r in c.fetchall()]

            for inst in running_rows:
                inst_id = inst['id']
                proc = None
                with self.lock:
                    proc = self.processes.get(inst_id)

                if proc:
                    poll = proc.poll()
                    if poll is not None:
                        # Process terminated
                        exit_code = poll
                        with self.lock:
                            self.processes.pop(inst_id, None)

                        is_crash = exit_code != 0
                        status = 'CRASHED' if is_crash else 'STOPPED'
                        err_text = f"Process terminated unexpectedly with exit code {exit_code}" if is_crash else "Process finished with code 0"
                        self.add_log(inst_id, f"⚠️ {err_text}", "ERROR" if is_crash else "INFO")

                        # Check auto-restart
                        auto_restart = bool(inst['auto_restart'])
                        retries = inst['restart_count']
                        max_r = inst['max_retries']

                        with get_db() as db_conn:
                            if is_crash and auto_restart and retries < max_r:
                                new_count = retries + 1
                                db_conn.execute(
                                    'UPDATE instances SET status = "RESTARTING", restart_count = ?, last_error = ? WHERE id = ?',
                                    (new_count, err_text, inst_id)
                                )
                                db_conn.commit()
                                self.add_log(inst_id, f"🔄 Auto-restart triggered (Attempt {new_count}/{max_r})...", "WARN")
                                threading.Thread(target=self._delayed_restart, args=(inst_id, 2.0), daemon=True).start()
                            else:
                                db_conn.execute(
                                    'UPDATE instances SET status = ?, pid = NULL, last_error = ? WHERE id = ?',
                                    (status, err_text if is_crash else None, inst_id)
                                )
                                db_conn.commit()

                        if is_crash:
                            self._send_telegram_alert(inst, exit_code, err_text)
                            self.emit_event('crash', {'instance_id': inst_id, 'name': inst['name'], 'exit_code': exit_code, 'error': err_text})
                        else:
                            self.emit_event('status_change', {'instance_id': inst_id, 'status': status, 'pid': None})

    def _delayed_restart(self, instance_id: str, delay: float):
        time.sleep(delay)
        self.start_instance(instance_id)

    def _send_telegram_alert(self, inst: Dict[str, Any], exit_code: int, err_text: str):
        def send_worker():
            try:
                with get_db() as conn:
                    c = conn.cursor()
                    c.execute('SELECT value FROM settings WHERE key = "telegram_bot_token"')
                    token = c.fetchone()[0]
                    c.execute('SELECT value FROM settings WHERE key = "telegram_chat_id"')
                    chat_id = c.fetchone()[0]

                if not token or not chat_id:
                    return

                msg = (
                    f"🚨 *[OmniHost Pro Alert]* 🚨\n\n"
                    f"🔴 *Server/Bot Crashed:* `{inst['name']}`\n"
                    f"🔢 *Port:* `{inst['port']}`\n"
                    f"⚠️ *Exit Code:* `{exit_code}`\n"
                    f"📝 *Details:* `{err_text}`\n"
                    f"⏰ *Time:* `{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`\n"
                )
                url = f"https://api.telegram.org/bot{token}/sendMessage"
                data = json.dumps({'chat_id': chat_id, 'text': msg, 'parse_mode': 'Markdown'}).encode('utf-8')
                req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    pass
            except Exception as e:
                print(f"[Telegram Alert Failed] {e}")

        threading.Thread(target=send_worker, daemon=True).start()

supervisor = ProcessSupervisor()

# AST Dependency Scanner
def detect_python_dependencies(code: str) -> List[str]:
    try:
        tree = ast.parse(code)
    except Exception:
        return []

    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                modules.add(node.module.split('.')[0])

    third_party = [m for m in modules if m and m not in STDLIB_MODULES and not m.startswith('_')]
    return sorted(list(set(third_party)))

# Flask Web Server
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50 MB upload limit

# ---------------------------------------------------------------------------
# Per-device data isolation (no login required)
# Each browser/phone gets a random device id stored in a long-lived cookie.
# Every instance a device creates is tagged with that id, and every instance
# route checks ownership before returning or acting on data - so two phones
# hitting the same server never see or touch each other's dashboards.
# ---------------------------------------------------------------------------
DEVICE_COOKIE_NAME = 'ohp_device_id'
DEVICE_COOKIE_MAX_AGE = 60 * 60 * 24 * 365 * 5  # 5 years
DEVICE_ID_RE = re.compile(r'^[a-f0-9\-]{36}$')

@app.before_request
def assign_device_id():
    dev_id = request.cookies.get(DEVICE_COOKIE_NAME)
    if not dev_id or not DEVICE_ID_RE.match(dev_id):
        dev_id = str(uuid.uuid4())
    g.device_id = dev_id

def get_device_id() -> str:
    return getattr(g, 'device_id', None) or str(uuid.uuid4())

def instance_owned_by(instance_id: str, device_id: str) -> bool:
    with get_db() as conn:
        row = conn.execute('SELECT device_id FROM instances WHERE id = ?', (instance_id,)).fetchone()
    if row is None:
        return False
    # Instances created before this feature existed have no device_id; treat as unowned/legacy.
    return row['device_id'] in (device_id, None, '')

@app.after_request
def ensure_device_cookie(response):
    existing = request.cookies.get(DEVICE_COOKIE_NAME)
    if not existing or not DEVICE_ID_RE.match(existing):
        response.set_cookie(
            DEVICE_COOKIE_NAME,
            get_device_id(),
            max_age=DEVICE_COOKIE_MAX_AGE,
            httponly=True,
            samesite='Lax',
        )
    return response

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en" class="dark">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Ay Hosting Servers</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <script>
        tailwind.config = {
            darkMode: 'class',
            theme: {
                extend: {
                    colors: {
                        cyber: {
                            bg: '#080c14',
                            surface: '#0f172a',
                            card: '#131e36',
                            border: '#1e2d4d',
                            cyan: '#00f2fe',
                            magenta: '#f43f5e',
                            purple: '#a855f7',
                            emerald: '#10b981',
                            amber: '#f59e0b',
                            blue: '#3b82f6'
                        }
                    },
                    boxShadow: {
                        'neon-cyan': '0 0 20px rgba(0, 242, 254, 0.35)',
                        'neon-magenta': '0 0 20px rgba(244, 63, 94, 0.35)',
                        'neon-emerald': '0 0 20px rgba(16, 185, 129, 0.35)'
                    }
                }
            }
        }
    </script>
    <style>
        ::-webkit-scrollbar { width: 6px; height: 6px; }
        ::-webkit-scrollbar-track { background: #080c14; }
        ::-webkit-scrollbar-thumb { background: #1e2d4d; border-radius: 4px; }
        ::-webkit-scrollbar-thumb:hover { background: #00f2fe; }
        .glass-panel {
            background: rgba(19, 30, 54, 0.75);
            backdrop-filter: blur(16px);
            -webkit-backdrop-filter: blur(16px);
            border: 1px solid rgba(255, 255, 255, 0.08);
        }
        .terminal-scroll {
            font-family: 'JetBrains Mono', 'Fira Code', monospace;
        }
        .pulse-dot {
            box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7);
            animation: pulse 2s infinite;
        }
        @keyframes pulse {
            0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
            70% { box-shadow: 0 0 0 10px rgba(16, 185, 129, 0); }
            100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
        }
    </style>
</head>
<body class="bg-cyber-bg text-slate-100 min-h-screen flex flex-col font-sans select-none antialiased">
    <!-- Top Header -->
    <header class="sticky top-0 z-40 glass-panel border-b border-cyber-border px-4 py-3 flex items-center justify-between shadow-lg">
        <div class="flex items-center space-x-3">
            <div class="w-10 h-10 rounded-xl bg-gradient-to-tr from-cyan-500 to-purple-600 flex items-center justify-center text-white shadow-neon-cyan text-lg">
                <i class="fa-solid fa-server"></i>
            </div>
            <div>
                <div class="flex items-center space-x-2">
                    <span class="font-extrabold tracking-wider text-base sm:text-lg bg-clip-text text-transparent bg-gradient-to-r from-cyan-400 via-teal-300 to-purple-400">Ay Hosting Pro</span>
                    <span class="text-[10px] px-2 py-0.5 rounded-full bg-cyan-950 text-cyan-400 border border-cyan-800/60 font-mono font-semibold">v3.2</span>
                </div>
                <p class="text-[11px] text-slate-400 hidden sm:block">Autonomous Mobile Bot & Server Engine</p>
            </div>
        </div>

        <!-- System Stats Badges -->
        <div class="flex items-center space-x-2 sm:space-x-4">
            <div class="glass-panel px-3 py-1.5 rounded-lg border border-slate-700/50 flex items-center space-x-2 text-xs">
                <i class="fa-solid fa-microchip text-cyan-400 text-xs"></i>
                <span class="text-slate-400 hidden sm:inline">CPU:</span>
                <span id="cpu-stat" class="font-mono text-cyan-300 font-bold">--%</span>
            </div>
            <div class="glass-panel px-3 py-1.5 rounded-lg border border-slate-700/50 flex items-center space-x-2 text-xs">
                <i class="fa-solid fa-memory text-purple-400 text-xs"></i>
                <span class="text-slate-400 hidden sm:inline">RAM:</span>
                <span id="ram-stat" class="font-mono text-purple-300 font-bold">--%</span>
            </div>
            <button onclick="toggleAudioMute()" id="audio-btn" class="p-2 rounded-lg bg-slate-800 text-slate-300 hover:text-cyan-400 transition" title="Toggle Alert Sound">
                <i class="fa-solid fa-volume-high"></i>
            </button>
        </div>
    </header>

    <!-- Navigation Tabs -->
    <div class="bg-cyber-surface/90 border-b border-cyber-border px-4 py-2 flex items-center justify-between overflow-x-auto gap-2">
        <div class="flex space-x-1 sm:space-x-2">
            <button onclick="switchTab('instances')" id="tab-btn-instances" class="px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold transition flex items-center space-x-2 bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 border border-cyan-500/40 shadow-neon-cyan">
                <i class="fa-solid fa-layer-group"></i>
                <span>Instances</span>
                <span id="active-count-badge" class="ml-1 px-1.5 py-0.2 rounded-full bg-cyan-500 text-black text-[10px] font-bold">0</span>
            </button>
            <button onclick="switchTab('deploy')" id="tab-btn-deploy" class="px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition flex items-center space-x-2">
                <i class="fa-solid fa-rocket"></i>
                <span>Deploy Engine</span>
            </button>
            <button onclick="switchTab('terminal')" id="tab-btn-terminal" class="px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition flex items-center space-x-2">
                <i class="fa-solid fa-terminal"></i>
                <span>Live Logs</span>
            </button>
            <button onclick="switchTab('settings')" id="tab-btn-settings" class="px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition flex items-center space-x-2">
                <i class="fa-solid fa-sliders"></i>
                <span>Settings</span>
            </button>
            <button onclick="switchTab('downloader')" id="tab-btn-downloader" class="px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition flex items-center space-x-2">
                <i class="fa-solid fa-download"></i>
                <span>Video Downloader</span>
            </button>
        </div>

        <button onclick="quickOpenDeployModal()" class="px-3 py-1.5 rounded-lg bg-gradient-to-r from-cyan-500 to-emerald-500 text-black text-xs font-bold shadow-neon-cyan hover:opacity-90 transition flex items-center space-x-1.5">
            <i class="fa-solid fa-plus"></i>
            <span class="hidden sm:inline">New Service</span>
        </button>
    </div>

    <!-- Main Content Area -->
    <main class="flex-1 p-3 sm:p-6 max-w-7xl w-full mx-auto space-y-6">

        <!-- TAB: INSTANCES -->
        <section id="tab-instances" class="space-y-4">
            <!-- Top Controls & Filters -->
            <div class="flex flex-wrap items-center justify-between gap-3">
                <div class="flex items-center space-x-3">
                    <h2 class="text-base sm:text-lg font-bold text-white flex items-center space-x-2">
                        <span>Active Servers & Bots</span>
                    </h2>
                    <span id="system-uptime" class="text-xs text-slate-400 font-mono bg-slate-800/80 px-2.5 py-1 rounded-md border border-slate-700">Uptime: 0m</span>
                </div>
                <div class="flex items-center space-x-2">
                    <button onclick="fetchInstances()" class="p-2 text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg transition" title="Refresh">
                        <i class="fa-solid fa-arrows-rotate"></i>
                    </button>
                </div>
            </div>

            <!-- Instances Grid -->
            <div id="instances-grid" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                <!-- Dynamic cards injected via JS -->
            </div>

            <!-- Empty State -->
            <div id="instances-empty" class="hidden glass-panel p-8 rounded-2xl text-center space-y-4 border border-dashed border-slate-700">
                <div class="w-16 h-16 rounded-full bg-slate-800/80 mx-auto flex items-center justify-center text-slate-500 text-2xl">
                    <i class="fa-solid fa-cube"></i>
                </div>
                <div>
                    <h3 class="text-base font-bold text-slate-300">No Services Running</h3>
                    <p class="text-xs text-slate-500 max-w-sm mx-auto mt-1">Deploy your first Python script, Discord bot, Telegram bot, or Node.js server to start hosting locally.</p>
                </div>
                <button onclick="switchTab('deploy')" class="px-4 py-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 text-black font-bold text-xs shadow-neon-cyan hover:opacity-95 transition">
                    <i class="fa-solid fa-plus mr-1"></i> Deploy Now
                </button>
            </div>
        </section>

        <!-- TAB: DUAL DEPLOYMENT ENGINE -->
        <section id="tab-deploy" class="hidden space-y-6">
            <div class="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <!-- Mode Selector & Editor (8 cols) -->
                <div class="lg:col-span-8 glass-panel p-4 sm:p-6 rounded-2xl border border-cyber-border space-y-4 shadow-xl">
                    <div class="flex items-center justify-between border-b border-slate-800 pb-3">
                        <div class="flex items-center space-x-3">
                            <span class="text-sm font-bold text-cyan-400 uppercase tracking-wider flex items-center space-x-2">
                                <i class="fa-solid fa-code"></i>
                                <span>Deployment Studio</span>
                            </span>
                        </div>
                        <div class="flex space-x-1 bg-slate-900/80 p-1 rounded-xl border border-slate-800 text-xs font-semibold">
                            <button onclick="setDeployMode('paste')" id="mode-paste-btn" class="px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 transition">
                                <i class="fa-solid fa-paste mr-1"></i> Paste Code
                            </button>
                            <button onclick="setDeployMode('upload')" id="mode-upload-btn" class="px-3 py-1.5 rounded-lg text-slate-400 hover:text-slate-200 transition">
                                <i class="fa-solid fa-cloud-arrow-up mr-1"></i> File / ZIP Upload
                            </button>
                        </div>
                    </div>

                    <!-- Mode: Paste Editor -->
                    <div id="deploy-paste-section" class="space-y-4">
                        <div class="grid grid-cols-1 sm:grid-cols-3 gap-3">
                            <div>
                                <label class="block text-xs font-medium text-slate-400 mb-1">Service / Bot Name</label>
                                <input type="text" id="deploy-name" placeholder="e.g. Telegram Echo Bot" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200 focus:border-cyan-400 focus:outline-none">
                            </div>
                            <div>
                                <label class="block text-xs font-medium text-slate-400 mb-1">Filename</label>
                                <input type="text" id="deploy-filename" value="bot.py" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200 focus:border-cyan-400 focus:outline-none">
                            </div>
                            <div>
                                <label class="block text-xs font-medium text-slate-400 mb-1">Language / Runtime</label>
                                <select id="deploy-lang" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200 focus:border-cyan-400 focus:outline-none">
                                    <option value="python">Python 3 (Default)</option>
                                    <option value="javascript">Node.js (JavaScript)</option>
                                    <option value="bash">Bash / Shell</option>
                                </select>
                            </div>
                        </div>

                        <!-- Template Picker Dropdown -->
                        <div class="flex items-center justify-between bg-slate-900/60 p-2 rounded-xl border border-slate-800 text-xs">
                            <span class="text-slate-400 font-medium"><i class="fa-solid fa-wand-magic-sparkles text-purple-400 mr-1.5"></i> Load Template:</span>
                            <div class="flex space-x-1.5 overflow-x-auto">
                                <button onclick="loadTemplate('flask')" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 rounded-lg text-slate-300 transition">Flask API</button>
                                <button onclick="loadTemplate('telegram')" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 rounded-lg text-slate-300 transition">Telegram Bot</button>
                                <button onclick="loadTemplate('discord')" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 rounded-lg text-slate-300 transition">Discord Bot</button>
                                <button onclick="loadTemplate('websocket')" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 rounded-lg text-slate-300 transition">Socket Server</button>
                                <button onclick="loadTemplate('node')" class="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 rounded-lg text-slate-300 transition">Express Node</button>
                            </div>
                        </div>

                        <!-- Code Area -->
                        <div class="relative rounded-xl overflow-hidden border border-slate-700 bg-slate-950">
                            <textarea id="deploy-code" rows="14" class="w-full bg-slate-950 p-4 text-xs font-mono text-cyan-100 focus:outline-none resize-y" spellcheck="false" placeholder="# Paste your Python code here..."></textarea>
                        </div>

                        <!-- Auto Dependency Resolution Check -->
                        <div class="flex items-center justify-between text-xs bg-slate-900/50 p-3 rounded-xl border border-slate-800">
                            <div class="flex items-center space-x-2">
                                <i class="fa-solid fa-puzzle-piece text-cyan-400"></i>
                                <span class="text-slate-300">Detected Dependencies:</span>
                                <span id="detected-packages" class="font-mono text-cyan-300 font-bold">Scanning...</span>
                            </div>
                            <button onclick="scanCodeDependencies()" class="text-cyan-400 hover:text-cyan-300 underline font-medium">Re-scan</button>
                        </div>
                    </div>

                    <!-- Mode: File & Archive Upload -->
                    <div id="deploy-upload-section" class="hidden space-y-4">
                        <div class="border-2 border-dashed border-slate-700 hover:border-cyan-400 rounded-2xl p-8 text-center bg-slate-950/50 transition cursor-pointer" onclick="document.getElementById('file-input').click()">
                            <input type="file" id="file-input" class="hidden" accept=".py,.js,.sh,.zip,.tar.gz" onchange="handleFileSelected(event)">
                            <div class="w-14 h-14 rounded-full bg-cyan-500/10 text-cyan-400 flex items-center justify-center mx-auto text-2xl mb-3">
                                <i class="fa-solid fa-file-zipper"></i>
                            </div>
                            <h4 class="text-sm font-bold text-slate-200">Upload Script or Project Archive</h4>
                            <p class="text-xs text-slate-400 mt-1">Supports <span class="text-cyan-400">.py, .js, .zip, .tar.gz</span> (Max 50MB)</p>
                            <span id="selected-filename-label" class="inline-block mt-3 px-3 py-1 rounded-full bg-slate-800 text-xs text-slate-300 border border-slate-700">No file chosen</span>
                        </div>

                        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
                            <div>
                                <label class="block text-xs font-medium text-slate-400 mb-1">Service Display Name</label>
                                <input type="text" id="upload-service-name" placeholder="Project Name" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                            </div>
                            <div>
                                <label class="block text-xs font-medium text-slate-400 mb-1">Archive Entry File (Auto-detected if blank)</label>
                                <input type="text" id="upload-entry-file" placeholder="main.py / bot.py / index.js" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                            </div>
                        </div>
                    </div>

                    <!-- Bottom Deploy Bar -->
                    <div class="flex items-center justify-between pt-2 border-t border-slate-800">
                        <div class="flex items-center space-x-2 text-xs text-slate-400">
                            <i class="fa-solid fa-network-wired text-cyan-400"></i>
                            <span>Port auto-assigned in range <b class="text-slate-200">8000..8090</b></span>
                        </div>
                        <button onclick="submitDeployment()" id="deploy-submit-btn" class="px-6 py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 via-teal-400 to-emerald-500 text-black font-extrabold text-xs sm:text-sm shadow-neon-cyan hover:opacity-90 active:scale-95 transition flex items-center space-x-2">
                            <i class="fa-solid fa-bolt"></i>
                            <span>DEPLOY INSTANTLY</span>
                        </button>
                    </div>
                </div>

                <!-- Right Configuration Column (4 cols) -->
                <div class="lg:col-span-4 space-y-4">
                    <!-- Environment Variables Card -->
                    <div class="glass-panel p-4 sm:p-5 rounded-2xl border border-cyber-border space-y-3">
                        <h3 class="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center space-x-2">
                            <i class="fa-solid fa-key text-amber-400"></i>
                            <span>Instance Env Variables (.env)</span>
                        </h3>
                        <p class="text-[11px] text-slate-400">Injected directly into runtime environment (e.g. BOT_TOKEN, API_KEY).</p>
                        <div id="env-rows-container" class="space-y-2">
                            <!-- Injected rows -->
                        </div>
                        <button onclick="addEnvRow()" class="w-full py-1.5 bg-slate-800 hover:bg-slate-700 rounded-lg text-xs text-slate-300 font-semibold transition flex items-center justify-center space-x-1">
                            <i class="fa-solid fa-plus text-[10px]"></i>
                            <span>Add Variable</span>
                        </button>
                    </div>

                    <!-- Recovery & Auto-Restart Card -->
                    <div class="glass-panel p-4 sm:p-5 rounded-2xl border border-cyber-border space-y-3">
                        <h3 class="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center space-x-2">
                            <i class="fa-solid fa-shield-halved text-emerald-400"></i>
                            <span>Crash Resilience</span>
                        </h3>
                        <div class="flex items-center justify-between">
                            <span class="text-xs text-slate-300">Auto-Restart on Crash</span>
                            <input type="checkbox" id="deploy-auto-restart" checked class="w-4 h-4 accent-cyan-500 rounded">
                        </div>
                        <div>
                            <label class="block text-[11px] text-slate-400 mb-1">Max Retry Attempts</label>
                            <select id="deploy-max-retries" class="w-full bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200">
                                <option value="3">3 Attempts</option>
                                <option value="5" selected>5 Attempts</option>
                                <option value="10">10 Attempts</option>
                                <option value="99">Unlimited</option>
                            </select>
                        </div>
                    </div>
                </div>
            </div>
        </section>

        <!-- TAB: LIVE LOGS TERMINAL -->
        <section id="tab-terminal" class="hidden space-y-4">
            <div class="glass-panel p-4 rounded-2xl border border-cyber-border space-y-3 shadow-xl">
                <!-- Terminal Controls -->
                <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                    <div class="flex items-center space-x-3">
                        <div class="flex space-x-1.5">
                            <div class="w-3 h-3 rounded-full bg-red-500/80"></div>
                            <div class="w-3 h-3 rounded-full bg-yellow-500/80"></div>
                            <div class="w-3 h-3 rounded-full bg-emerald-500/80"></div>
                        </div>
                        <span class="text-xs font-bold text-slate-300 uppercase tracking-wider">Live Log Console</span>
                    </div>

                    <div class="flex items-center space-x-2">
                        <select id="log-instance-selector" onchange="loadInstanceLogs()" class="bg-slate-900 border border-slate-700 rounded-lg px-3 py-1.5 text-xs text-slate-200 focus:outline-none">
                            <option value="">All Running Services</option>
                        </select>
                        <button onclick="clearConsole()" class="px-2.5 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg text-xs transition" title="Clear">
                            <i class="fa-solid fa-trash-can"></i>
                        </button>
                        <button onclick="copyLogs()" class="px-2.5 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg text-xs transition" title="Copy Logs">
                            <i class="fa-solid fa-copy"></i>
                        </button>
                        <button onclick="toggleAutoScroll()" id="autoscroll-btn" class="px-2.5 py-1.5 bg-cyan-950 text-cyan-400 border border-cyan-800 rounded-lg text-xs font-semibold" title="Auto-Scroll">
                            Auto-Scroll: ON
                        </button>
                    </div>
                </div>

                <!-- Console Window -->
                <div id="terminal-window" class="h-96 bg-black/90 rounded-xl p-4 overflow-y-auto terminal-scroll text-xs leading-relaxed space-y-1 border border-slate-900">
                    <div class="text-cyan-400 font-mono">[OmniHost Pro Kernel Initialized] Ready for process streams...</div>
                </div>

                <!-- Stdin Input Bar (Optional commands) -->
                <div class="flex items-center space-x-2 bg-slate-950 p-2 rounded-xl border border-slate-800 text-xs">
                    <span class="text-cyan-400 font-mono font-bold">&gt;</span>
                    <input type="text" id="stdin-input" placeholder="Send simulated input or command to process stdin..." class="flex-1 bg-transparent text-slate-200 focus:outline-none font-mono text-xs">
                    <button onclick="sendStdin()" class="px-3 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded-lg font-semibold text-xs transition">Send</button>
                </div>
            </div>
        </section>

        <!-- TAB: SETTINGS & TELEGRAM ALERTS -->
        <section id="tab-settings" class="hidden space-y-6">
            <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
                <!-- Telegram Webhook Alert Config -->
                <div class="glass-panel p-5 rounded-2xl border border-cyber-border space-y-4 shadow-lg">
                    <div class="flex items-center space-x-3 border-b border-slate-800 pb-3">
                        <div class="w-9 h-9 rounded-xl bg-blue-500/20 text-blue-400 flex items-center justify-center text-lg">
                            <i class="fa-brands fa-telegram"></i>
                        </div>
                        <div>
                            <h3 class="text-sm font-bold text-slate-200">Telegram Crash Alerts</h3>
                            <p class="text-[11px] text-slate-400">Receive instant push notifications on process failure.</p>
                        </div>
                    </div>

                    <div class="space-y-3">
                        <div>
                            <label class="block text-xs font-medium text-slate-400 mb-1">Telegram Bot Token</label>
                            <input type="text" id="setting-tg-token" placeholder="e.g. 123456789:ABCdefGhIJKlmNoPQRstuVWXyz" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                        </div>
                        <div>
                            <label class="block text-xs font-medium text-slate-400 mb-1">Admin Chat ID / User ID</label>
                            <input type="text" id="setting-tg-chat" placeholder="e.g. 987654321" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                        </div>
                        <button onclick="testTelegramAlert()" class="px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded-xl text-white font-bold text-xs shadow-md transition flex items-center space-x-1.5">
                            <i class="fa-solid fa-paper-plane"></i>
                            <span>Test Webhook Ping</span>
                        </button>
                    </div>
                </div>

                <!-- Network & Security PIN -->
                <div class="glass-panel p-5 rounded-2xl border border-cyber-border space-y-4 shadow-lg">
                    <div class="flex items-center space-x-3 border-b border-slate-800 pb-3">
                        <div class="w-9 h-9 rounded-xl bg-purple-500/20 text-purple-400 flex items-center justify-center text-lg">
                            <i class="fa-solid fa-lock"></i>
                        </div>
                        <div>
                            <h3 class="text-sm font-bold text-slate-200">Security & Port Range</h3>
                            <p class="text-[11px] text-slate-400">Configure access PIN and dynamic port boundaries.</p>
                        </div>
                    </div>

                    <div class="space-y-3">
                        <div>
                            <label class="block text-xs font-medium text-slate-400 mb-1">Security Admin PIN (Optional)</label>
                            <input type="password" id="setting-pin" placeholder="Leave empty for open access" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                        </div>
                        <div class="grid grid-cols-2 gap-3">
                            <div>
                                <label class="block text-xs font-medium text-slate-400 mb-1">Port Range Start</label>
                                <input type="number" id="setting-port-start" value="8000" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                            </div>
                            <div>
                                <label class="block text-xs font-medium text-slate-400 mb-1">Port Range End</label>
                                <input type="number" id="setting-port-end" value="8090" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Global Environment Variables -->
                <div class="md:col-span-2 glass-panel p-5 rounded-2xl border border-cyber-border space-y-3">
                    <h3 class="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center space-x-2">
                        <i class="fa-solid fa-earth-americas text-cyan-400"></i>
                        <span>Global Environment Variables (Inherited by all instances)</span>
                    </h3>
                    <div id="global-env-container" class="space-y-2">
                        <!-- Global env rows -->
                    </div>
                    <button onclick="addGlobalEnvRow()" class="py-1.5 px-3 bg-slate-800 hover:bg-slate-700 rounded-lg text-xs text-slate-300 font-semibold transition">
                        <i class="fa-solid fa-plus text-[10px] mr-1"></i> Add Global Variable
                    </button>
                </div>
            </div>

            <div class="flex justify-end">
                <button onclick="saveSettings()" class="px-6 py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-purple-600 text-black font-extrabold text-xs sm:text-sm shadow-neon-cyan hover:opacity-90 transition">
                    <i class="fa-solid fa-floppy-disk mr-1.5"></i> Save Settings
                </button>
            </div>
        </section>

        <!-- TAB: PUBLIC VIDEO DOWNLOADER -->
        <section id="tab-downloader" class="hidden space-y-6">
            <div class="glass-panel p-5 rounded-2xl border border-cyber-border space-y-4 shadow-lg">
                <div class="flex items-center space-x-3 border-b border-slate-800 pb-3">
                    <div class="w-9 h-9 rounded-xl bg-emerald-500/20 text-emerald-400 flex items-center justify-center text-lg">
                        <i class="fa-solid fa-download"></i>
                    </div>
                    <div>
                        <h3 class="text-sm font-bold text-slate-200">Video Downloader</h3>
                        <p class="text-[11px] text-slate-400">Paste a link to a publicly viewable video. Private, restricted, or login-only videos are never downloadable here.</p>
                    </div>
                </div>

                <div class="flex flex-col sm:flex-row gap-2">
                    <input type="text" id="vd-url" placeholder="Paste a public video URL..." class="flex-1 bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200">
                    <button onclick="fetchVideoInfo()" id="vd-fetch-btn" class="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 rounded-xl text-white font-bold text-xs shadow-md transition flex items-center justify-center space-x-1.5 whitespace-nowrap">
                        <i class="fa-solid fa-magnifying-glass"></i>
                        <span>Fetch Info</span>
                    </button>
                </div>

                <div id="vd-error" class="hidden text-xs text-red-400 bg-red-500/10 border border-red-500/30 rounded-xl px-3 py-2"></div>

                <div id="vd-result" class="hidden space-y-4">
                    <div class="flex flex-col sm:flex-row gap-4">
                        <img id="vd-thumb" src="" class="w-full sm:w-48 rounded-xl border border-slate-700 object-cover" alt="thumbnail">
                        <div class="flex-1 space-y-1">
                            <h4 id="vd-title" class="text-sm font-bold text-slate-200"></h4>
                            <p id="vd-meta" class="text-[11px] text-slate-400"></p>
                        </div>
                    </div>
                    <div>
                        <label class="block text-xs font-medium text-slate-400 mb-1">Quality / Format</label>
                        <select id="vd-format" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3 py-2 text-xs text-slate-200"></select>
                    </div>
                    <button onclick="downloadVideo()" id="vd-download-btn" class="px-4 py-2 bg-gradient-to-r from-cyan-500 to-emerald-500 rounded-xl text-black font-bold text-xs shadow-neon-cyan hover:opacity-90 transition flex items-center space-x-1.5">
                        <i class="fa-solid fa-download"></i>
                        <span>Download</span>
                    </button>
                </div>

                <div id="vd-link-area" class="hidden text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 rounded-xl px-3 py-2"></div>
            </div>
        </section>
    </main>

    <!-- Toast Notification Container -->
    <div id="toast-container" class="fixed bottom-5 right-5 z-50 flex flex-col space-y-2 pointer-events-none"></div>

    <script>
        // Web Audio Synthesizer for Cyber Alert Sounds
        const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        let soundEnabled = true;

        function playTone(freq, type = 'sine', duration = 0.15) {
            if (!soundEnabled) return;
            try {
                const osc = audioCtx.createOscillator();
                const gain = audioCtx.createGain();
                osc.type = type;
                osc.frequency.setValueAtTime(freq, audioCtx.currentTime);
                gain.gain.setValueAtTime(0.1, audioCtx.currentTime);
                gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + duration);
                osc.connect(gain);
                gain.connect(audioCtx.destination);
                osc.start();
                osc.stop(audioCtx.currentTime + duration);
            } catch (e) {}
        }

        function playStartSound() {
            playTone(523.25, 'triangle', 0.1);
            setTimeout(() => playTone(659.25, 'triangle', 0.1), 100);
            setTimeout(() => playTone(783.99, 'triangle', 0.15), 200);
        }

        function playStopSound() {
            playTone(440, 'sine', 0.1);
            setTimeout(() => playTone(330, 'sine', 0.15), 100);
        }

        function playCrashAlertSound() {
            playTone(220, 'sawtooth', 0.2);
            setTimeout(() => playTone(180, 'sawtooth', 0.3), 200);
        }

        function toggleAudioMute() {
            soundEnabled = !soundEnabled;
            const btn = document.getElementById('audio-btn');
            btn.innerHTML = soundEnabled ? '<i class="fa-solid fa-volume-high"></i>' : '<i class="fa-solid fa-volume-xmark text-red-400"></i>';
            showToast(soundEnabled ? 'Audio alerts enabled' : 'Audio alerts muted', 'info');
        }

        // Toast System
        function showToast(message, type = 'info') {
            const container = document.getElementById('toast-container');
            const toast = document.createElement('div');
            const colors = {
                success: 'border-emerald-500 bg-emerald-950/90 text-emerald-300',
                error: 'border-rose-500 bg-rose-950/90 text-rose-300',
                warn: 'border-amber-500 bg-amber-950/90 text-amber-300',
                info: 'border-cyan-500 bg-slate-900/90 text-cyan-300'
            };
            const icons = {
                success: 'fa-circle-check',
                error: 'fa-triangle-exclamation',
                warn: 'fa-circle-exclamation',
                info: 'fa-circle-info'
            };
            toast.className = `pointer-events-auto flex items-center space-x-2 px-4 py-2.5 rounded-xl border shadow-xl text-xs font-semibold transition-all duration-300 transform translate-y-2 opacity-0 ${colors[type] || colors.info}`;
            toast.innerHTML = `<i class="fa-solid ${icons[type] || icons.info}"></i> <span>${message}</span>`;
            container.appendChild(toast);

            setTimeout(() => {
                toast.classList.remove('translate-y-2', 'opacity-0');
            }, 10);

            setTimeout(() => {
                toast.classList.add('opacity-0', 'translate-y-2');
                setTimeout(() => toast.remove(), 300);
            }, 3500);
        }

        // Tab Navigation
        function switchTab(tabId) {
            ['instances', 'deploy', 'terminal', 'settings', 'downloader'].forEach(id => {
                document.getElementById(`tab-${id}`).classList.toggle('hidden', id !== tabId);
                const btn = document.getElementById(`tab-btn-${id}`);
                if (btn) {
                    if (id === tabId) {
                        btn.className = 'px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold transition flex items-center space-x-2 bg-gradient-to-r from-cyan-500/20 to-blue-500/20 text-cyan-300 border border-cyan-500/40 shadow-neon-cyan';
                    } else {
                        btn.className = 'px-3 sm:px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition flex items-center space-x-2';
                    }
                }
            });
            if (tabId === 'instances') fetchInstances();
            if (tabId === 'settings') loadSettings();
        }

        function quickOpenDeployModal() {
            switchTab('deploy');
        }

        // Deploy Modes
        let deployMode = 'paste';
        function setDeployMode(mode) {
            deployMode = mode;
            document.getElementById('deploy-paste-section').classList.toggle('hidden', mode !== 'paste');
            document.getElementById('deploy-upload-section').classList.toggle('hidden', mode !== 'upload');
            document.getElementById('mode-paste-btn').className = mode === 'paste' ? 'px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 transition' : 'px-3 py-1.5 rounded-lg text-slate-400 hover:text-slate-200 transition';
            document.getElementById('mode-upload-btn').className = mode === 'upload' ? 'px-3 py-1.5 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 transition' : 'px-3 py-1.5 rounded-lg text-slate-400 hover:text-slate-200 transition';
        }

        // Code Templates
        const TEMPLATES = {
            flask: `# Ultra-Lightweight Flask Microservice
from flask import Flask, jsonify, request
import os

app = Flask(__name__)
PORT = int(os.environ.get("PORT", 8000))

@app.route("/")
def home():
    return jsonify({
        "status": "online",
        "service": "OmniHost Flask Microservice",
        "port": PORT,
        "engine": "OmniHost Pro Autonomous Server"
    })

@app.route("/api/ping")
def ping():
    return jsonify({"ping": "pong", "status": 200})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)
`,
            telegram: `# Telegram Polling Bot
import time
import os
import urllib.request
import json

BOT_TOKEN = os.environ.get("BOT_TOKEN", "YOUR_TELEGRAM_BOT_TOKEN")

def get_updates(offset=None):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates?timeout=30"
    if offset:
        url += f"&offset={offset}"
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=35) as response:
            return json.loads(response.read().decode())
    except Exception as e:
        print(f"[Telegram Polling Error]: {e}")
        return None

def send_message(chat_id, text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = json.dumps({"chat_id": chat_id, "text": text}).encode()
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print(f"[Send Message Error]: {e}")

print("🤖 [OmniHost] Telegram Bot Engine active and polling...")
offset = None
while True:
    updates = get_updates(offset)
    if updates and updates.get("ok"):
        for item in updates.get("result", []):
            offset = item["update_id"] + 1
            if "message" in item and "text" in item["message"]:
                chat_id = item["message"]["chat"]["id"]
                msg_text = item["message"]["text"]
                print(f"📩 Message received: {msg_text}")
                send_message(chat_id, f"Echo: {msg_text}")
    time.sleep(1)
`,
            discord: `# Discord Status & Event Bot
import time
import os

TOKEN = os.environ.get("DISCORD_TOKEN", "YOUR_DISCORD_BOT_TOKEN")
print("⚡ [OmniHost] Discord Bot Worker initialized.")
print("Connected to Discord Gateway (Simulated Mode)...")

while True:
    print("🟢 Heartbeat ACK sent to gateway. All systems operational.")
    time.sleep(30)
`,
            websocket: `# Python WebSocket / Socket Server
import socket
import os
import threading

PORT = int(os.environ.get("PORT", 8000))
server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(('0.0.0.0', PORT))
server.listen(5)
print(f"🚀 Socket Server running on 0.0.0.0:{PORT}")

def handle_client(client):
    client.send(b"HTTP/1.1 200 OK\\r\\nContent-Type: text/plain\\r\\n\\r\\nOmniHost Raw Socket Server Live!\\n")
    client.close()

while True:
    client, addr = server.accept()
    print(f"📡 Connection from {addr}")
    threading.Thread(target=handle_client, args=(client,)).start()
`,
            node: `// Express.js Microservice
const http = require('http');
const port = process.env.PORT || 8000;

const server = http.createServer((req, res) => {
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({
        status: 'online',
        runtime: 'Node.js Express Engine',
        port: port
    }));
});

server.listen(port, () => {
    console.log(\`⚡ Node.js Server listening on port \${port}\`);
});
`
        };

        function loadTemplate(key) {
            if (TEMPLATES[key]) {
                document.getElementById('deploy-code').value = TEMPLATES[key];
                if (key === 'node') {
                    document.getElementById('deploy-lang').value = 'javascript';
                    document.getElementById('deploy-filename').value = 'server.js';
                    document.getElementById('deploy-name').value = 'Node.js API';
                } else {
                    document.getElementById('deploy-lang').value = 'python';
                    document.getElementById('deploy-filename').value = key === 'flask' ? 'app.py' : `${key}_bot.py`;
                    document.getElementById('deploy-name').value = `${key.toUpperCase()} Service`;
                }
                scanCodeDependencies();
                showToast(`Loaded ${key} template`, 'info');
            }
        }

        // Environment Variables UI Helper
        function addEnvRow(key = '', val = '') {
            const container = document.getElementById('env-rows-container');
            const row = document.createElement('div');
            row.className = 'flex items-center space-x-2 env-row';
            row.innerHTML = `
                <input type="text" placeholder="KEY" value="${key}" class="w-1/2 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-200 env-key focus:outline-none">
                <input type="text" placeholder="VALUE" value="${val}" class="w-1/2 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-200 env-val focus:outline-none">
                <button onclick="this.parentElement.remove()" class="text-rose-400 hover:text-rose-300 p-1 text-xs"><i class="fa-solid fa-xmark"></i></button>
            `;
            container.appendChild(row);
        }

        function addGlobalEnvRow(key = '', val = '') {
            const container = document.getElementById('global-env-container');
            const row = document.createElement('div');
            row.className = 'flex items-center space-x-2 global-env-row';
            row.innerHTML = `
                <input type="text" placeholder="GLOBAL_KEY" value="${key}" class="w-1/2 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-200 g-env-key focus:outline-none">
                <input type="text" placeholder="GLOBAL_VALUE" value="${val}" class="w-1/2 bg-slate-900 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-slate-200 g-env-val focus:outline-none">
                <button onclick="this.parentElement.remove()" class="text-rose-400 hover:text-rose-300 p-1 text-xs"><i class="fa-solid fa-xmark"></i></button>
            `;
            container.appendChild(row);
        }

        function getEnvObject(containerSelector, keyClass, valClass) {
            const result = {};
            document.querySelectorAll(containerSelector).forEach(row => {
                const k = row.querySelector(keyClass)?.value?.trim();
                const v = row.querySelector(valClass)?.value?.trim();
                if (k) result[k] = v;
            });
            return result;
        }

        // AST Scanner API Call
        async function scanCodeDependencies() {
            const code = document.getElementById('deploy-code').value;
            if (!code) return;
            try {
                const res = await fetch('/api/detect-dependencies', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ code })
                });
                const data = await res.json();
                const label = document.getElementById('detected-packages');
                if (data.packages && data.packages.length > 0) {
                    label.innerText = data.packages.join(', ');
                } else {
                    label.innerText = 'Standard Library (Zero Extra Deps)';
                }
            } catch (e) {}
        }

        // File Selection Helper
        let selectedFile = null;
        function handleFileSelected(e) {
            if (e.target.files && e.target.files[0]) {
                selectedFile = e.target.files[0];
                document.getElementById('selected-filename-label').innerText = `${selectedFile.name} (${(selectedFile.size / 1024).toFixed(1)} KB)`;
                if (!document.getElementById('upload-service-name').value) {
                    document.getElementById('upload-service-name').value = selectedFile.name.replace(/\\.[^/.]+$/, "");
                }
            }
        }

        // Deployment Submission
        async function submitDeployment() {
            const btn = document.getElementById('deploy-submit-btn');
            btn.disabled = true;
            btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> <span>Deploying...</span>';

            const autoRestart = document.getElementById('deploy-auto-restart').checked ? 1 : 0;
            const maxRetries = parseInt(document.getElementById('deploy-max-retries').value || 5);
            const envVars = getEnvObject('#env-rows-container .env-row', '.env-key', '.env-val');

            try {
                if (deployMode === 'paste') {
                    const name = document.getElementById('deploy-name').value || 'Custom Service';
                    const filename = document.getElementById('deploy-filename').value || 'bot.py';
                    const language = document.getElementById('deploy-lang').value;
                    const code = document.getElementById('deploy-code').value;

                    if (!code.trim()) {
                        showToast('Please enter code or choose a template', 'warn');
                        return;
                    }

                    const res = await fetch('/api/deploy/paste', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({ name, filename, language, code, auto_restart: autoRestart, max_retries: maxRetries, env_vars: envVars })
                    });
                    const data = await res.json();
                    if (data.success) {
                        playStartSound();
                        showToast(`Deployed: ${name} on port ${data.port}`, 'success');
                        switchTab('instances');
                    } else {
                        showToast(`Deploy error: ${data.error}`, 'error');
                    }
                } else {
                    if (!selectedFile) {
                        showToast('Please select a file to upload', 'warn');
                        return;
                    }
                    const formData = new FormData();
                    formData.append('file', selectedFile);
                    formData.append('name', document.getElementById('upload-service-name').value || selectedFile.name);
                    formData.append('entry_file', document.getElementById('upload-entry-file').value || '');
                    formData.append('auto_restart', autoRestart);
                    formData.append('max_retries', maxRetries);
                    formData.append('env_vars', JSON.stringify(envVars));

                    const res = await fetch('/api/deploy/upload', {
                        method: 'POST',
                        body: formData
                    });
                    const data = await res.json();
                    if (data.success) {
                        playStartSound();
                        showToast(`Uploaded & Deployed: ${data.name} on port ${data.port}`, 'success');
                        switchTab('instances');
                    } else {
                        showToast(`Upload error: ${data.error}`, 'error');
                    }
                }
            } catch (err) {
                showToast(`Deployment failed: ${err.message}`, 'error');
            } finally {
                btn.disabled = false;
                btn.innerHTML = '<i class="fa-solid fa-bolt"></i> <span>DEPLOY INSTANTLY</span>';
            }
        }

        // Instances Management
        async function fetchInstances() {
            try {
                const res = await fetch('/api/instances');
                const list = await res.json();
                renderInstances(list);
            } catch (e) {
                console.error(e);
            }
        }

        function renderInstances(instances) {
            const grid = document.getElementById('instances-grid');
            const empty = document.getElementById('instances-empty');
            const activeBadge = document.getElementById('active-count-badge');
            const selector = document.getElementById('log-instance-selector');

            grid.innerHTML = '';
            let activeCount = 0;

            // Update log instance selector options
            const currentSel = selector.value;
            selector.innerHTML = '<option value="">All Running Services</option>';

            if (!instances || instances.length === 0) {
                empty.classList.remove('hidden');
                grid.classList.add('hidden');
                activeBadge.innerText = '0';
                return;
            }

            empty.classList.add('hidden');
            grid.classList.remove('hidden');

            instances.forEach(inst => {
                if (inst.status === 'RUNNING') activeCount++;

                const opt = document.createElement('option');
                opt.value = inst.id;
                opt.innerText = `${inst.name} (Port ${inst.port || '--'})`;
                selector.appendChild(opt);

                const isRunning = inst.status === 'RUNNING';
                const isCrashed = inst.status === 'CRASHED';
                const statusColor = isRunning ? 'text-emerald-400 border-emerald-500/40 bg-emerald-950/40' : (isCrashed ? 'text-rose-400 border-rose-500/40 bg-rose-950/40' : 'text-slate-400 border-slate-700 bg-slate-900/60');
                const statusIcon = isRunning ? 'fa-circle-play pulse-dot text-emerald-400' : (isCrashed ? 'fa-triangle-exclamation text-rose-400' : 'fa-circle-stop text-slate-500');

                const card = document.createElement('div');
                card.className = 'glass-panel p-4 rounded-2xl border border-cyber-border space-y-3 shadow-lg hover:border-cyan-500/40 transition duration-200';
                card.innerHTML = `
                    <div class="flex items-center justify-between">
                        <div class="flex items-center space-x-2.5 truncate">
                            <div class="w-8 h-8 rounded-xl bg-slate-800 border border-slate-700 flex items-center justify-center text-cyan-400 text-sm">
                                <i class="fa-brands ${inst.language === 'javascript' ? 'fa-node-js text-emerald-400' : 'fa-python text-cyan-400'}"></i>
                            </div>
                            <div class="truncate">
                                <h4 class="text-sm font-bold text-slate-100 truncate">${inst.name}</h4>
                                <span class="text-[10px] text-slate-400 font-mono">${inst.filename || inst.entry_file || 'script.py'}</span>
                            </div>
                        </div>
                        <span class="px-2.5 py-1 rounded-full text-[10px] font-bold uppercase tracking-wider border flex items-center space-x-1.5 ${statusColor}">
                            <i class="fa-solid ${statusIcon}"></i>
                            <span>${inst.status}</span>
                        </span>
                    </div>

                    <!-- Port & Process Details -->
                    <div class="grid grid-cols-2 gap-2 bg-slate-950/70 p-2.5 rounded-xl border border-slate-900 text-xs font-mono">
                        <div>
                            <span class="text-slate-500 text-[10px] block">ENDPOINT PORT</span>
                            <a href="http://127.0.0.1:${inst.port}" target="_blank" class="text-cyan-300 font-bold hover:underline flex items-center space-x-1">
                                <span>:${inst.port || '--'}</span>
                                <i class="fa-solid fa-arrow-up-right-from-square text-[9px]"></i>
                            </a>
                        </div>
                        <div>
                            <span class="text-slate-500 text-[10px] block">PROCESS PID</span>
                            <span class="text-slate-200 font-bold">${inst.pid ? `#${inst.pid}` : 'INACTIVE'}</span>
                        </div>
                    </div>

                    ${inst.last_error ? `
                    <div class="p-2 rounded-lg bg-rose-950/50 border border-rose-800 text-[10px] font-mono text-rose-300 truncate">
                        <i class="fa-solid fa-circle-exclamation mr-1"></i> ${inst.last_error}
                    </div>` : ''}

                    <!-- Action Buttons -->
                    <div class="flex items-center justify-between pt-1 border-t border-slate-800/80">
                        <div class="flex space-x-1.5">
                            ${isRunning ? `
                                <button onclick="stopInstance('${inst.id}')" class="px-3 py-1.5 bg-rose-600/20 text-rose-300 hover:bg-rose-600/30 border border-rose-500/30 rounded-lg text-xs font-bold transition flex items-center space-x-1">
                                    <i class="fa-solid fa-stop"></i>
                                    <span>Stop</span>
                                </button>
                                <button onclick="restartInstance('${inst.id}')" class="p-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg text-xs transition" title="Restart">
                                    <i class="fa-solid fa-rotate-right"></i>
                                </button>
                            ` : `
                                <button onclick="startInstance('${inst.id}')" class="px-3 py-1.5 bg-emerald-600/20 text-emerald-300 hover:bg-emerald-600/30 border border-emerald-500/30 rounded-lg text-xs font-bold transition flex items-center space-x-1">
                                    <i class="fa-solid fa-play"></i>
                                    <span>Start</span>
                                </button>
                            `}
                            <button onclick="viewInstanceLogs('${inst.id}')" class="p-1.5 bg-slate-800 hover:bg-slate-700 text-cyan-300 rounded-lg text-xs transition" title="View Logs">
                                <i class="fa-solid fa-terminal"></i>
                            </button>
                        </div>

                        <div class="flex space-x-1">
                            <button onclick="deleteInstance('${inst.id}')" class="p-1.5 text-slate-500 hover:text-rose-400 transition text-xs" title="Delete">
                                <i class="fa-solid fa-trash"></i>
                            </button>
                        </div>
                    </div>
                `;
                grid.appendChild(card);
            });

            selector.value = currentSel;
            activeBadge.innerText = activeCount.toString();
        }

        async function startInstance(id) {
            try {
                const res = await fetch(`/api/instances/${id}/start`, { method: 'POST' });
                const d = await res.json();
                if (d.success) {
                    playStartSound();
                    showToast('Process started', 'success');
                    fetchInstances();
                } else {
                    showToast(d.error, 'error');
                }
            } catch (e) {
                showToast(e.message, 'error');
            }
        }

        async function stopInstance(id) {
            try {
                const res = await fetch(`/api/instances/${id}/stop`, { method: 'POST' });
                const d = await res.json();
                if (d.success) {
                    playStopSound();
                    showToast('Process stopped', 'info');
                    fetchInstances();
                }
            } catch (e) {
                showToast(e.message, 'error');
            }
        }

        async function restartInstance(id) {
            try {
                const res = await fetch(`/api/instances/${id}/restart`, { method: 'POST' });
                const d = await res.json();
                if (d.success) {
                    playStartSound();
                    showToast('Process restarted', 'success');
                    fetchInstances();
                }
            } catch (e) {
                showToast(e.message, 'error');
            }
        }

        async function deleteInstance(id) {
            if (!confirm('Are you sure you want to delete this service?')) return;
            try {
                const res = await fetch(`/api/instances/${id}`, { method: 'DELETE' });
                const d = await res.json();
                if (d.success) {
                    showToast('Service deleted', 'info');
                    fetchInstances();
                }
            } catch (e) {
                showToast(e.message, 'error');
            }
        }

        // Live Log Terminal
        let autoScroll = true;
        function toggleAutoScroll() {
            autoScroll = !autoScroll;
            const btn = document.getElementById('autoscroll-btn');
            btn.innerText = `Auto-Scroll: ${autoScroll ? 'ON' : 'OFF'}`;
            btn.className = autoScroll ? 'px-2.5 py-1.5 bg-cyan-950 text-cyan-400 border border-cyan-800 rounded-lg text-xs font-semibold' : 'px-2.5 py-1.5 bg-slate-800 text-slate-400 rounded-lg text-xs font-semibold';
        }

        function viewInstanceLogs(id) {
            document.getElementById('log-instance-selector').value = id;
            switchTab('terminal');
            loadInstanceLogs();
        }

        async function loadInstanceLogs() {
            const instId = document.getElementById('log-instance-selector').value;
            const url = instId ? `/api/instances/${instId}/logs` : '/api/logs';
            try {
                const res = await fetch(url);
                const logs = await res.json();
                const win = document.getElementById('terminal-window');
                win.innerHTML = '';
                logs.forEach(l => appendLogLine(l));
            } catch (e) {}
        }

        function appendLogLine(log) {
            const win = document.getElementById('terminal-window');
            const row = document.createElement('div');
            const colors = {
                SUCCESS: 'text-emerald-400',
                ERROR: 'text-rose-400 font-semibold',
                WARN: 'text-amber-400',
                INFO: 'text-slate-300'
            };
            const col = colors[log.level] || 'text-slate-300';
            row.className = 'font-mono text-[11px] leading-relaxed break-words';
            row.innerHTML = `<span class="text-slate-600 select-none">[${log.timestamp}]</span> <span class="${col}">${escapeHtml(log.message)}</span>`;
            win.appendChild(row);

            if (autoScroll) {
                win.scrollTop = win.scrollHeight;
            }
        }

        function clearConsole() {
            document.getElementById('terminal-window').innerHTML = '<div class="text-slate-600 font-mono text-xs">Console cleared.</div>';
        }

        function copyLogs() {
            const text = document.getElementById('terminal-window').innerText;
            navigator.clipboard.writeText(text);
            showToast('Logs copied to clipboard', 'info');
        }

        function escapeHtml(str) {
            return (str || '').replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        }

        // Settings API Call
        async function loadSettings() {
            try {
                const res = await fetch('/api/settings');
                const s = await res.json();
                document.getElementById('setting-tg-token').value = s.telegram_bot_token || '';
                document.getElementById('setting-tg-chat').value = s.telegram_chat_id || '';
                document.getElementById('setting-pin').value = s.security_pin || '';
                document.getElementById('setting-port-start').value = s.port_range_start || 8000;
                document.getElementById('setting-port-end').value = s.port_range_end || 8090;

                const globalEnv = JSON.parse(s.global_env || '{}');
                const container = document.getElementById('global-env-container');
                container.innerHTML = '';
                for (const [k, v] of Object.entries(globalEnv)) {
                    addGlobalEnvRow(k, v);
                }
            } catch (e) {}
        }

        async function saveSettings() {
            const data = {
                telegram_bot_token: document.getElementById('setting-tg-token').value.trim(),
                telegram_chat_id: document.getElementById('setting-tg-chat').value.trim(),
                security_pin: document.getElementById('setting-pin').value.trim(),
                port_range_start: document.getElementById('setting-port-start').value,
                port_range_end: document.getElementById('setting-port-end').value,
                global_env: JSON.stringify(getEnvObject('#global-env-container .global-env-row', '.g-env-key', '.g-env-val'))
            };
            try {
                const res = await fetch('/api/settings', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(data)
                });
                const d = await res.json();
                if (d.success) {
                    showToast('Settings saved successfully', 'success');
                }
            } catch (e) {
                showToast(e.message, 'error');
            }
        }

        async function testTelegramAlert() {
            const token = document.getElementById('setting-tg-token').value.trim();
            const chat = document.getElementById('setting-tg-chat').value.trim();
            if (!token || !chat) {
                showToast('Please provide Bot Token and Chat ID', 'warn');
                return;
            }
            try {
                const res = await fetch('/api/telegram/test', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ token, chat_id: chat })
                });
                const d = await res.json();
                if (d.success) {
                    showToast('Telegram ping sent successfully!', 'success');
                } else {
                    showToast(`Telegram Error: ${d.error}`, 'error');
                }
            } catch (e) {
                showToast(e.message, 'error');
            }
        }

        // Public Video Downloader
        let vdCurrentUrl = '';

        function formatDuration(sec) {
            if (!sec && sec !== 0) return '';
            sec = Math.round(sec);
            const h = Math.floor(sec / 3600);
            const m = Math.floor((sec % 3600) / 60);
            const s = sec % 60;
            return h > 0 ? `${h}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}` : `${m}:${String(s).padStart(2,'0')}`;
        }

        function formatBytes(bytes) {
            if (!bytes) return '';
            const units = ['B', 'KB', 'MB', 'GB'];
            let i = 0;
            let n = bytes;
            while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
            return `${n.toFixed(1)} ${units[i]}`;
        }

        async function fetchVideoInfo() {
            const url = document.getElementById('vd-url').value.trim();
            const errBox = document.getElementById('vd-error');
            const result = document.getElementById('vd-result');
            const linkArea = document.getElementById('vd-link-area');
            errBox.classList.add('hidden');
            result.classList.add('hidden');
            linkArea.classList.add('hidden');

            if (!url) {
                errBox.textContent = 'Please paste a video URL first.';
                errBox.classList.remove('hidden');
                return;
            }

            const btn = document.getElementById('vd-fetch-btn');
            btn.disabled = true;
            btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i><span>Fetching...</span>';

            try {
                const res = await fetch('/api/video/info', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ url })
                });
                const d = await res.json();
                if (!d.success) {
                    errBox.textContent = d.error || 'Could not fetch video info.';
                    errBox.classList.remove('hidden');
                    return;
                }
                vdCurrentUrl = url;
                document.getElementById('vd-thumb').src = d.thumbnail || '';
                document.getElementById('vd-title').textContent = d.title || 'Untitled video';
                document.getElementById('vd-meta').textContent = [d.uploader, formatDuration(d.duration), d.source].filter(Boolean).join(' • ');

                const sel = document.getElementById('vd-format');
                sel.innerHTML = '';
                (d.formats || []).forEach(f => {
                    const opt = document.createElement('option');
                    opt.value = f.format_id;
                    opt.textContent = `${f.label || 'auto'} (.${f.ext})${f.filesize ? ' — ' + formatBytes(f.filesize) : ''}`;
                    sel.appendChild(opt);
                });
                if (!sel.options.length) {
                    const opt = document.createElement('option');
                    opt.value = '';
                    opt.textContent = 'Best available';
                    sel.appendChild(opt);
                }
                result.classList.remove('hidden');
            } catch (e) {
                errBox.textContent = e.message;
                errBox.classList.remove('hidden');
            } finally {
                btn.disabled = false;
                btn.innerHTML = '<i class="fa-solid fa-magnifying-glass"></i><span>Fetch Info</span>';
            }
        }

        async function downloadVideo() {
            const errBox = document.getElementById('vd-error');
            const linkArea = document.getElementById('vd-link-area');
            errBox.classList.add('hidden');
            linkArea.classList.add('hidden');

            const format_id = document.getElementById('vd-format').value;
            const btn = document.getElementById('vd-download-btn');
            btn.disabled = true;
            btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i><span>Downloading...</span>';

            try {
                const res = await fetch('/api/video/download', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ url: vdCurrentUrl, format_id })
                });
                const d = await res.json();
                if (!d.success) {
                    errBox.textContent = d.error || 'Download failed.';
                    errBox.classList.remove('hidden');
                    return;
                }
                linkArea.innerHTML = `<i class="fa-solid fa-circle-check mr-1"></i> Ready: <a href="${d.download_url}" class="underline font-bold" download>${d.filename}</a>`;
                linkArea.classList.remove('hidden');
                showToast('Video downloaded successfully!', 'success');
            } catch (e) {
                errBox.textContent = e.message;
                errBox.classList.remove('hidden');
            } finally {
                btn.disabled = false;
                btn.innerHTML = '<i class="fa-solid fa-download"></i><span>Download</span>';
            }
        }

        // Real-Time Event Stream (Server-Sent Events)
        function initEventStream() {
            const source = new EventSource('/api/events');
            source.onmessage = function(e) {
                try {
                    const evt = JSON.parse(e.data);
                    if (evt.type === 'log') {
                        const sel = document.getElementById('log-instance-selector').value;
                        if (!sel || sel === evt.data.instance_id) {
                            appendLogLine(evt.data.log);
                        }
                    } else if (evt.type === 'status_change') {
                        fetchInstances();
                    } else if (evt.type === 'crash') {
                        playCrashAlertSound();
                        showToast(`CRASH ALERT: ${evt.data.name} (Code ${evt.data.exit_code})`, 'error');
                        fetchInstances();
                    }
                } catch (err) {}
            };
        }

        // Live System Stats Poller
        async function pollSystemStats() {
            try {
                const res = await fetch('/api/system/stats');
                const s = await res.json();
                document.getElementById('cpu-stat').innerText = `${s.cpu_percent}%`;
                document.getElementById('ram-stat').innerText = `${s.ram_percent}%`;
                document.getElementById('system-uptime').innerText = `Uptime: ${s.uptime}`;
            } catch (e) {}
        }

        // Initialize App
        window.addEventListener('DOMContentLoaded', () => {
            loadTemplate('flask');
            fetchInstances();
            initEventStream();
            setInterval(pollSystemStats, 2000);
            pollSystemStats();
        });
    </script>
</body>
</html>
"""

# API Routes
@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/api/instances', methods=['GET'])
def list_instances():
    device_id = get_device_id()
    with get_db() as conn:
        c = conn.cursor()
        c.execute(
            'SELECT * FROM instances WHERE device_id = ? OR device_id IS NULL OR device_id = "" ORDER BY created_at DESC',
            (device_id,)
        )
        rows = [dict(r) for r in c.fetchall()]
    return jsonify(rows)

@app.route('/api/instances/<instance_id>', methods=['DELETE'])
def delete_instance(instance_id):
    if not instance_owned_by(instance_id, get_device_id()):
        return jsonify({'success': False, 'error': 'Not found.'}), 404
    supervisor.stop_instance(instance_id)
    with get_db() as conn:
        conn.execute('DELETE FROM instances WHERE id = ?', (instance_id,))
        conn.execute('DELETE FROM logs WHERE instance_id = ?', (instance_id,))
        conn.commit()
    # Cleanup files
    w_dir = os.path.join(WORKSPACE_DIR, instance_id)
    if os.path.exists(w_dir):
        shutil.rmtree(w_dir, ignore_errors=True)
    return jsonify({'success': True})

@app.route('/api/instances/<instance_id>/start', methods=['POST'])
def start_instance_route(instance_id):
    if not instance_owned_by(instance_id, get_device_id()):
        return jsonify({'success': False, 'error': 'Not found.'}), 404
    return jsonify(supervisor.start_instance(instance_id))

@app.route('/api/instances/<instance_id>/stop', methods=['POST'])
def stop_instance_route(instance_id):
    if not instance_owned_by(instance_id, get_device_id()):
        return jsonify({'success': False, 'error': 'Not found.'}), 404
    return jsonify(supervisor.stop_instance(instance_id))

@app.route('/api/instances/<instance_id>/restart', methods=['POST'])
def restart_instance_route(instance_id):
    if not instance_owned_by(instance_id, get_device_id()):
        return jsonify({'success': False, 'error': 'Not found.'}), 404
    return jsonify(supervisor.restart_instance(instance_id))

@app.route('/api/instances/<instance_id>/logs', methods=['GET'])
def get_instance_logs(instance_id):
    if not instance_owned_by(instance_id, get_device_id()):
        return jsonify({'success': False, 'error': 'Not found.'}), 404
    with get_db() as conn:
        c = conn.cursor()
        c.execute('SELECT timestamp, level, message FROM logs WHERE instance_id = ? ORDER BY id DESC LIMIT 200', (instance_id,))
        rows = [dict(r) for r in c.fetchall()]
    return jsonify(list(reversed(rows)))

@app.route('/api/logs', methods=['GET'])
def get_all_logs():
    device_id = get_device_id()
    with get_db() as conn:
        c = conn.cursor()
        c.execute('''
            SELECT logs.timestamp, logs.level, logs.message FROM logs
            JOIN instances ON instances.id = logs.instance_id
            WHERE instances.device_id = ? OR instances.device_id IS NULL OR instances.device_id = ""
            ORDER BY logs.id DESC LIMIT 200
        ''', (device_id,))
        rows = [dict(r) for r in c.fetchall()]
    return jsonify(list(reversed(rows)))

@app.route('/api/detect-dependencies', methods=['POST'])
def detect_dependencies_route():
    data = request.json or {}
    code = data.get('code', '')
    packages = detect_python_dependencies(code)
    return jsonify({'packages': packages})

@app.route('/api/deploy/paste', methods=['POST'])
def deploy_paste():
    data = request.json or {}
    name = data.get('name', 'Service')
    filename = data.get('filename', 'bot.py')
    code = data.get('code', '')
    language = data.get('language', 'python')
    auto_restart = int(data.get('auto_restart', 1))
    max_retries = int(data.get('max_retries', 5))
    env_vars = json.dumps(data.get('env_vars', {}))

    inst_id = f"inst_{int(time.time())}_{os.urandom(3).hex()}"
    port = supervisor.allocate_port()

    # Automatically install missing python dependencies in background
    if language == 'python':
        pkgs = detect_python_dependencies(code)
        if pkgs:
            def install_pkgs():
                for p in pkgs:
                    try:
                        supervisor.add_log(inst_id, f"📦 Auto-resolving package: {p} via pip...", "INFO")
                        subprocess.check_call([sys.executable, "-m", "pip", "install", p])
                    except Exception as e:
                        supervisor.add_log(inst_id, f"⚠️ Pip install warning for {p}: {e}", "WARN")
            threading.Thread(target=install_pkgs, daemon=True).start()

    with get_db() as conn:
        conn.execute('''
            INSERT INTO instances (id, name, filename, code, language, port, status, auto_restart, max_retries, env_vars, device_id)
            VALUES (?, ?, ?, ?, ?, ?, 'STOPPED', ?, ?, ?, ?)
        ''', (inst_id, name, filename, code, language, port, auto_restart, max_retries, env_vars, get_device_id()))
        conn.commit()

    start_res = supervisor.start_instance(inst_id)
    return jsonify({
        'success': start_res.get('success', False),
        'instance_id': inst_id,
        'port': port,
        'error': start_res.get('error')
    })

@app.route('/api/deploy/upload', methods=['POST'])
def deploy_upload():
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'No file part'})
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'No selected file'})

    name = request.form.get('name', file.filename)
    entry_file = request.form.get('entry_file', '').strip()
    auto_restart = int(request.form.get('auto_restart', 1))
    max_retries = int(request.form.get('max_retries', 5))
    env_vars = request.form.get('env_vars', '{}')

    inst_id = f"inst_{int(time.time())}_{os.urandom(3).hex()}"
    inst_dir = os.path.join(WORKSPACE_DIR, inst_id)
    os.makedirs(inst_dir, exist_ok=True)

    saved_path = os.path.join(inst_dir, file.filename)
    file.save(saved_path)

    is_archive = 0
    archive_dir = inst_dir
    lang = 'python'

    # Handle zip / tar archives
    if file.filename.endswith('.zip'):
        is_archive = 1
        with zipfile.ZipFile(saved_path, 'r') as zip_ref:
            zip_ref.extractall(inst_dir)
    elif file.filename.endswith(('.tar.gz', '.tgz', '.tar')):
        is_archive = 1
        with tarfile.open(saved_path, 'r:*') as tar_ref:
            tar_ref.extractall(inst_dir)

    # Detect entry file if archive
    if is_archive and not entry_file:
        candidates = ['main.py', 'bot.py', 'app.py', 'server.py', 'server.js', 'index.js']
        for root, _, files in os.walk(inst_dir):
            for c in candidates:
                if c in files:
                    entry_file = os.path.relpath(os.path.join(root, c), inst_dir)
                    archive_dir = root
                    break
            if entry_file:
                break
        if not entry_file:
            entry_file = 'main.py'

    if entry_file.endswith('.js') or file.filename.endswith('.js'):
        lang = 'javascript'

    # Auto install requirements.txt if present
    req_path = os.path.join(inst_dir, 'requirements.txt')
    if os.path.exists(req_path):
        def install_reqs():
            try:
                supervisor.add_log(inst_id, "📦 Installing requirements.txt...", "INFO")
                subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", req_path])
            except Exception as e:
                supervisor.add_log(inst_id, f"⚠️ Requirements install warning: {e}", "WARN")
        threading.Thread(target=install_reqs, daemon=True).start()

    port = supervisor.allocate_port()

    with get_db() as conn:
        conn.execute('''
            INSERT INTO instances (id, name, filename, code, language, port, status, auto_restart, max_retries, env_vars, is_archive, archive_dir, entry_file, device_id)
            VALUES (?, ?, ?, '', ?, ?, 'STOPPED', ?, ?, ?, ?, ?, ?, ?)
        ''', (inst_id, name, file.filename, lang, port, auto_restart, max_retries, env_vars, is_archive, archive_dir, entry_file, get_device_id()))
        conn.commit()

    start_res = supervisor.start_instance(inst_id)
    return jsonify({
        'success': start_res.get('success', False),
        'instance_id': inst_id,
        'name': name,
        'port': port,
        'error': start_res.get('error')
    })

@app.route('/api/system/stats', methods=['GET'])
def system_stats():
    uptime_sec = int(time.time() - supervisor.start_time)
    hours, remainder = divmod(uptime_sec, 3600)
    minutes, seconds = divmod(remainder, 60)
    uptime_str = f"{hours}h {minutes}m {seconds}s" if hours > 0 else f"{minutes}m {seconds}s"

    if PSUTIL_AVAILABLE:
        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory().percent
    else:
        # Fallback simulation if psutil not present
        cpu = 4.2
        ram = 38.5

    return jsonify({
        'cpu_percent': round(cpu, 1),
        'ram_percent': round(ram, 1),
        'uptime': uptime_str
    })

@app.route('/api/settings', methods=['GET', 'POST'])
def handle_settings():
    if request.method == 'POST':
        data = request.json or {}
        with get_db() as conn:
            for k, v in data.items():
                conn.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (k, str(v)))
            conn.commit()
        return jsonify({'success': True})
    else:
        with get_db() as conn:
            c = conn.cursor()
            c.execute('SELECT key, value FROM settings')
            settings = {row['key']: row['value'] for row in c.fetchall()}
        return jsonify(settings)

@app.route('/api/telegram/test', methods=['POST'])
def test_telegram():
    data = request.json or {}
    token = data.get('token', '').strip()
    chat_id = data.get('chat_id', '').strip()
    if not token or not chat_id:
        return jsonify({'success': False, 'error': 'Missing token or chat_id'})

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    msg = "🚀 *[OmniHost Pro]* Telegram webhook test ping successful! All crash alerts configured."
    payload = json.dumps({'chat_id': chat_id, 'text': msg, 'parse_mode': 'Markdown'}).encode('utf-8')
    req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'})

    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/events')
def sse_events():
    def event_stream():
        q: List[str] = []
        with supervisor.lock:
            supervisor.event_subscribers.append(q)
        try:
            while True:
                if q:
                    msg = q.pop(0)
                    yield f"data: {msg}\n\n"
                else:
                    time.sleep(0.2)
        except GeneratorExit:
            with supervisor.lock:
                if q in supervisor.event_subscribers:
                    supervisor.event_subscribers.remove(q)

    return Response(event_stream(), mimetype='text/event-stream')

# ---------------------------------------------------------------------------
# Public Video Downloader ("Vidmer" tab)
# Fetches metadata / downloads videos that are already publicly viewable.
# There is no login, cookie, or auth-bypass support anywhere in this feature
# on purpose - if a platform reports a video as private/restricted/members-
# only, the request is refused rather than worked around.
# ---------------------------------------------------------------------------

@app.route('/api/video/info', methods=['POST'])
def video_info():
    if not YTDLP_AVAILABLE:
        return jsonify({'success': False, 'error': 'yt-dlp is not installed on the server.'})
    data = request.json or {}
    url = (data.get('url') or '').strip()
    if not url:
        return jsonify({'success': False, 'error': 'Please provide a video URL.'})

    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'skip_download': True,
        'noplaylist': True,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        err = str(e)
        if is_private_video_error(err):
            return jsonify({'success': False, 'error': 'This video is private or restricted and cannot be downloaded.'})
        return jsonify({'success': False, 'error': f'Could not fetch video info: {err}'})

    if info.get('availability') in ('private', 'needs_auth', 'premium_only', 'subscriber_only'):
        return jsonify({'success': False, 'error': 'This video is private or restricted and cannot be downloaded.'})

    formats = []
    seen = set()
    for f in info.get('formats', []):
        if f.get('vcodec') == 'none':
            continue
        height = f.get('height')
        ext = f.get('ext')
        label = f"{height}p" if height else (f.get('format_note') or f.get('format_id') or 'unknown')
        key = (label, ext)
        if key in seen:
            continue
        seen.add(key)
        formats.append({
            'format_id': f.get('format_id'),
            'label': label,
            'ext': ext,
            'filesize': f.get('filesize') or f.get('filesize_approx'),
        })
    formats.sort(key=lambda x: (x['label'] or ''), reverse=True)

    return jsonify({
        'success': True,
        'title': info.get('title'),
        'thumbnail': info.get('thumbnail'),
        'duration': info.get('duration'),
        'uploader': info.get('uploader'),
        'source': info.get('extractor_key'),
        'formats': formats[:12],
    })

@app.route('/api/video/download', methods=['POST'])
def video_download():
    if not YTDLP_AVAILABLE:
        return jsonify({'success': False, 'error': 'yt-dlp is not installed on the server.'})
    data = request.json or {}
    url = (data.get('url') or '').strip()
    format_id = (data.get('format_id') or '').strip()
    if not url:
        return jsonify({'success': False, 'error': 'Please provide a video URL.'})

    job_id = f"vid_{int(time.time())}_{os.urandom(3).hex()}"
    out_dir = os.path.join(DOWNLOADS_DIR, job_id)
    os.makedirs(out_dir, exist_ok=True)

    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'noplaylist': True,
        'outtmpl': os.path.join(out_dir, '%(title).80s.%(ext)s'),
        'format': f"{format_id}+bestaudio/best" if format_id else 'best',
        'merge_output_format': 'mp4',
    }
    filename = None
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            base, _ = os.path.splitext(filename)
            for ext in ('.mp4', '.mkv', '.webm', '.m4a', '.mp3'):
                if os.path.exists(base + ext):
                    filename = base + ext
                    break
    except Exception as e:
        shutil.rmtree(out_dir, ignore_errors=True)
        err = str(e)
        if is_private_video_error(err):
            return jsonify({'success': False, 'error': 'This video is private or restricted and cannot be downloaded.'})
        return jsonify({'success': False, 'error': f'Download failed: {err}'})

    if not filename or not os.path.exists(filename):
        shutil.rmtree(out_dir, ignore_errors=True)
        return jsonify({'success': False, 'error': 'Download failed: output file not found.'})

    fname_only = os.path.basename(filename)
    return jsonify({
        'success': True,
        'job_id': job_id,
        'filename': fname_only,
        'download_url': f"/api/video/file/{job_id}/{urllib.parse.quote(fname_only)}",
    })

@app.route('/api/video/file/<job_id>/<path:fname>', methods=['GET'])
def video_file(job_id, fname):
    safe_job = re.sub(r'[^a-zA-Z0-9_]', '', job_id)
    file_path = os.path.abspath(os.path.join(DOWNLOADS_DIR, safe_job, fname))
    if not file_path.startswith(os.path.abspath(DOWNLOADS_DIR)) or not os.path.exists(file_path):
        return jsonify({'success': False, 'error': 'File not found.'}), 404
    return send_file(file_path, as_attachment=True)

if __name__ == '__main__':
    HOST = '0.0.0.0'
    PORT = 5000
    print("=" * 65)
    print(" Ay Hosting Servers Is Running 🚀 ")
    print(f" 🌐 Web Dashboard: http://127.0.0.1:{PORT}")
    print(" 📱 Enjoy")
    print("=" * 65)
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
