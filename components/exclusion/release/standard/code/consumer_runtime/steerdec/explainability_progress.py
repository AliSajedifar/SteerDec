"""Flushed runtime feedback. Monitoring never sends provider requests."""
from contextlib import contextmanager
import re
import sys
import threading
import time


class Progress:
    def __init__(self, stream=None, log=None, *, interval=15, clock=time.monotonic, wait=None):
        self.stream, self.log = stream or sys.stdout, log
        self.interval, self.clock = interval, clock
        self.wait = wait
        self.state = {'phase': 'campaign state', 'job': None, 'product': None,
                      'position': 0, 'total': 17, 'completed': 0, 'failed': 0, 'unissued': 17}
        self.started = clock()
        self.lock = threading.RLock()
        self.logged = 0
        self.log_omitted = False

    def update(self, phase, **values):
        with self.lock:
            self.started = self.clock()
            self.state.update(phase=phase, **values)
            self.emit()

    def emit(self):
        with self.lock:
            s = self.state
            line = (f"{s['phase']} | job={s['job'] or '-'} product={s['product'] or '-'} "
                f"position={s['position']}/{s['total']} elapsed={self.clock()-self.started:.0f}s "
                f"completed={s['completed']} failed={s['failed']} unissued={s['unissued']}\n")
            self.stream.write(line); self.stream.flush()
            if self.log and self.logged < 128*1024:
                self.log.write(line); self.log.flush(); self.logged += len(line.encode())
            elif self.log and not self.log_omitted:
                self.log.write('[Further progress log output omitted after bounded log limit]\n')
                self.log.flush()
                self.log_omitted = True

    @contextmanager
    def during(self, phase, **values):
        self.update(phase, **values)
        stop = threading.Event()
        def heartbeat():
            waiter = self.wait or stop.wait
            while not waiter(self.interval) and not stop.is_set():
                self.emit()
        worker = threading.Thread(target=heartbeat, daemon=True)
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join(timeout=1)


class BoundedTee:
    """Bounded plain-text setup log and notebook output, with explicit omission marker."""
    def __init__(self, stream, log, limit=96*1024):
        self.stream, self.log, self.limit = stream, log, limit
        self.written, self.omitted = 0, False

    def write(self, text):
        clean = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', text).replace('\r', '\n')
        raw = clean.encode('utf-8')
        remaining = max(0, self.limit-self.written)
        clean = raw[:remaining].decode('utf-8', errors='ignore')
        self.written += min(len(raw), remaining)
        self.stream.write(clean); self.log.write(clean); self.flush()
        if len(raw) > remaining and not self.omitted:
            self.omitted = True
            marker = '\n[Further setup output omitted after bounded log limit]\n'
            self.stream.write(marker); self.log.write(marker); self.flush()
        return len(text)

    def flush(self):
        self.stream.flush(); self.log.flush()


def setup_command(args, *, env, timeout, log):
    """Own one setup subprocess; drain bounded output and cancel it on interruption."""
    import subprocess
    process = subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               start_new_session=True)
    def drain():
        # Keep only bounded raw diagnostics; stage heartbeat remains the visible progress.
        remaining = 64*1024
        while True:
            data = process.stdout.read(4096)
            if not data:
                break
            if remaining > 0:
                text = data[:remaining].decode('utf-8', errors='replace')
                text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', text).replace('\r', '\n')
                log.write(text); log.flush(); remaining -= len(data)
                if remaining <= 0:
                    log.write('\n[Further subprocess output omitted after 65536 bytes]\n'); log.flush()
    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    try:
        status = process.wait(timeout=timeout)
        if status:
            raise subprocess.CalledProcessError(status, args)
    except (Exception, KeyboardInterrupt):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)
        raise
    finally:
        reader.join(timeout=2)
        if not reader.is_alive():
            process.stdout.close()
