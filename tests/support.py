"""Общие данные проверок ядра."""

import json
import subprocess
import sys
from pathlib import Path

from vm.loader import parse

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
CASES = json.loads((EXAMPLES / "expected.json").read_text(encoding="utf-8"))


def cli(*args, data=""):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "vm", *args], cwd=ROOT, timeout=5,
        input=data, capture_output=True, text=True, encoding="utf-8"
    )


def example(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def program(code, count=2):
    data = example("answer")
    data["functions"]["main"] = {"locals": count, "code": code}
    return parse(json.dumps(data))


def function(code, params=0, count=0):
    return {"params": params, "locals": count, "code": code}


def module(main, **functions):
    data = {"version": 2, "module": "test", "functions": {"main": main, **functions}}
    return parse(json.dumps(data))
