"""Child process that calls the user's function, one JSON line per case.

This file runs under the user's interpreter, where Assayer is not installed. It must use only
the standard library and must not import assayer.

Usage: python worker.py <project_root> <module> <function>
Request:  {"input": ...}
Response: {"output": str, "latency_ms": int} or {"error": str, "latency_ms": int},
          or {"refused": str} if the target is not allowed to run at all.
"""

from __future__ import annotations

import os
import sys

# Running by path puts this file's directory first on sys.path, which would let Assayer's
# modules shadow the user's. Replace it before importing anything else.
if __name__ == "__main__":
    sys.path[0] = sys.argv[1]

import importlib
import importlib.util
import json
import time
from collections.abc import Callable
from typing import Any


class Refused(Exception):
    pass


def check_allowed(module: str, root: str) -> None:
    """Refuse modules from outside the project. Runs before any of their code does."""
    top = module.split(".")[0]
    if top in getattr(sys, "stdlib_module_names", sys.builtin_module_names):
        raise Refused(f"module '{top}' belongs to the standard library, not the project")
    spec = importlib.util.find_spec(top)
    if spec is None:
        return  # Importing it will report ModuleNotFoundError for the case.
    if spec.submodule_search_locations is not None:
        locations = list(spec.submodule_search_locations)
    else:
        locations = [spec.origin or ""]
    base = os.path.normcase(os.path.realpath(root))
    for location in locations:
        path = os.path.normcase(os.path.realpath(location))
        inside = path == base or path.startswith(base.rstrip(os.sep) + os.sep)
        parts = path[len(base) :].split(os.sep)
        if not inside or "site-packages" in parts or "dist-packages" in parts:
            raise Refused(f"module '{top}' is not part of the project ({location})")


def describe(exc: BaseException) -> str:
    text = str(exc)
    return f"{type(exc).__name__}: {text}" if text else type(exc).__name__


def main() -> None:
    root, module, function = sys.argv[1:4]

    # Keep the protocol on private descriptors. The user's code gets an empty stdin, and its
    # prints go to stderr, including those of any process it starts.
    requests = os.fdopen(os.dup(0), "rb")
    responses = os.fdopen(os.dup(1), "wb")
    devnull = os.open(os.devnull, os.O_RDONLY)
    os.dup2(devnull, 0)
    os.close(devnull)
    os.dup2(2, 1)

    target: Callable[[Any], Any] | None = None
    load_error: str | None = None
    for line in requests:
        value = json.loads(line)["input"]
        response: dict[str, Any] = {}
        start = time.perf_counter()
        try:
            if target is None and load_error is None:
                try:
                    check_allowed(module, root)
                    target = getattr(importlib.import_module(module), function)
                except Refused:
                    raise
                except BaseException as exc:
                    load_error = describe(exc)
                start = time.perf_counter()  # Do not charge the import to the first case.
            if target is None:
                response["error"] = load_error
            else:
                output = target(value)
                if isinstance(output, str):
                    response["output"] = output
                else:
                    response["error"] = f"TypeError: expected str, got {type(output).__name__}"
        except Refused as exc:
            response = {"refused": str(exc)}
        except BaseException as exc:  # Including SystemExit: it must not end the run.
            response = {"error": describe(exc)}
        response["latency_ms"] = round((time.perf_counter() - start) * 1000)
        responses.write(json.dumps(response).encode("ascii") + b"\n")
        responses.flush()


if __name__ == "__main__":
    main()
