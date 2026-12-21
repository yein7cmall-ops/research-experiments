import json
import time
import uuid
from threading import Lock
from contextlib import contextmanager
from pathlib import Path


class EventLogger:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.run_id = uuid.uuid4().hex
        self.events = []
        self._write_lock = Lock()
        self.context = {}
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.touch(exist_ok=False)

    def emit(self, source, event_type, payload):
        with self._write_lock:
            self._append(source, event_type, payload)

    def _append(self, source, event_type, payload):
        event = dict(schema=2, run_id=self.run_id, seq=len(self.events)+1,
                     timestamp_ms=time.time_ns() // 1_000_000, source=source,
                     event_type=event_type, payload={**self.context, **payload})
        line = json.dumps(event, ensure_ascii=False, allow_nan=False)
        if self.path:
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")
        self.events.append(json.loads(line))

    @contextmanager
    def operation(self, source, name, **params):
        payload = {**params, "operation_id": uuid.uuid4().hex}
        self.emit(source, name + ".started", payload)
        start = time.perf_counter()
        try:
            yield payload
        except BaseException as exc:
            payload["error_type"] = type(exc).__name__
            raise
        finally:
            payload["latency_ms"] = round((time.perf_counter() - start) * 1000, 3)
            status = ".failed" if "error_type" in payload else ".completed"
            self.emit(source, name + status, payload)


def load_events(path):
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if not events or any(e["schema"] != 2 or e["seq"] != i or e["run_id"] != events[0]["run_id"]
                         for i, e in enumerate(events, 1)):
        raise ValueError("Mixed, incomplete or out-of-order trace")
    return events
