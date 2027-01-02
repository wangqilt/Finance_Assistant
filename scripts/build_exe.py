from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

PREREQS = (
    "frontend/dist/index.html",
    "backend/static/m.html",
    "config/config.toml",
    "config/column_mapping.yaml",
    "config/secrets.env.example",
)


def missing_prereqs(root: Path) -> list[str]:
    root = Path(root)
    return [f"缺少 {rel}" for rel in PREREQS if not (root / rel).exists()]


def build_command(
    python: str,
    spec: Path,
    distpath: Path,
    workpath: Path,
) -> list[str]:
    return [
        python,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(distpath),
        "--workpath",
        str(workpath),
        str(spec),
    ]


def _safe_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    parser = argparse.ArgumentParser(description="构建 FinanceAssistant Windows 便携可执行程序")
    parser.add_argument("--onefile", action="store_true", help="构建单文件 exe（默认 onedir）")
    args = parser.parse_args(argv)

    root = Path(__file__).resolve().parents[1]
    missing = missing_prereqs(root)
    if missing:
        for item in missing:
            print(item, file=sys.stderr)
        print("请先构建前端（cd frontend && npm install && npm run build）并确认配置文件存在。", file=sys.stderr)
        return 1

    spec = root / "exe_packaging" / "FinanceAssistant.spec"
    distpath = root / "release"
    workpath = root / "build"
    portable = distpath / "FinanceAssistant"
    # PyInstaller 的 --noconfirm 会先移除整个旧的 onedir 目录。
    if not args.onefile and portable.is_dir() and any(
        item.name not in {"FinanceAssistant.exe", "_internal"} for item in portable.iterdir()
    ):
        print(f"发布目录含运行配置、数据或其它文件，请先备份并移走旧目录：{portable}", file=sys.stderr)
        return 1
    env = os.environ.copy()
    env["FINANCE_ONE_FILE"] = "1" if args.onefile else "0"

    cmd = build_command(sys.executable, spec, distpath, workpath)
    completed = subprocess.run(cmd, cwd=root, env=env)
    if completed.returncode != 0:
        print(f"PyInstaller 构建失败（退出码 {completed.returncode}）", file=sys.stderr)
        return completed.returncode

    if args.onefile:
        print(f"已生成单文件 EXE: {distpath / 'FinanceAssistant.exe'}")
    else:
        print(f"已生成便携目录: {distpath / 'FinanceAssistant' / 'FinanceAssistant.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
