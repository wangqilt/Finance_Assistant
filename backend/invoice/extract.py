from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from backend.invoice.schema import FIELD_LABELS, InvoiceRecord
from backend.providers.openai_compat import parse_model_object


@dataclass
class ExtractionResult:
    record: InvoiceRecord
    error: str | None
    raw_text: str


def build_extraction_prompt(ocr_text: str) -> str:
    fields = "\n".join(f"- {name}: {label}" for name, label in FIELD_LABELS.items())
    return f"""你是发票信息抽取器。请从下面的 OCR 文本中抽取发票字段，并只输出一个 JSON 对象，不要输出解释或其它文字。

要求：
1. 键必须是以下 13 个英文字段之一；缺失的字段填 null。
2. 不得编造：OCR 文本里没有的字段必须填 null，不要猜测。
3. 金额按数字输出（两位小数），日期按 YYYY-MM-DD 输出，税率用百分比字符串（如 "13%"），项目名称多行用 ; 连接。
4. 如果内容明显不是发票（如收据、截图、空白页），所有字段都填 null。

字段说明：
{fields}

OCR 文本：
{ocr_text}
"""


def _strip_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def extract_invoice(
    ocr_text: str,
    provider: Any,
    max_retries: int = 1,
) -> ExtractionResult:
    if not ocr_text.strip():
        return ExtractionResult(InvoiceRecord(), "未识别到发票字段：OCR 文本为空", "")
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": build_extraction_prompt(ocr_text)}
    ]
    last_error = ""
    raw_text = ""

    for attempt in range(max_retries + 1):
        reply = provider.chat(messages, tools=None)
        raw_text = reply.content or ""
        try:
            record = InvoiceRecord.model_validate(parse_model_object(_strip_fences(raw_text)))
            if all(value is None or value == "" for value in record.model_dump().values()):
                return ExtractionResult(record, "未识别到发票字段", raw_text)
            return ExtractionResult(record=record, error=None, raw_text=raw_text)
        except ValueError as exc:
            last_error = str(exc)
            if attempt < max_retries:
                messages.append({"role": "assistant", "content": raw_text})
                messages.append(
                    {
                        "role": "user",
                        "content": f"上次输出不合法（{last_error}）。请只输出符合字段要求的 JSON 对象，缺失填 null。",
                    }
                )

    return ExtractionResult(
        record=InvoiceRecord(),
        error=f"抽取失败: {last_error}",
        raw_text=raw_text,
    )
