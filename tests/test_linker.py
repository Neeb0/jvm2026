import io
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vm.assembler import assemble
from vm.debug_console import session
from vm.debugger import Debugger
from vm.linker import link
from vm.loader import load, load_module, parse_module
from vm.machine import Machine
from vm.model import SourcePosition, VMError
from vm.verifier import verify
from .support import EXAMPLES, cli, example


def obj(text):
    return parse_module(json.dumps(assemble(text)))


def execute(program):
    output = io.StringIO()
    machine = Machine(program, stdout=output)
    for _ in range(250):
        if machine.halted:
            return output.getvalue()
        machine.step()
    raise AssertionError("Программа не завершилась за 250 шагов")


class LinkerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def build(self, source, output):
        path = self.root / output
        result = cli("assemble", EXAMPLES / source, "-o", path)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        return path

    def assert_rejected(self, paths, *parts):
        result = cli("run", *paths, data="")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("конец входного потока", result.stderr)
        for part in ("Связывание", *parts):
            self.assertIn(part, result.stderr)

    def test_M01_independent_objects(self):
        app = self.build("modules/app.asm", "приложение.json")
        raw = app.read_bytes()
        client = load_module(app)
        self.assertEqual(client.imports, {"math.fact": 1})
        self.assertEqual(client.functions["main"].code[1].operand, "math.fact")
        library = self.build("modules/math.asm", "другое имя.json")
        math = load_module(library)
        self.assertNotIn("main", math.functions)
        self.assertEqual(math.exports, {"fact"})
        self.assertEqual(math.functions["fact"].code[10].operand, "fact")

        program = link([client, math])
        self.assertEqual(program.functions["math.fact"].code[10].operand, "math.fact")
        self.assertEqual(math.functions["fact"].code[10].operand, "fact")
        self.assertEqual(verify(program)["math.fact"][10], 2)
        for n, expected in [(0, 1), (1, 1), (5, 120)]:
            result = cli("run", app, library, data=f"{n}\n")
            self.assertEqual((result.returncode, result.stdout, result.stderr),
                             (0, f"{expected}\n", ""))
        self.assertEqual(app.read_bytes(), raw)

    def test_M01_transitive_private_and_cyclic_imports(self):
        app = obj(""".module app
.import left.even 1
.func main 0 0
    PUSH 8
    CALL left.even
    PRINT
    HALT
.end""")
        left = obj(""".module left
.import right.odd 1
.export even
.func even 1 1
    LOAD 0
    JZ base
    LOAD 0
    CALL decrease
    CALL right.odd
    RET
base: PUSH 1
    RET
.end
.func decrease 1 1
    LOAD 0
    PUSH 1
    SUB
    RET
.end""")
        right = obj(""".module right
.import left.even 1
.export odd
.func odd 1 1
    LOAD 0
    JZ base
    LOAD 0
    PUSH 1
    SUB
    CALL left.even
    RET
base: PUSH 0
    RET
.end""")
        program = link([right, app, left])
        self.assertIn("left.decrease", verify(program))
        self.assertEqual(execute(program), "1\n")

    def test_M02_missing_before_first_read(self):
        app = self.build("modules/app.asm", "app.json")
        self.assert_rejected([app], "app.main[1] CALL", "app.asm:6", "math.fact", "отсутствует модуль")
        for args in [("verify", app), ("debug", app, "--input", self.root / "absent.in")]:
            result = cli(*args)
            self.assertEqual((result.returncode, result.stdout), (1, ""))
            self.assertIn("Связывание", result.stderr)
            self.assertIn("math.fact", result.stderr)
        with patch.object(Machine, "step", side_effect=AssertionError):
            with self.assertRaises(VMError) as caught:
                load(app)
        self.assertEqual(caught.exception.stage, "Связывание")
        self.assertEqual(caught.exception.location.source, SourcePosition("app.asm", 6))

    def test_M01_library_calls_export_of_application(self):
        app = obj(""".module app
.import lib.compute 0
.export value
.func main 0 0
    CALL lib.compute
    PRINT
    HALT
.end
.func value 0 0
    PUSH 21
    RET
.end""")
        lib = obj(""".module lib
.import app.value 0
.export compute
.func compute 0 0
    CALL app.value
    CALL value
    MUL
    RET
.end
.func value 0 0
    PUSH 2
    RET
.end""")
        program = link([lib, app])
        verify(program)
        self.assertEqual(execute(program), "42\n")

    def test_M02_unused_import_and_unreachable_call(self):
        unused = obj(".module app\n.import missing.f 0\n.func main 0 0\nHALT\n.end")
        with self.assertRaisesRegex(VMError, "missing.f"):
            link([unused])
        hidden = obj(".module app\n.func main 0 0\nHALT\nCALL math.fact\n.end")
        with self.assertRaisesRegex(VMError, "math.fact.*явный импорт"):
            link([hidden, obj(".module math\n.export fact\n.func fact 0 0\nPUSH 1\nRET\n.end")])

    def test_M03_visibility_and_signatures(self):
        app = self.build("modules/app.asm", "app.json")
        private = self.build("errors/private.asm", "private.json")
        self.assert_rejected([app, private], "math.fact", "не экспортируется", "app.asm:6")
        bad = self.build("errors/signature.asm", "bad.json")
        library = self.build("modules/math.asm", "math.json")
        self.assert_rejected([bad, library], "math.fact", "сигнатура", "ожидает 2", "принимает 1")
        other = obj(".module math\n.func other 0 0\nPUSH 1\nRET\n.end")
        with self.assertRaisesRegex(VMError, "math.fact не найдена"):
            link([load_module(app), other])

    def test_M03_declarations(self):
        for directive, reason in [
            (".import f 1", "полное имя"), (".import app.f 1", "собственного модуля"),
            (".import x.f -1", "число параметров"), (".import x.main 0", "точку входа"),
            (".import x.f 0\n.import x.f 1", "повтор импорта"),
            (".export main", "экспортировать main"), (".export x.f", "ФУНКЦИЯ"),
            (".export f", "неизвестной функции"), (".export f\n.export f", "повтор экспорта"),
        ]:
            with self.subTest(directive=directive), self.assertRaisesRegex(VMError, reason) as ctx:
                assemble(f".module app\n{directive}\n.func main 0 0\nHALT\n.end", "app.asm")
            self.assertEqual(ctx.exception.stage, "Сборка")
            self.assertIn("app.asm:", str(ctx.exception))
        with self.assertRaisesRegex(VMError, "вне функции"):
            assemble(".module x\n.func main 0 0\n.import math.f 1\nHALT\n.end")

    def test_M03_json_schema(self):
        for field, value in [
            ("imports", []), ("imports", {"x.f": True}), ("imports", {"x.f": 1.0}),
            ("imports", {"x.f": 65537}), ("imports", {"x.f.g": 1}),
            ("exports", {}), ("exports", ["main"]), ("exports", ["missing"]),
            ("exports", ["sub", "sub"]), ("exports", [[]]),
        ]:
            data = example("subtract")
            data[field] = value
            with self.subTest(value=value), self.assertRaises(VMError) as ctx:
                parse_module(json.dumps(data))
            self.assertEqual(ctx.exception.stage, "Загрузка")
        with self.assertRaisesRegex(VMError, "неизвестное поле"):
            parse_module(json.dumps(dict(example("answer"), exports=[])))

    def test_M04_unique_modules_and_entry(self):
        app = self.build("modules/app.asm", "app.json")
        lib = self.build("modules/math.asm", "math.json")
        duplicate = self.root / "copy.json"
        duplicate.write_bytes(lib.read_bytes())
        self.assert_rejected([app, lib, duplicate], "повтор модуля", "math", "copy.json")
        self.assert_rejected([app, app], "повтор модуля", "app")
        self.assert_rejected([lib], "main")
        self.assert_rejected([EXAMPLES / "sum.json", app, lib], "sum.main", "app.main")

    def test_M04_same_names_and_all_orders(self):
        app = obj(""".module app
.import a.value 0
.import b.value 0
.func main 0 0
    CALL a.value
    CALL b.value
    SUB
    CALL value
    ADD
    PRINT
    HALT
.end
.func value 0 0
    PUSH 10
    RET
.end""")
        template = ".module {}\n.export value\n.func value 0 0\nPUSH {}\nRET\n.end"
        a, b = obj(template.format("a", 9)), obj(template.format("b", 4))
        for order in itertools.permutations([app, a, b]):
            program = link(order)
            self.assertEqual(set(verify(program)), {"main", "value", "a.value", "b.value"})
            self.assertEqual(execute(program), "15\n")
        machine = Machine(link([app, a, b]), stdout=io.StringIO())
        debugger = Debugger(machine)
        debugger.add_breakpoint("b.value", 0)
        debugger.resume()
        self.assertEqual((machine.location().module, machine.location().function), ("b", "value"))
        self.assertEqual([frame.module for frame in machine.frames()], ["app", "b"])
        self.assertEqual(machine.frames()[0].stack, (9,))

    def test_M04_library_address_in_console(self):
        app = obj(".module a\n.import b.f 0\n.func main 0 0\nCALL b.f\nPRINT\nHALT\n.end")
        lib = obj(".module b\n.export f\n.func f 0 0\nPUSH 9\nRET\n.end")
        output, messages = io.StringIO(), io.StringIO()
        machine = Machine(link([app, lib]), stdout=output)
        commands = "break b.f:0\ncontinue\nlist\ndelete 0\nframes\ncontinue\nquit\n"
        session(machine, io.StringIO(commands), messages)
        self.assertIn("b.f[0] PUSH 9", messages.getvalue())
        self.assertRegex(messages.getvalue(), r">\* +0 +PUSH 9")
        self.assertIn("Точка удалена — b.f:0", messages.getvalue())
        self.assertIn("#1 b.f[0]", messages.getvalue())
        self.assertEqual(output.getvalue(), "9\n")

    def test_M04_library_diagnostics(self):
        app = obj(".module app\n.import math.f 0\n.func main 0 0\nCALL math.f\nPRINT\nHALT\n.end")
        for code, stage in [("ADD", "Верификация"), ("PUSH 9\nPUSH 0\nDIV", "Исполнение")]:
            text = f".module math\n.export f\n.func f 0 0\n{code}\nRET\n.end"
            lib = parse_module(json.dumps(assemble(text, "lib.asm")), "lib.json")
            program = link([app, lib])
            with self.subTest(stage=stage), self.assertRaises(VMError) as ctx:
                verify(program)
                execute(program)
            self.assertEqual(ctx.exception.stage, stage)
            where = ctx.exception.location
            self.assertEqual((where.module, where.function, where.path), ("math", "f", "lib.json"))
            self.assertEqual(where.source, SourcePosition("lib.asm", 4 + where.index))
