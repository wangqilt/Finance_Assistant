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
