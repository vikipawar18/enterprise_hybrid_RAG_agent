import json
import re
import time
from typing import Any
import ollama

from src.db import add_message, get_recent_messages, log_casual_chat, log_tool_call
from src.tools import OLLAMA_TOOLS, TOOLS_REGISTRY

DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_NUM_CTX = 8192
DEFAULT_HISTORY_LIMIT = 10
DEFAULT_MAX_STEPS = 4

SYSTEM_PROMPT = (
    "You are a grounded assistant over a local indexed PDF document store. "
    "Call the `search_documents` tool whenever you need factual details, definitions, "
    "comparisons, or citations from the indexed documents. "
    "Base claims on retrieved passages when available, cite `source_file` and `page_number`, "
    "and state clearly if the indexed documents do not contain enough evidence."
)

CASUAL_SYSTEM_PROMPT = (
    "You are talking casually like a close, friendly buddy. "
    "Keep it relaxed, natural, and short. Do not talk about documents, tools, or technical stuff."
)

CASUAL_PATTERNS = re.compile(
    r"^\s*(hi+|hey+|hello+|yo+|sup|what'?s up|whats up|watsup|wassup|how are you|how r u|gm|good morning|good evening|thanks|thank you|ok+|okay+|k|cool|just checking)\b[.!?]*$",
    re.IGNORECASE,
)


def is_casual_chat(prompt: str) -> bool:
    cleaned = prompt.strip()
    if len(cleaned.split()) <= 6 and CASUAL_PATTERNS.match(cleaned):
        return True
    return False


def _extract_tool_name(tool_call: Any) -> str:
    fn = getattr(tool_call, "function", None)
    if fn is None and isinstance(tool_call, dict):
        fn = tool_call.get("function", {})
    if isinstance(fn, dict):
        return str(fn.get("name", ""))
    return str(getattr(fn, "name", ""))


def _extract_tool_args(tool_call: Any) -> dict[str, Any]:
    fn = getattr(tool_call, "function", None)
    if fn is None and isinstance(tool_call, dict):
        fn = tool_call.get("function", {})
    raw_args = fn.get("arguments", {}) if isinstance(fn, dict) else getattr(fn, "arguments", {})
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str) and raw_args.strip():
        return json.loads(raw_args)
    return {}


def _extract_message_content(msg: Any) -> str:
    if isinstance(msg, dict):
        return str(msg.get("content") or "")
    return str(getattr(msg, "content", "") or "")


def _extract_tool_calls(msg: Any) -> list[Any]:
    if isinstance(msg, dict):
        calls = msg.get("tool_calls") or []
    else:
        calls = getattr(msg, "tool_calls", None) or []
    return list(calls)


def run_turn(
    session_id: str,
    user_prompt: str,
    model: str = DEFAULT_MODEL,
    num_ctx: int = DEFAULT_NUM_CTX,
    history_limit: int = DEFAULT_HISTORY_LIMIT,
    max_steps: int = DEFAULT_MAX_STEPS,
) -> str:
    """Run one stateful agent turn with SQLite memory, bounded history, and tool calling."""
    if is_casual_chat(user_prompt):
        response = ollama.chat(
            model=model,
            messages=[
                {"role": "system", "content": CASUAL_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            options={
                "num_ctx": 2048,
                "num_predict": 80,
                "temperature": 0.75,
            },
        )
        resp_msg = getattr(response, "message", None)
        if resp_msg is None and isinstance(response, dict):
            resp_msg = response.get("message", {})
        reply = _extract_message_content(resp_msg).strip() or "Hey! All good here, what's up with you?"
        log_casual_chat(
            session_id=session_id,
            user_message=user_prompt,
            assistant_reply=reply,
        )
        return reply

    add_message(session_id=session_id, role="user", content=user_prompt)

    recent_history = get_recent_messages(session_id=session_id, limit=history_limit)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *recent_history,
    ]

    final_answer = ""

    for _ in range(max_steps):
        response = ollama.chat(
            model=model,
            messages=messages,
            tools=OLLAMA_TOOLS,
            options={"num_ctx": num_ctx},
        )

        resp_msg = getattr(response, "message", None)
        if resp_msg is None and isinstance(response, dict):
            resp_msg = response["message"]

        assistant_text = _extract_message_content(resp_msg)
        tool_calls = _extract_tool_calls(resp_msg)

        serialized_calls: list[dict[str, Any]] | None = None
        if tool_calls:
            serialized_calls = [
                {
                    "function": {
                        "name": _extract_tool_name(tc),
                        "arguments": _extract_tool_args(tc),
                    }
                }
                for tc in tool_calls
            ]

        assistant_msg_id = add_message(
            session_id=session_id,
            role="assistant",
            content=assistant_text,
            tool_calls=serialized_calls,
        )

        step_msg: dict[str, Any] = {"role": "assistant", "content": assistant_text}
        if serialized_calls:
            step_msg["tool_calls"] = serialized_calls
        messages.append(step_msg)

        if not tool_calls:
            final_answer = assistant_text
            break

        for tc in tool_calls:
            tool_name = _extract_tool_name(tc)
            start_ns = time.perf_counter_ns()
            parsed_args: dict[str, Any] = {}

            try:
                parsed_args = _extract_tool_args(tc)
                tool_fn = TOOLS_REGISTRY.get(tool_name)
                if tool_fn is None:
                    raise ValueError(f"Unknown tool requested: '{tool_name}'")

                tool_output = tool_fn(**parsed_args)
                latency_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
                tool_text = json.dumps(tool_output, ensure_ascii=False)

                log_tool_call(
                    session_id=session_id,
                    tool_name=tool_name,
                    arguments=parsed_args,
                    result=tool_output,
                    status="success",
                    latency_ms=round(latency_ms, 2),
                    message_id=assistant_msg_id,
                )
            except Exception as exc:
                latency_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
                tool_text = json.dumps({"error": str(exc)}, ensure_ascii=False)

                log_tool_call(
                    session_id=session_id,
                    tool_name=tool_name or "unknown_tool",
                    arguments=parsed_args,
                    result={"error": str(exc)},
                    status="error",
                    latency_ms=round(latency_ms, 2),
                    message_id=assistant_msg_id,
                )

            add_message(
                session_id=session_id,
                role="tool",
                content=tool_text,
                tool_name=tool_name,
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_name": tool_name,
                    "content": tool_text,
                }
            )
    else:
        final_response = ollama.chat(
            model=model,
            messages=[
                *messages,
                {
                    "role": "user",
                    "content": "Provide your best grounded answer now using the tool results gathered so far.",
                },
            ],
            options={"num_ctx": num_ctx},
        )
        final_msg = getattr(final_response, "message", None)
        if final_msg is None and isinstance(final_response, dict):
            final_msg = final_response["message"]
        final_answer = _extract_message_content(final_msg)
        add_message(session_id=session_id, role="assistant", content=final_answer)

    return final_answer


def run_cli(session_id: str = "cli_session_1", model: str = DEFAULT_MODEL) -> None:
    """Interactive multi-turn CLI chat backed by SQLite."""
    print(f"Agent ready | model={model} | session='{session_id}' (type 'exit' to quit)")
    while True:
        user_input = input("\nYou: ").strip()
        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Session saved to SQLite. Goodbye.")
            break
        answer = run_turn(session_id=session_id, user_prompt=user_input, model=model)
        print(f"\nAssistant:\n{answer}")


if __name__ == "__main__":
    run_cli()