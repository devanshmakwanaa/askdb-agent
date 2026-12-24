import copy

from askdb.llm import Reply, ToolCall


class FakeChat:
    """Plays back scripted replies in order, and remembers what it was sent."""

    model = "fake"

    def __init__(self, replies):
        self._replies = list(replies)
        self.seen = []

    def ask(self, messages, tools=None):
        self.seen.append(copy.deepcopy(messages))
        reply = self._replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def call(tool, **arguments):
    return Reply("", [ToolCall("call_1", tool, arguments)], 1, 1)
