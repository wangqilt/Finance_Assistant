class ScriptedProvider:
    """按顺序返回预设 ChatReply；calls 记录被调用次数。"""

    def __init__(self, replies):
        self._replies = list(replies)
        self.calls = 0

    def chat(self, messages, tools=None):
        reply = self._replies[min(self.calls, len(self._replies) - 1)]
        self.calls += 1
        return reply


class FakeEngine:
    def __init__(self, lines=None):
        self.lines = lines or ["发票号码 12345678"]
        self.calls = 0

    def recognize(self, image_path):
        self.calls += 1
        return list(self.lines)


def _make_ledger(path, rows=()):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["发票号码", "发票代码", "开票日期", "销售方", "金额(不含税)", "税额", "价税合计"])
    for row in rows:
        ws.append(list(row))
    wb.save(path)
    return path


def _default_mapping_file(tmp_path):
    path = tmp_path / "mapping.yaml"
    path.write_text(
        "invoice_number: 发票号码\n"
        "invoice_code: 发票代码\n"
        "issue_date: 开票日期\n"
        "seller_name: 销售方\n"
        "amount_excl_tax: 金额(不含税)\n"
        "tax_amount: 税额\n"
        "total: 价税合计\n",
        encoding="utf-8",
    )
    return path


def _add_bar_chart(path):
    from openpyxl import load_workbook
    from openpyxl.chart import BarChart, Reference

    wb = load_workbook(path)
    ws = wb.active
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=5, min_row=1, max_row=max(2, ws.max_row)))
    ws.add_chart(chart, "I2")
    wb.save(path)
    return path
