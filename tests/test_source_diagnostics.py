import tempfile
import unittest
from pathlib import Path

from .support import EXAMPLES, cli


class SourceDiagnosticsTests(unittest.TestCase):
    def test_verify_after_removing_source(self):
        source = """.module sample
.func main 0 1
    READ
    JZ print
    PUSH 7
    STORE 0
print:
    LOAD 0
    PRINT
    HALT
.end
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.json"
            with tempfile.TemporaryDirectory() as src:
                asm = Path(src) / "sample.asm"
                asm.write_text(source, encoding="utf-8")
                result = cli("assemble", asm, "-o", path)
                self.assertEqual(result.returncode, 0, result.stderr)
            for command in ("verify", "run", "debug"):
                result = cli(command, path)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn("Верификация", result.stderr)
                self.assertIn("sample.main[4] LOAD sample.asm:8", result.stderr)
                self.assertIn("ячейку 0", result.stderr)

    def test_debug_assembled_factorial(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "factorial.json"
            built = cli("assemble", EXAMPLES / "asm/factorial.asm", "-o", path)
            self.assertEqual(built.returncode, 0, built.stderr)
            checked = cli("verify", path)
            self.assertEqual((checked.returncode, checked.stdout), (0, ""))
            commands = (EXAMPLES / "navigation.dbg").read_text(encoding="utf-8")
            result = cli("debug", path, "--input", EXAMPLES / "factorial.in", data=commands)
            self.assertEqual((result.returncode, result.stdout), (0, "120\n"))
            self.assertIn("factorial.fact[10] CALL fact factorial.asm:22", result.stderr)
            self.assertIn("CALL fact  factorial.asm:22", result.stderr)
            self.assertIn("factorial.fact[11] MUL factorial.asm:23", result.stderr)
            self.assertIn("factorial.main[2] PRINT factorial.asm:5", result.stderr)
