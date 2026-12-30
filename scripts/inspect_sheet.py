from __future__ import annotations

import argparse
import sys
from pathlib import Path

from backend.config import ConfigError, load_settings
from backend.invoice.sheet import LedgerAudit, audit_workbook


def _icon(flag: bool, blocked: bool = False) -> str:
    if not flag:
        return "✅"
    return "⛔" if blocked else "⚠️"


def format_audit(path: Path, audit: LedgerAudit) -> str:
    lines = [
        f"文件: {path}",
        "",
        "审计项:",
        f"  {_icon(audit.has_macros, blocked=True)} 宏（.xlsm）",
        f"  {_icon(audit.has_charts, blocked=True)} 图表",
        f"  {_icon(audit.has_images, blocked=True)} 图片",
        f"  {_icon(audit.has_pivot, blocked=True)} 透视表",
        f"  {_icon(audit.has_external_links)} 外部链接",
        f"  {_icon(audit.has_merged_cells)} 合并单元格",
        f"  {_icon(audit.has_formulas)} 公式",
        f"  {_icon(audit.has_data_validation)} 数据验证",
        f"  {_icon(audit.has_conditional_formatting)} 条件格式",
    ]
    if audit.warnings:
        lines.append("")
        lines.append("警告明细:")
        lines.extend(f"  - {warning}" for warning in audit.warnings)
    lines.append("")
    if audit.blocked_reasons:
        lines.append("⛔ 结论：拒绝写入")
        lines.extend(f"  原因: {reason}" for reason in audit.blocked_reasons)
        lines.append("  建议: 请另存为纯数据副本（仅保留数据，无图表/宏/透视表/图片）后再写入。")
    else:
        lines.append("✅ 结论：可以写入")
        if audit.warnings:
            lines.append("  注意: 台账含合并单元格或公式，写入前请确认备份并留意位置。")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查 Excel 台账是否适合 openpyxl 写入")
    parser.add_argument("--path", help="台账 xlsx 路径；省略时读取 config/config.toml 的 sheet.path")
    args = parser.parse_args(argv)

    if args.path:
        path = Path(args.path)
    else:
        try:
            settings = load_settings()
        except ConfigError as exc:
            print(f"无法读取配置: {exc}", file=sys.stderr)
            return 1
        if not settings.sheet_path:
            print("请用 --path 指定台账文件，或在 config/config.toml 的 [sheet] path 配置台账路径")
            return 1
        path = Path(settings.sheet_path)

    if not path.exists():
        print(f"台账文件不存在: {path}", file=sys.stderr)
        return 1

    try:
        audit = audit_workbook(path)
    except Exception as exc:
        print(f"无法读取台账: {exc}", file=sys.stderr)
        return 1

    print(format_audit(path, audit))
    return 2 if audit.blocked_reasons else 0


if __name__ == "__main__":
    raise SystemExit(main())
