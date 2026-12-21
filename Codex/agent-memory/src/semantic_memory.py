"""Versioned dependencies for rendered templates and opaque reader outputs."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from graphlib import TopologicalSorter
import hashlib
import json
from pathlib import Path
import sqlite3
from threading import RLock


@dataclass(frozen=True)
class Node:
    text: str
    version: int = 1
    parents: tuple = ()
    template: str | None = ""
    provenance: tuple = ()


@dataclass(frozen=True, slots=True)
class ReadCapture:
    """Process-local read handle. A fork, reload or restore has a distinct owner."""
    owner: object
    items: tuple

    def __len__(self):
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def __getitem__(self, index):
        return self.items[index]


class Store:
    def __init__(self, logger):
        self.log = logger
        self.branches = {"main": {}}
        self.history = {}
        self._lock = RLock()
        self._removed = {}
        self._children = {"main": {}}
        self._checkpoint_bases = {}
        self._owners = {"main": object()}
        self._mutating = False

    @contextmanager
    def _writer(self):
        """Serialize mutations. A callback may read the last commit but cannot modify it."""
        with self._lock:
            if self._mutating:
                raise RuntimeError("Reentrant write during a memory transaction")
            self._mutating = True
            try:
                yield
            finally:
                self._mutating = False

    def write(self, key, text, parents=(), branch="main"):
        with self._writer():
            parents = tuple(parents)
            if not isinstance(text, str):
                raise TypeError("Memory text must be a string")
            current = self.branches[branch]
            if key in current:
                raise ValueError(f"Duplicate node: {key}")
            version = self._removed.get((branch, key), 0) + 1
            node = self.render(current, tuple(parents), text, version) if parents else Node(text, version)
            self._record(branch, key, node)

    def _record(self, branch, key, node):
        self.log.emit("memory", "memory.write", dict(branch=branch, key=key, **asdict(node)))
        self.branches[branch][key] = node
        self.history[branch, key, node.version] = node
        for parent in node.parents:
            self._children[branch].setdefault(parent, {})[key] = None

    def read_inputs(self, parents, branch="main"):
        """Capture immutable inputs before an agent starts a slow generation."""
        with self._lock:
            return ReadCapture(self._owners[branch], tuple((key, self.branches[branch][key]) for key in parents))

    def publish(self, key, text, template, inputs, branch="main"):
        """Publish an agent's structured result only if every dependency is still current."""
        if not isinstance(template, str):
            raise ValueError("Expected a structured template")
        return self._publish(key, text, template, inputs, branch)

    def publish_answer(self, key, text, inputs, branch="main"):
        """Track a free-form answer by its complete read set, without asserting entailment.

        A changed input invalidates this answer until a reader republishes it.
        """
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Missing answer text")
        return self._publish(key, text, None, inputs, branch)

    def _publish(self, key, text, template, inputs, branch):
        with self._writer():
            current = self.branches[branch]
            if not isinstance(inputs, ReadCapture):
                if not tuple(inputs):
                    raise ValueError("Missing inputs")
                self.log.emit("memory", "memory.publish.rejected", {"key": key, "branch": branch})
                return False
            if not inputs:
                raise ValueError("Missing inputs")
            if inputs.owner is not self._owners[branch] or any(
                    current.get(parent) != captured for parent, captured in inputs):
                self.log.emit("memory", "memory.publish.rejected", {"key": key, "branch": branch})
                return False
            if key in current:
                raise ValueError("Duplicate output key")
            parents = tuple(parent for parent, _ in inputs)
            version = self._removed.get((branch, key), 0) + 1
            if template is None:
                refs = tuple((name, n.version) for name, n in inputs)
                rendered = Node(text, version, parents, None, refs)
            else:
                rendered = self.render(current, parents, template, version)
            if text != rendered.text:
                raise ValueError("Structured output differs from its declared inputs")
            self._record(branch, key, rendered)
            return True

    @staticmethod
    def render(current, parents, template, version):
        text = template.format(*(current[p].text for p in parents))
        refs = tuple((p, current[p].version) for p in parents)
        return Node(text, version, parents, template, refs)

    def fork(self, branch):
        with self._writer():
            if branch in self.branches:
                raise ValueError("Branch exists")
            self.log.emit("memory", "memory.fork", {"branch": branch, "source": "main"})
            self.branches[branch] = self.branches["main"].copy()
            self._owners[branch] = object()
            self._removed.update({(branch, k): v for (b, k), v in self._removed.items() if b == "main"})
            self._children[branch] = {k: v.copy() for k, v in self._children["main"].items()}
            for key, node in self.branches[branch].items():
                self.history[branch, key, node.version] = node

    def correct(self, key, value, strategy, branch="main", *, generate=None):
        if not isinstance(value, str):
            raise TypeError("Replacement must be text. Use forget() to retract a fact.")
        return self._edit(key, value, strategy, branch, generate)

    def forget(self, key, strategy="selective", branch="main", *, generate=None):
        """Withdraw a source and dependent artifacts from this branch. Audit history is retained."""
        return self._edit(key, None, strategy, branch, generate)

    def _descendants(self, branch, key):
        children = self._children[branch]
        queue = [key]
        seen = {key}
        for parent in queue:
            for child in children.get(parent, ()):
                if child not in seen:
                    queue.append(child)
                    seen.add(child)
        graph = {name: tuple(p for p in self.branches[branch][name].parents if p in seen)
                 for name in queue}
        return TopologicalSorter(graph).static_order()

    def _edit(self, key, value, strategy, branch, generate):
        if strategy not in {"item_update", "full_replay", "snapshot_rebuild", "selective", "scan_reuse"}:
            raise ValueError(strategy)
        with self._writer():
            current = self.branches[branch]
            if value is None and key not in current and (branch, key) in self._removed:
                return []
            if current[key].parents:
                raise ValueError("Edit target must be a source fact")
            if current[key].text == value:
                return []
            pending = current.copy()
            removed = []
            if value is None:
                del pending[key]
                removed.append(key)
            else:
                pending[key] = Node(value, current[key].version + 1)
            changed = []
            if strategy == "selective":
                order = self._descendants(branch, key)
            elif strategy == "item_update":
                order = ()
            else:
                graph = {name: n.parents for name, n in current.items()}
                order = TopologicalSorter(graph).static_order()
            inspected = 0
            dirty = {key}
            rebound = []
            for name in order:
                inspected += 1
                node = current.get(name)
                if node is None:
                    continue
                if not node.parents:
                    continue
                affected = not dirty.isdisjoint(node.parents)
                if strategy == "scan_reuse" and not affected:
                    continue
                if affected:
                    dirty.add(name)
                if (node.template is None and affected) or any(parent not in pending for parent in node.parents):
                    del pending[name]
                    removed.append(name)
                    continue
                if node.template is None:
                    # Full replay can duplicate a version without changing its input values.
                    refs = tuple((p, pending[p].version) for p in node.parents)
                    if refs != node.provenance:
                        pending[name] = Node(node.text, node.version+1, node.parents, None, refs)
                        rebound.append(name)
                    continue
                updated = self.render(pending, node.parents, node.template, node.version + 1)
                if generate is not None:
                    inputs = [pending[parent].text for parent in node.parents]
                    text = generate(name, node.template, inputs)
                    if not isinstance(text, str) or not text.strip():
                        raise ValueError("Empty derived text")
                    if text != updated.text:
                        raise ValueError("Structured output differs from its declared inputs")
                    updated = Node(text, updated.version, node.parents, node.template, updated.provenance)
                pending[name] = updated
                changed.append(name)
            removed.sort()
            writes = ([key] if value is not None else []) + changed + rebound
            self.log.emit("memory", "memory.retraction" if value is None else "memory.correction",
                          dict(branch=branch, key=key, recomputed=changed, removed=removed, inspected=inspected,
                               new_version=pending[key].version if value is not None else None,
                               writes={name: asdict(pending[name]) for name in writes}))
            for name in removed:
                self._removed[branch, name] = current[name].version
                for parent in set(current[name].parents):
                    self._children[branch][parent].pop(name)
                    if not self._children[branch][parent]:
                        del self._children[branch][parent]
            for name in writes:
                self.history[branch, name, pending[name].version] = pending[name]
            self.branches[branch] = pending
            return changed

    def export(self, branch="main"):
        with self._lock:
            return {k: asdict(v) for k, v in self.branches[branch].items()}

    def save_main(self, path):
        """Persist current visibility and deletion revisions outside the guest VM."""
        with self._writer():
            path = Path(path).resolve()
            payload = json.dumps({
                "state": self.export(),
                "removed": {k: v for (branch, k), v in self._removed.items() if branch == "main"},
            }, sort_keys=True)
            db = sqlite3.connect(path)
            try:
                with db:
                    db.execute("CREATE TABLE IF NOT EXISTS checkpoint (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
                    db.execute("BEGIN IMMEDIATE")
                    old = db.execute("SELECT payload FROM checkpoint WHERE id=1").fetchone()
                    # A higher local node version cannot prove descent from another writer's commit.
                    base = hashlib.sha256(old[0].encode()).digest() if old else None
                    if base != self._checkpoint_bases.get(path):
                        raise ValueError("Checkpoint changed since load or save")
                    if old:
                        previous = json.loads(old[0])
                        for k, node in previous["state"].items():
                            current = self.branches["main"].get(k)
                            if current is None:
                                if self._removed.get(("main", k), 0) < node["version"]:
                                    raise ValueError("Checkpoint would lose an active record")
                            elif current.version < node["version"] or (
                                    current.version == node["version"] and json.loads(json.dumps(asdict(current))) != node):
                                raise ValueError("Checkpoint revision conflict")
                        for k, revision in previous["removed"].items():
                            if self._removed.get(("main", k), 0) < revision:
                                raise ValueError("Checkpoint would lose a withdrawal")
                    db.execute("INSERT OR REPLACE INTO checkpoint VALUES (1, ?)", (payload,))
                self._checkpoint_bases[path] = hashlib.sha256(payload.encode()).digest()
            finally:
                db.close()

    @classmethod
    def load_main(cls, path, logger):
        path = Path(path).resolve()
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            row = db.execute("SELECT payload FROM checkpoint WHERE id=1").fetchone()
            if row is None:
                raise ValueError("Empty host checkpoint")
            payload = json.loads(row[0])
        finally:
            db.close()
        store = cls(logger)
        store._removed = {("main", k): v for k, v in payload["removed"].items()}
        store.restore(payload["state"])
        store._checkpoint_bases[path] = hashlib.sha256(row[0].encode()).digest()
        return store

    def restore(self, state, *, allow_missing=False):
        """Bootstrap a new store or verify a live image against its authoritative state.

        A plain snapshot carries no proof that a higher revision descends from
        the current branch. Live changes go through the write/edit API. The
        snapshot-only baseline may additionally drop records with allow_missing.
        """
        with self._writer():
            main = self.branches["main"]
            missing = main.keys() - state.keys()
            if not allow_missing and missing:
                raise ValueError("Snapshot would discard current records")
            anchored = bool(main or self.history or self._checkpoint_bases)
            restored = {
                k: Node(v["text"], v["version"], tuple(v["parents"]), v["template"],
                        tuple(tuple(p) for p in v["provenance"])) for k, v in state.items()}
            for key, node in restored.items():
                if type(node.version) is not int or node.version < 1 or not isinstance(node.text, str):
                    raise ValueError("Invalid memory node")
                if node.version <= self._removed.get(("main", key), 0):
                    raise ValueError("Snapshot would resurrect a retracted record")
                live = main.get(key)
                if anchored and live is None:
                    raise ValueError("Unanchored snapshot cannot add or resurrect a record")
                if live and (live.version > node.version or
                             (live.version == node.version and live != node)):
                    raise ValueError("Snapshot would overwrite a newer or conflicting version")
                if live and live.version < node.version:
                    raise ValueError("Snapshot cannot prove ancestry of a higher revision")
                if any(parent not in restored for parent in node.parents):
                    raise ValueError("Snapshot has a missing parent")
                refs = tuple((parent, restored[parent].version) for parent in node.parents)
                if refs != node.provenance:
                    raise ValueError("Snapshot has stale lineage")
                if node.template is None and (not node.parents or not isinstance(node.text, str) or not node.text.strip()):
                    raise ValueError("Invalid answer snapshot")
                if node.parents and node.template is not None and self.render(
                        restored, node.parents, node.template, node.version) != node:
                    raise ValueError("Snapshot text differs from its declared inputs")
            tuple(TopologicalSorter({k: n.parents for k, n in restored.items()}).static_order())
            self.log.emit("memory", "memory.restore", {"keys": list(state)})
            for key in missing:
                self._removed["main", key] = main[key].version
            self._owners["main"] = object()
            self.branches["main"] = restored
            self._children["main"] = {}
            for key, node in restored.items():
                self.history["main", key, node.version] = node
                for parent in node.parents:
                    self._children["main"].setdefault(parent, {})[key] = None

    def retrieve(self, project, branch="main"):
        with self._lock:
            hits = {k: n.text for k, n in self.branches[branch].items() if k.startswith(project + "/")}
            self.log.emit("memory", "memory.retrieval", dict(branch=branch, project=project, hits=hits))
            return hits
