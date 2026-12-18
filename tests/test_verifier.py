import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vm.loader import load
from vm.machine import Machine
from vm.model import VMError
from vm.verifier import verify
from .support import EXAMPLES, cli, example, function, module, program


class VerifierTests(unittest.TestCase):
    def test_V01_no_execution(self):
        for name in ("min", "sum", "factorial", "subtract"):
            path = EXAMPLES / f"{name}.json"
            with self.subTest(name=name), patch("sys.stdin", io.StringIO("7")) as stream, \
                    patch.object(Machine, "step", side_effect=AssertionError):
                loaded = load(path)
                heights = verify(loaded)
                self.assertEqual(stream.tell(), 0)
                self.assertEqual(set(heights), set(loaded.functions))
                for entry in heights.values():
                    self.assertEqual(entry[0], 0)
                result = cli("verify", path)
                self.assertEqual((result.returncode, result.stdout), (0, ""))
                self.assertIn("Проверка пройдена", result.stderr)

    def test_V01_only_reachable_instructions(self):
        # Обход от входа каждой функции, без продолжения после JMP, HALT и RET.
        main = function([[11, 2], [4], [15], [14]])
        unused = function([[1, 1], [17], [4]])
        self.assertEqual(verify(module(main, f=unused)),
                         {"main": {0: 0, 2: 0}, "f": {0: 0, 1: 1}})
        with self.assertRaisesRegex(VMError, r"test.f\[0\] PRINT"):
            verify(module(main, f=function([[14], [17]])))

    def test_V02_hidden_underflow(self):
        path = EXAMPLES / "errors/branch.json"
        out = io.StringIO()
        Machine(load(path), stdin=io.StringIO("1"), stdout=out).run()
        self.assertEqual(out.getvalue(), "42\n")
        for command in ("verify", "run"):
            result = cli(command, path)
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            for part in ("Верификация", str(path), "bad_branch.main[6] ADD", "нужно 2, есть 1"):
                self.assertIn(part, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        with self.assertRaisesRegex(VMError, r"main\[2\] PRINT"):
            verify(program([[1, 0], [12, 3], [14], [15]]))

    def test_V03_merge(self):
        with self.assertRaisesRegex(VMError, r"main\[3\] PRINT.*конфликт высот.*0 и 1"):
            verify(load(EXAMPLES / "errors/merge.json"))
        fixed = program([[13], [12, 4], [1, 42], [11, 5], [1, 7], [14], [15]])
        self.assertEqual(verify(fixed)["main"][5], 1)
        for value, expected in [("1", "42\n"), ("0", "7\n")]:
            out = io.StringIO()
            Machine(fixed, stdin=io.StringIO(value), stdout=out).run()
            self.assertEqual(out.getvalue(), expected)

    def test_V04_back_edge(self):
        # Ограничение времени даёт cli(). Бесконечный цикл с постоянной
        # высотой допустим, а лишний PUSH конфликтует с высотой на входе.
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "loop.json"
            data = example("answer")
            for code, status in [([[11, 0]], 0), ([[1, 3], [11, 0]], 1)]:
                data["functions"]["main"]["code"] = code
                path.write_text(json.dumps(data), encoding="utf-8")
                result = cli("verify", path)
                self.assertEqual((result.returncode, result.stdout), (status, ""))
                if status:
                    self.assertIn("main[0] PUSH", result.stderr)
                    self.assertIn("конфликт высот", result.stderr)

    def test_V05_call_effects(self):
        heights = verify(load(EXAMPLES / "subtract.json"))
        self.assertEqual(heights["main"], {0: 0, 1: 1, 2: 2, 3: 1, 4: 0})
        self.assertEqual(heights["sub"], {0: 0, 1: 1, 2: 2, 3: 1})
        zero = module(function([[1, 9], [16, "f"], [4], [14], [15]]),
                      f=function([[1, 7], [17]]))
        self.assertEqual(verify(zero)["main"][2], 2)
        with self.assertRaisesRegex(VMError, "CALL.*аргументов для sub.*нужно 2, есть 1"):
            verify(module(function([[1, 9], [16, "sub"], [15]]),
                          sub=function([[2, 0], [17]], 2, 2)))

    def test_V05_invalid_endings(self):
        for code, reason in [
            ([[17]], "RET.*HALT"), ([[1, 2], [15]], "HALT.*пустого"),
            ([[13], [12, 0]], "JZ.*без HALT"),
        ]:
            with self.subTest(code=code), self.assertRaisesRegex(VMError, reason):
                verify(module(function(code)))
        for code, reason in [
            ([[17]], "RET.*ровно один"), ([[1, 1], [1, 2], [17]], "RET.*ровно один"),
            ([[15]], "HALT.*RET"), ([[1, 3]], "PUSH.*без RET"),
        ]:
            with self.subTest(code=code), self.assertRaisesRegex(VMError, reason):
                verify(module(function([[15]]), f=function(code)))

    def test_V05_runtime_checks_remain(self):
        loaded = load(EXAMPLES / "errors/division.json")
        verify(loaded)
        with self.assertRaisesRegex(VMError, "Исполнение.*деление на ноль"):
            Machine(loaded, stdin=io.StringIO("0")).run()
        with self.assertRaisesRegex(VMError, "Исполнение.*не хватает"):
            Machine(program([[14]])).step()
