"""Проверки всей цепочки через консоль. Каждый вызов запускает новый процесс."""

import shutil
import tempfile
import unittest
from pathlib import Path

from .support import EXAMPLES, cli


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="vm integration ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.app = self.build("modules/app.asm")
        self.lib = self.build("modules/math.asm")
        self.input = EXAMPLES / "factorial.in"

    def build(self, relative):
        # Каждый исходник доступен только при своей сборке.
        with tempfile.TemporaryDirectory() as source:
            path = Path(shutil.copy(EXAMPLES / relative, source))
            output = self.root / path.with_suffix(".json").name
            result = cli("assemble", path, "-o", output)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
            return output

    def run_factorial(self):
        result = cli("run", self.app, self.lib, data=self.input.read_text(encoding="utf-8"))
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "120\n", ""))

    def test_R01_modules_from_source_to_debugger(self):
        original = (self.app.read_bytes(), self.lib.read_bytes())
        checked = cli("verify", self.app, self.lib)
        self.assertEqual((checked.returncode, checked.stdout), (0, ""))
        self.assertIn("Проверка пройдена — app", checked.stderr)
        self.run_factorial()
        script = (EXAMPLES / "modules/factorial.dbg").read_text(encoding="utf-8")
        debug = cli("debug", self.app, self.lib, "--input", self.input, data=script)
        self.assertEqual((debug.returncode, debug.stdout), (0, "120\n"), debug.stderr)
        self.assertEqual(debug.stderr.count("Остановка —"), 2)
        self.assertNotIn("Отладчик — неизвестная", debug.stderr)
        expected = [
            "math.fact[0] LOAD 0 math.asm:6",
            "#0 app.main[2] ячейки [] стек []",
            "#1 math.fact[11] ячейки [5] стек [5]",
            "#2 math.fact[0] ячейки [4] стек []",
            "Стек [4]", "math.fact[11] MUL math.asm:18", "Стек [5, 24]",
            "app.main[2] PRINT app.asm:7", "Стек [120]", "app.main[3] HALT",
        ]
        remaining = debug.stderr
        for marker in expected:
            self.assertIn(marker, remaining)
            remaining = remaining.split(marker, 1)[1]
        self.assertEqual((self.app.read_bytes(), self.lib.read_bytes()), original)

    def test_R02_failures_and_recovery(self):
        bad_lib = self.build("errors/math_merge.asm")
        division = self.build("errors/division.asm")
        label = EXAMPLES / "errors/label.asm"
        original = self.lib.read_bytes()
        for args, data, stage, source, reason in [
            (("assemble", label, "-o", self.lib), "", "Сборка", "label.asm:3", "метка"),
            (("run", self.app), "", "Связывание", "app.asm:6", "math.fact"),
            (("run", self.app, bad_lib), "", "Верификация", "math_merge.asm:10", "конфликт высот"),
            (("run", division), "0\n", "Исполнение", "division.asm:5", "деление на ноль"),
        ]:
            with self.subTest(stage=stage):
                result = cli(*args, data=data)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertTrue(result.stderr.startswith(stage), result.stderr)
                self.assertIn(source, result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertNotIn("конец входного потока", result.stderr)
                self.assertEqual(self.lib.read_bytes(), original)
                self.run_factorial()
        result = cli("run", division, data="3\n")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "14\n", ""))
