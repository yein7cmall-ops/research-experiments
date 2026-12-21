"""One runtime per trial. Only resources created by this instance are cleaned up."""
import json
import os
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory


class Local:
    name = "local"

    def __init__(self, logger):
        self.log = logger

    def __enter__(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        return self

    def __exit__(self, *exc):
        self.tmp.cleanup()

    def write(self, key, value):
        with self.log.operation(self.name, "tool.write", key=key):
            (self.root / key).write_text(json.dumps(value), encoding="utf-8")

    def read(self, key):
        with self.log.operation(self.name, "tool.read", key=key):
            return json.loads((self.root / key).read_text(encoding="utf-8"))

    def checkpoint(self):
        self.saved = self.read("state")
        self.log.emit(self.name, "local.checkpoint", {})

    def rollback(self):
        self.write("state", self.saved)
        self.log.emit(self.name, "local.rollback", {})


class Cube:
    name = "cube"

    def __init__(self, logger):
        from cubesandbox import Config, Sandbox, __version__
        self.log = logger
        self.sdk = Sandbox
        self.config = Config(api_url=os.environ["CUBE_API_URL"], template_id=os.environ["CUBE_TEMPLATE_ID"],
                             request_timeout=float(os.environ.get("CUBE_REQUEST_TIMEOUT", "30")))
        if not self.config.api_url or not self.config.template_id:
            raise ValueError("Cube endpoint and template are required")
        self.box = self.snapshot = None
        self.log.emit("cube", "cube.config", {"sdk": __version__, "template": self.config.template_id})

    def op(self, name, **extra):
        return self.log.operation("cube", name, sandbox_id=getattr(self.box, "sandbox_id", None), **extra)

    def observe(self, expected):
        with self.op("cube.observe", expected=expected) as event:
            info = self.box.get_info()
            event["state"] = info.get("state")
            if event["state"] != expected:
                raise RuntimeError(f"Expected Cube state {expected}")

    def __enter__(self):
        try:
            with self.op("cube.create") as event:
                options = {}
                if os.environ.get("CUBE_OFFLINE") == "1":
                    options["allow_internet_access"] = False
                    event["offline"] = True
                self.box = self.sdk.create(template=self.config.template_id, timeout=600,
                                           config=self.config, metadata={"run_id": self.log.run_id}, **options)
                event["sandbox_id"] = self.box.sandbox_id
            self.observe("running")
            return self
        except BaseException:
            self.cleanup()
            raise

    def checkpoint(self):
        with self.op("cube.snapshot") as event:
            self.snapshot = self.box.create_snapshot().snapshot_id
            if not self.snapshot:
                raise RuntimeError("Missing Cube snapshot ID")
            event["snapshot_id"] = self.snapshot
        self.observe("running")
        with self.op("cube.pause"):
            self.box.pause(wait=True)
        self.observe("paused")
        with self.op("cube.resume") as event:
            try:
                self.box = self.sdk.connect(self.box.sandbox_id, timeout=600, config=self.config)
            except Exception as exc:
                if (os.environ.get("CUBE_RECHECK_RESUME") != "1" or
                        "deadline exceeded" not in str(exc).lower()):
                    raise
                # A readiness timeout may leave this same sandbox running. Never
                # create a replacement for a failed resume, or use a different ID.
                import time
                original = self.box.sandbox_id
                self.log.emit("cube","cube.resume.timeout",dict(sandbox_id=original,error_type=type(exc).__name__))
                time.sleep(12)
                info = self.box.get_info()
                state = info.get("state")
                self.log.emit("cube","cube.resume.recheck",dict(sandbox_id=original,state=state))
                if state not in ("paused","running"):
                    raise
                resumed = self.sdk.connect(original,timeout=600,config=self.config)
                if resumed.sandbox_id != original:
                    raise RuntimeError("Resume returned a different guest")
                self.box = resumed
                event["retried"] = True
        self.observe("running")

    def rollback(self):
        with self.op("cube.rollback", snapshot_id=self.snapshot):
            self.box.rollback(self.snapshot)
        self.observe("running")

    def execute(self, code):
        execution = self.box.run_code(code)
        if execution.error is not None:
            raise RuntimeError("Cube execution failed: " + execution.error.name)
        return "".join(execution.logs.stdout)

    def write(self, key, value):
        with self.op("tool.write", key=key):
            path = "/tmp/agent-memory-" + key
            self.execute(f"from pathlib import Path\nPath({path!r}).write_text({json.dumps(value)!r})")

    def read(self, key):
        with self.op("tool.read", key=key):
            path = "/tmp/agent-memory-" + key
            return json.loads(self.execute(f"from pathlib import Path\nprint(Path({path!r}).read_text())"))

    def cleanup(self):
        try:
            if self.box:
                with self.op("cube.kill"):
                    self.box.kill()
        finally:
            if self.snapshot:
                with self.op("cube.delete_snapshot", snapshot_id=self.snapshot):
                    self.sdk.delete_snapshot(self.snapshot, config=self.config)

    def __exit__(self, exc_type, exc, tb):
        try:
            self.cleanup()
        except Exception as cleanup_error:
            if exc is None:
                raise
            exc.add_note(f"Cube cleanup failed: {type(cleanup_error).__name__}")


def import_audit(log, path, mapping):
    """Use a deployment-supplied policy-to-sandbox mapping and event-time windows."""
    windows = {}
    for event in log.events:
        payload = event["payload"]
        if event["event_type"] == "cube.create.completed":
            windows[payload["sandbox_id"]] = [event["timestamp_ms"], None, payload]
        if event["event_type"] == "cube.kill.completed":
            windows[payload["sandbox_id"]][1] = event["timestamp_ms"]
    seen = set()
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            policy = (row.get("sandbox") or {}).get("policy_id")
            sid = mapping.get(policy)
            if sid not in windows or not row.get("request_id"):
                continue
            start, end, context = windows[sid]
            timestamp = datetime.fromisoformat(row["ts"])
            if timestamp.tzinfo is None:
                raise ValueError("Audit timestamp needs an offset")
            instant = int(timestamp.timestamp() * 1000)
            identity = (sid, row["ts"], row["request_id"], row["event"])
            if identity in seen or end is None or not start // 1000 <= instant // 1000 <= end // 1000:
                continue
            seen.add(identity)
            http = row.get("http") or {}
            log.emit("cube", "cube.egress.audit", dict(trial=context["trial"], strategy=context["strategy"],
                     sandbox_id=sid, request_id=row["request_id"], event=row["event"], ts=row["ts"],
                     method=http.get("method"), status=http.get("status")))
    log.emit("cube", "cube.audit.imported", {"matched": len(seen)})
