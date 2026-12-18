import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vm.assembler import assemble, assemble_file
from vm.isa import Op
from vm.loader import load, parse
from vm.model import SourcePosition, VMError
from .support import CASES, EXAMPLES, cli, example


ASM = EXAMPLES / "asm"


def source(body):
    return f".module test\n.func main 0 1\n{body}\n.end\n"


class AssemblerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.output = self.root / "программа 1.json"

    def assert_cli_ok(self, *args, data="", expected=""):
        result = cli(*args, data=data)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, expected, ""))

    def test_A01_reference_code(self):
        for name in ("sum", "min", "subtract", "factorial"):
            with self.subTest(name=name):
                path = ASM / f"{name}.asm"
                text = path.read_text(encoding="utf-8")
                obj = assemble(text, path.name)
                self.assertEqual(obj["version"], 2)
                expected = example(name)
                self.assertEqual(obj["module"], expected["module"])
                self.assertEqual(obj["functions"].keys(), expected["functions"].keys())
                for key, body in obj["functions"].items():
                    original = expected["functions"][key]
                    self.assertEqual(body["params"], original.get("params", 0))
                    self.assertEqual(body["locals"], original["locals"])
                    self.assertEqual(body["code"], original["code"])
                    lines = body["source"]["lines"]
                    self.assertEqual(len(lines), len(body["code"]))
                    for line, row in zip(lines, body["code"]):
                        self.assertIn(Op(row[0]).name, text.splitlines()[line - 1])

    def test_A01_all_mnemonics(self):
        text = source("""start: push -7 ; комментарий
    PUSH +3
    DIV
    STORE 0
    LOAD 0
    PUSH 2
    MOD
    PUSH 1
    EQ
    JZ start
    HALT""")
        obj = assemble(text)
        rows = obj["functions"]["main"]["code"]
        self.assertEqual(rows, [[1, -7], [1, 3], [7], [3, 0], [2, 0],
                                [1, 2], [8], [1, 1], [9], [12, 0], [15]])
        codes = {row[0] for row in rows}
        for path in ASM.glob("*.asm"):
            module = assemble(path.read_text(encoding="utf-8"))
            for fn in module["functions"].values():
                codes.update(row[0] for row in fn["code"])
        self.assertEqual(codes, set(Op))

    def test_A02_run_without_source(self):
        for name, data, expected in (("sum", "5\n", "15\n"), ("subtract", "", "5\n")):
            with self.subTest(name=name):
                dest = self.root / name
                dest.mkdir()
                with tempfile.TemporaryDirectory() as work:
                    path = Path(work) / "перенос.asm"
                    shutil.copyfile(ASM / f"{name}.asm", path)
                    built = Path(work) / "program.json"
                    self.assert_cli_ok("assemble", path, "-o", built)
                    moved = dest / "moved.json"
                    built.replace(moved)
                self.assertFalse(path.exists())
                self.assertEqual(list(dest.iterdir()), [moved])
                self.assertEqual(load(moved).main.code[0].source.file, "перенос.asm")
                self.assert_cli_ok("run", moved, data=data, expected=expected)

    def test_A03_diagnostics_and_output(self):
        path = self.root / "bad.asm"
        for body, line, reason in [
            ("BAD", 3, "неизвестная инструкция"),
            ("ADD 1", 3, "операндов"),
            ("PUSH", 3, "операндов"),
            ("a: PUSH 3\n# пусто\na: PRINT", 5, "повторная метка"),
            ("\n JMP lost", 4, "неизвестная метка"),
            ("JMP done\ndone:\n# конец", 4, "после последней метки"),
        ]:
            with self.subTest(body=body):
                path.write_text(source(body), encoding="utf-8")
                result = cli("assemble", path, "-o", self.output)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertNotIn("Traceback", result.stderr)
                for part in ("Сборка", "test.main", f"{path}:{line}", reason):
                    self.assertIn(part, result.stderr)
                self.assertFalse(self.output.exists())

        assemble_file(ASM / "subtract.asm", self.output)
        before = self.output.read_bytes()
        with self.assertRaisesRegex(VMError, "метка"):
            assemble_file(EXAMPLES / "errors/label.asm", self.output)
        self.assertEqual(self.output.read_bytes(), before)

    def test_A03_declarations_and_operands(self):
        for text, reason in [
            ("", "отсутствует .module"),
            (".module test", "нет объявлений"),
            (".module test\n.module other", "повторное"),
            (".module test\nHALT", "внутри .func"),
            (".module test\n.func main 0 0\nHALT", "отсутствует .end"),
            (source(""), "пустая функция"),
            (source(".func inner 0 0"), "требуется .end"),
            (source("HALT") + ".func main 0 0\nHALT\n.end", "повторное"),
            (source("HALT").replace("main 0 1", "main 1 1"), "не принимает"),
            (source("HALT").replace("main 0 1", "f 2 1"), "params"),
            (source("HALT").replace("main 0 1", "main 0 65537"), "locals"),
            (source("0a: HALT"), "имя метки"),
            (source("JMP end\nend:"), "после последней метки"),
            (source("CALL main"), "нельзя вызвать main"),
            (source("CALL missing"), "неизвестная функция"),
            (source("CALL bad.name.more"), "неизвестная функция"),
            (source("LOAD -1"), "индекс ячейки"),
            (source("STORE 1"), "индекс ячейки"),
            (source("PUSH 1.5"), "целое число"),
            (source("PUSH 1_000"), "целое число"),
        ]:
            with self.subTest(text=text), self.assertRaisesRegex(VMError, reason) as caught:
                assemble(text)
            self.assertEqual(caught.exception.stage, "Сборка")
            self.assertGreaterEqual(caught.exception.location.source.line, 1)

    def test_A03_file_errors(self):
        path = self.root / "input.asm"
        with self.assertRaisesRegex(VMError, "файл не найден"):
            assemble_file(path, self.output)
        path.write_bytes(b"\xff")
        with self.assertRaisesRegex(VMError, "UTF-8"):
            assemble_file(path, self.output)
        path.write_text(source("HALT"), encoding="utf-8-sig")
        before = path.read_bytes()
        with self.assertRaisesRegex(VMError, "совпадают"):
            assemble_file(path, path)
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaisesRegex(VMError, "ошибка записи"):
            assemble_file(path, self.root / "missing" / "out.json")
        with patch("vm.assembler.json.dump", side_effect=OSError("ошибка диска")):
            with self.assertRaisesRegex(VMError, "ошибка записи"):
                assemble_file(path, self.output)
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertEqual(cli("assemble", path).returncode, 2)
        self.assertEqual(cli("assemble", path, "-x", self.output).returncode, 2)
        self.assertFalse(self.output.exists())

    def test_A04_local_labels(self):
        text = """.module test
.func main 0 0
    JMP next
next: CALL f
    PRINT
    HALT
.end
.func f 0 0
    PUSH 1
    JMP next
next:
    RET
.end"""
        obj = assemble(text)
        program = parse(json.dumps(obj))
        self.assertEqual(program.main.code[0].operand, 1)
        self.assertEqual(program.functions["f"].code[1].operand, 2)
        self.assertEqual(program.functions["f"].code[2].source, SourcePosition("input.asm", 12))
        with self.assertRaisesRegex(VMError, r"test.main\[0\] JMP.*:3.*неизвестная метка"):
            assemble(text.replace("next: CALL", "CALL"))

    def test_A04_positions_in_diagnostics(self):
        assemble_file(EXAMPLES / "errors/division.asm", self.output)
        result = cli("run", self.output, data="0\n")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("division.main[2] DIV division.asm:5", result.stderr)
        self.assertIn("деление на ноль", result.stderr)
        obj = json.loads(self.output.read_text(encoding="utf-8"))
        obj["functions"]["main"]["code"][2] = [11, -1]
        with self.assertRaisesRegex(VMError, r"JMP division.asm:5.*адрес перехода"):
            parse(json.dumps(obj))

    def test_A04_invalid_positions(self):
        obj = assemble(source("HALT"))
        for bad in (None, {}, {"file": "", "lines": [1]}, {"file": 1, "lines": [1]},
                    {"file": "x", "lines": [False]}, {"file": "x", "lines": [0]},
                    {"file": "x", "lines": []}, {"file": "x", "lines": [1, 2]}):
            obj["functions"]["main"]["source"] = bad
            with self.subTest(source=bad), self.assertRaises(VMError):
                parse(json.dumps(obj))
        original = example("answer")
        original["functions"]["main"]["source"] = {"file": "x", "lines": [1, 2, 3]}
        with self.assertRaisesRegex(VMError, "неизвестное поле"):
            parse(json.dumps(original))

    def test_A05_functions_and_regression(self):
        for name, cases in (("subtract", [("", "5\n")]), ("factorial", [("5", "120\n")]),
                            ("sum", CASES["sum"]), ("min", CASES["min"])):
            with self.subTest(name=name):
                self.assert_cli_ok("assemble", ASM / f"{name}.asm", "-o", self.output)
                for data, expected in cases:
                    self.assert_cli_ok("run", self.output, data=data, expected=expected)

    def test_A05_symbolic_reference(self):
        obj = assemble(source("READ\nCALL math.fact\nPRINT\nHALT"))
        self.assertEqual(obj["functions"]["main"]["code"][1], [16, "math.fact"])
        with self.assertRaisesRegex(VMError, r"CALL input.asm:4.*math.fact.*связывания"):
            parse(json.dumps(obj))
        library = assemble(".module math\n.func one 0 0\nPUSH 1\nRET\n.end")
        self.assertEqual(set(library["functions"]), {"one"})
        with self.assertRaisesRegex(VMError, "main"):
            parse(json.dumps(library))
