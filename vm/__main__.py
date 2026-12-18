"""Сборка и запуск программ из консоли."""

import sys

from .assembler import assemble_file
from .debug_console import session
from .loader import load
from .machine import Machine
from .model import Location, VMError
from .verifier import verify


USAGE = ("Сборка программы — python3 -m vm assemble ФАЙЛ.asm -o ФАЙЛ.json\n"
         "Запуск программы — python3 -m vm run ФАЙЛ.json [БИБЛИОТЕКА.json ...]\n"
         "Проверка без запуска — python3 -m vm verify ФАЙЛ.json [БИБЛИОТЕКА.json ...]\n"
         "Отладка — python3 -m vm debug ФАЙЛ.json [БИБЛИОТЕКА.json ...] [--input ФАЙЛ.in]")


class _ConsoleInput:
    def readline(self):
        print("READ — введите целое число", file=sys.stderr, flush=True)
        return sys.stdin.readline()


def _debug(program, input_path):
    if input_path is None:
        session(Machine(program, stdin=_ConsoleInput()), sys.stdin, sys.stderr)
        return
    try:
        data = open(input_path, encoding="utf-8")
    except OSError as exc:
        raise VMError("Отладчик", f"не удалось открыть ввод (код ОС {exc.errno})",
                      Location(input_path)) from None
    with data:
        session(Machine(program, stdin=data), sys.stdin, sys.stderr)


def main(args: list[str]) -> int:
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    try:
        if len(args) == 4 and args[0] == "assemble" and args[2] == "-o":
            assemble_file(args[1], args[3])
            return 0
        if len(args) < 2 or args[0] not in ("run", "verify", "debug"):
            print(USAGE, file=sys.stderr)
            return 2
        paths = args[1:]
        input_path = None
        if args[0] == "debug" and len(paths) >= 3 and paths[-2] == "--input":
            input_path = paths[-1]
            paths = paths[:-2]
        if any(path.startswith("--") for path in paths):
            print(USAGE, file=sys.stderr)
            return 2
        program = load(*paths)
        verify(program)
        if args[0] == "verify":
            print(f"Проверка пройдена — {program.module}", file=sys.stderr)
        elif args[0] == "debug":
            _debug(program, input_path)
        else:
            Machine(program).run()
    except VMError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
