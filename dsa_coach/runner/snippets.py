"""Helpers for entry-point matching, snippet adaptation and bounded replay."""

import ast
import reprlib
import sys
import textwrap
from collections import OrderedDict, deque
from itertools import islice
from typing import Any


def normalized(name: str) -> str:
    return name.replace("_", "").casefold()


def prepare(source: str, spec: dict) -> tuple[str, str, str]:
    """Return temporary source, dotted callable path and an adaptation note."""
    name = spec.get("entrypoint", "")
    if not name:
        return source, "", ""
    source = textwrap.dedent(source)
    tree = ast.parse(source, filename="solution.py")
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    if any(cls.name == name for cls in classes):
        return source, name, ""
    if spec["adapter"] == "stateful_class":
        if functions and any(f.name == "__init__" for f in functions):
            return (
                f"class {name}:\n" + textwrap.indent(source, "    "),
                name,
                f"Wrapped methods in {name} for this run.",
            )
        return source, "", ""
    candidates = [(f.name, f) for f in functions]
    for cls in classes:
        if cls.name == "Solution":
            candidates.extend(
                ("Solution." + f.name, f)
                for f in cls.body
                if isinstance(f, ast.FunctionDef) and not f.name.startswith("_")
            )
    matches = [p for p in candidates if normalized(p[1].name) == normalized(name)]
    if (
        not matches
        and len(candidates) == 1
        and not any(
            isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) for n in tree.body
        )
    ):
        matches = candidates
    if matches:
        path, fn = matches[0]
        args = fn.args.posonlyargs + fn.args.args
        if "." not in path and args and args[0].arg == "self":
            source = "class Solution:\n" + textwrap.indent(source, "    ")
            path = "Solution." + path
        return source, path, f"Testing {path} as {name}." if path != name else ""
    if (
        not functions
        and not classes
        and any(isinstance(n, ast.Return) for n in ast.walk(tree))
    ):
        starter = ast.parse(spec["starter_code"])
        for node in starter.body:
            if isinstance(node, ast.FunctionDef) and node.name == name:
                signature = f"def {name}({ast.unparse(node.args)}):"
                return (
                    signature + "\n" + textwrap.indent(source, "    "),
                    name,
                    "Using " + signature,
                )
    return source, "", ""


class Replay:
    """Record only local values from the visible example or scratch script."""

    def __init__(self, path: str, source: str):
        self.path = path
        self.lines = source.splitlines()
        self.steps: list[dict[str, Any]] = []

    @staticmethod
    def structure(root):
        """Snapshot a bounded set of reachable harness nodes, including cycles."""
        pending = [root]
        ids = {id(root): "0"}
        nodes = []
        edges: list[dict[str, Any]] = []
        for node in pending:
            src = ids[id(node)]
            nodes.append(
                {
                    "id": src,
                    "label": str(getattr(node, "val", "?"))[:12],
                    "status": "active" if node is root else "default",
                }
            )
            children = [
                (name, getattr(node, name, None))
                for name in ("left", "right", "next", "random")
            ]
            neighbors = getattr(node, "neighbors", None)
            if isinstance(neighbors, (list, tuple)):
                children.extend(("", child) for child in neighbors[:12])
            for name, child in children:
                if child is None or len(edges) >= 32:
                    continue
                if id(child) not in ids:
                    if len(ids) >= 12:
                        continue
                    ids[id(child)] = str(len(ids))
                    pending.append(child)
                edges.append(
                    {"from": src, "to": ids[id(child)], "weight": name or None}
                )
        return {"nodes": nodes, "edges": edges}

    def capture(self, frame, event, arg):
        if frame.f_code.co_filename != self.path:
            return None
        if len(self.steps) >= 60:
            sys.settrace(None)
            return None
        if event not in ("line", "return"):
            return self.capture
        line = frame.f_lineno
        if not 1 <= line <= len(self.lines):
            return self.capture
        state: dict[str, Any] = {}
        values = []
        sequence = ""
        pointers = {}
        diagram: dict[str, Any] = {}
        for key, value in islice(frame.f_locals.items(), 64):
            if type(value).__name__ in (
                "TreeNode",
                "Node",
                "ListNode",
            ) and not key.startswith("_"):
                if not diagram:
                    diagram = self.structure(value)
                if len(state) < 10:
                    state[key[:40]] = reprlib.repr(getattr(value, "val", None))
                continue
            if key.startswith("_") or type(value) not in (
                int,
                float,
                str,
                bool,
                tuple,
                list,
                dict,
                OrderedDict,
                deque,
                set,
                type(None),
            ):
                continue
            if len(state) < 10:
                state[key[:40]] = reprlib.repr(value)[:100]
            if type(value) in (OrderedDict, deque) and value:
                sequence = key[:40]
                values = [reprlib.repr(x)[:22] for x in islice(value, 30)]
            if not sequence and type(value) in (list, tuple, str) and value:
                sequence = key[:40]
                values = [reprlib.repr(x)[:22] for x in value[:30]]
            if (
                key.lower()
                in (
                    "i",
                    "j",
                    "k",
                    "left",
                    "right",
                    "l",
                    "r",
                    "mid",
                    "lo",
                    "hi",
                    "start",
                    "end",
                    "idx",
                    "index",
                    "slow",
                    "fast",
                )
                and type(value) is int
            ):
                pointers[key] = value

        pointers = {k: v for k, v in pointers.items() if 0 <= v < len(values)}
        if event == "return" and frame.f_code.co_name != "<module>":
            state["return"] = reprlib.repr(arg)[:100]
        self.steps.append(
            {
                "label": f"Line {line} · "
                + ("Exit" if event == "return" else "Before execution"),
                "explanation": self.lines[line - 1].strip()[:160],
                "state": state,
                "sequence": sequence,
                "values": values,
                "pointers": pointers,
                **diagram,
            }
        )
        return self.capture
