"""
Модуль сборки проекта PyInstaller.
Запускает две команды последовательно.

Использование в консоли:
    python build.py
"""

import subprocess
import sys
import time
from pathlib import Path

# Список команд для последовательного выполнения
# Каждая команда — список аргументов (без "pyinstaller", т.к. вызываем через python -m PyInstaller)
COMMANDS = [
    [
        "--windowed",
        "--onefile",
        "--name", "XOR^2",
        "main.py",
        "--icon=add/xor.ico",
    ],
    [
        "--windowed",
        "--onefile",
        "--name", "XOR^2_dev",
        "main_dev.py",
        "--icon=add/xor.ico",
    ],
]


def run_command(args: list[str]) -> None:
    """Запускает одну команду PyInstaller через python -m PyInstaller."""
    cmd = [sys.executable, "-m", "PyInstaller", *args]
    print("\n" + "=" * 70)
    print("Запуск:", " ".join(cmd))
    print("=" * 70)

    start = time.perf_counter()
    result = subprocess.run(cmd, cwd=Path(__file__).parent)

    elapsed = time.perf_counter() - start
    if result.returncode != 0:
        print(f"\n[ОШИБКА] Команда завершилась с кодом {result.returncode} "
              f"за {elapsed:.2f} сек.")
        sys.exit(result.returncode)

    print(f"\n[OK] Готово за {elapsed:.2f} сек.")


def main() -> None:
    total_start = time.perf_counter()
    for i, args in enumerate(COMMANDS, start=1):
        print(f"\n>>> Сборка {i}/{len(COMMANDS)}")
        run_command(args)

    total = time.perf_counter() - total_start
    print("\n" + "=" * 70)
    print(f"Все сборки успешно завершены за {total:.2f} сек.")
    print("=" * 70)


if __name__ == "__main__":
    main()