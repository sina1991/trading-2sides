"""One bounded request stream per terminal. Never replay a failed request."""

import json
import os
from pathlib import Path
import selectors
import subprocess
import time

from .broker import ProbeFailure


class TerminalWorker:
    def __init__(self, command):
        self.command = command
        self.process = None
        self.source = Path(__file__).with_name("mt5_worker.py").read_text()
        self.pending = bytearray()

    def close(self):
        process, self.process = self.process, None
        self.pending.clear()
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()

    def call(self, request, timeout=25):
        payload = (json.dumps(request, allow_nan=False) + "\n").encode()
        if len(payload) > 32768:
            raise ProbeFailure("WORKER_INPUT")
        try:
            if self.process is None or self.process.poll() is not None:
                self.close()
                loader = (
                    "import json,sys; __name__='mt5_persistent'; "
                    "exec(compile(json.loads(sys.stdin.buffer.readline()),'mt5_worker.py','exec'));"
                    "serve()"
                )
                self.process = subprocess.Popen(
                    [*self.command, "-c", loader], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, bufsize=0, cwd=Path.home(),
                )
                payload = (json.dumps(self.source) + "\n").encode() + payload
                for stream in (self.process.stdin, self.process.stdout):
                    os.set_blocking(stream.fileno(), False)
            deadline = time.monotonic() + timeout
            with selectors.DefaultSelector() as selector:
                selector.register(self.process.stdin, selectors.EVENT_WRITE)
                selector.register(self.process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired("MT5 worker", timeout)
                    for key, event in selector.select(remaining):
                        if event == selectors.EVENT_WRITE:
                            written = os.write(key.fd, payload)
                            payload = payload[written:]
                            if not payload:
                                selector.unregister(key.fileobj)
                            continue
                        chunk = os.read(key.fd, 8192)
                        if not chunk:
                            raise OSError("MT5 worker closed its output")
                        self.pending.extend(chunk)
                        if len(self.pending) > 262144:
                            raise ProbeFailure("WORKER_OUTPUT")
                        line, separator, extra = self.pending.partition(b"\n")
                        if separator:
                            if extra or payload:
                                raise ProbeFailure("WORKER_PROTOCOL")
                            self.pending.clear()
                            response = json.loads(line)
                            if not isinstance(response, dict):
                                raise ProbeFailure("WORKER_PROTOCOL")
                            return response
        except Exception:
            self.close()
            raise
