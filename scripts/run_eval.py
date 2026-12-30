from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from backend.config import ConfigError, load_settings
from backend.invoice.eval import format_report_markdown, run_eval
from backend.invoice.ocr import CachedOcrEngine, RapidOcrEngine
from backend.providers.openai_compat import OpenAICompatProvider


def _load_cases(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return [{"image": image, "expected": expected} for image, expected in data.items()]
    raise ValueError("gold.json 必须是列表或 {image: expected} 映射")


def main(argv: list[str] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(description="对发票评测集运行字段准确率评测")
    parser.add_argument("--cases", default=str(settings.eval_dir / "cases" / "gold.json"))
    parser.add_argument("--images", default=str(settings.eval_dir / "cases"))
    parser.add_argument("--profiles", default=settings.active_profile)
    parser.add_argument("--out", default=str(settings.eval_dir / "reports"))
    args = parser.parse_args(argv)

    cases_path = Path(args.cases)
    if not cases_path.exists():
        print(f"找不到评测集: {cases_path}")
        return 1
    cases = _load_cases(cases_path)
    images_dir = Path(args.images)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    profile_names = [name.strip() for name in args.profiles.split(",") if name.strip()]
    ocr = CachedOcrEngine(RapidOcrEngine(), settings.root / "data" / "ocr_cache")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    for name in profile_names:
        profile = settings.profiles.get(name)
        if profile is None:
            print(f"未知 profile: {name}")
            return 1
        try:
            api_key = settings.model_copy(update={"active_profile": name}).api_key()
        except ConfigError as exc:
            print(f"profile {name} 无法读取 API Key: {exc}")
            return 1
        provider = OpenAICompatProvider(profile.base_url, api_key, profile.model)
        report = run_eval(cases, provider, ocr, images_dir)
        report.profile = name
        out_path = out_dir / f"{name}-{stamp}.json"
        out_path.write_text(
            json.dumps(asdict(report), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(format_report_markdown(report))
        print()
        print(f"报告已写入: {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
