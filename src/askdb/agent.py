"""The loop both agents share: ask the model, run the tools it calls, and repeat.

The two agents differ only in the tools and instructions they are given.
"""

import json
import operator
import time
from collections.abc import Callable
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from askdb.llm import Attempt, Chat, Reply, TooLong, extract_sql
from askdb.questions import Question
from askdb.tools import Toolset

REMINDER = "Please use a tool: test your work, or call submit to hand in your final query."


class State(TypedDict):
    messages: Annotated[list[dict], operator.add]
    steps: Annotated[list[dict], operator.add]
    tokens_in: Annotated[int, operator.add]
    tokens_out: Annotated[int, operator.add]
    reply: Reply | None      # None once the conversation no longer fits in the model's memory


def run_agent(q: Question, chat: Chat, tools: Toolset, instructions: str, step_limit: int = 8,
              on_step: Callable[[dict], None] = lambda step: None) -> Attempt:
    """`on_step` is told about each step as soon as it is done, so the demo page can show it."""

    def think(state: State) -> dict:
        try:
            reply = chat.ask(state["messages"], tools.specs)
        except TooLong:
            return {"reply": None}
        return {"reply": reply, "tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out}

    def act(state: State) -> dict:
        reply = state["reply"]
        if not reply.tool_calls:
            sql = extract_sql(reply.text)
            result = tools.hand_in(sql) if sql else REMINDER    # a bare SQL block counts as handing in
            messages = [{"role": "assistant", "content": reply.text}, {"role": "user", "content": result}]
            step = {"said": reply.text,
                    "calls": [{"tool": "reply", "arguments": {"sql": sql}, "result": result}] if sql else []}
            on_step(step)
            return {"messages": messages, "steps": [step]}
        results = [tools.call(call.name, call.arguments) for call in reply.tool_calls]
        messages = [{"role": "assistant", "content": reply.text, "tool_calls": [
            {"id": call.id, "type": "function",
             "function": {"name": call.name, "arguments": json.dumps(call.arguments or {})}}
            for call in reply.tool_calls]}]
        messages += [{"role": "tool", "tool_call_id": call.id, "content": result}
                     for call, result in zip(reply.tool_calls, results)]
        calls = [{"tool": call.name, "arguments": call.arguments, "result": result}
                 for call, result in zip(reply.tool_calls, results)]
        step = {"said": reply.text, "calls": calls}
        on_step(step)
        return {"messages": messages, "steps": [step]}

    def after_thinking(state: State) -> str:
        return END if state["reply"] is None else "act"

    def after_acting(state: State) -> str:
        return END if tools.submitted or len(state["steps"]) >= step_limit else "think"

    graph = StateGraph(State)
    graph.add_node("think", think)
    graph.add_node("act", act)
    graph.add_edge(START, "think")
    graph.add_conditional_edges("think", after_thinking, ["act", END])
    graph.add_conditional_edges("act", after_acting, ["think", END])

    start = time.perf_counter()
    end = graph.compile().invoke(
        {"messages": [{"role": "user", "content": f"{q.prompt}\n\n{instructions}"}],
         "steps": [], "tokens_in": 0, "tokens_out": 0, "reply": None},
        {"recursion_limit": 4 * step_limit})   # LangGraph's own limit should never be the one that stops us
    stop = "submitted" if tools.submitted else "too_long" if end["reply"] is None else "step_limit"
    return Attempt(tools.submitted or tools.last_good, end["steps"], end["tokens_in"], end["tokens_out"],
                   time.perf_counter() - start, stop)
