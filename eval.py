import time
from src.agent import DEFAULT_MODEL, run_turn

TEST_CASES = [
    {
        "name": "grounded_monsoon",
        "prompt": "What are the main branches of the Indian monsoon? Include source and page info.",
        "expect_found": True,
    },
    {
        "name": "unanswerable_guardrail",
        "prompt": "What is the current stock price of Tata Motors according to the documents?",
        "expect_found": False,
    },
]


def main() -> None:
    print(f"Running evaluation with model={DEFAULT_MODEL}...\n")
    for idx, case in enumerate(TEST_CASES, start=1):
        session_id = f"eval_session_{idx}"
        start = time.perf_counter()
        answer = run_turn(
            session_id=session_id,
            user_prompt=case["prompt"],
            model=DEFAULT_MODEL,
        )
        elapsed_s = time.perf_counter() - start
        no_info = any(
            phrase in answer.lower()
            for phrase in ["do not contain", "not mentioned", "no information", "not available"]
        )
        passed = (not no_info) if case["expect_found"] else no_info
        print(f"[{case['name']}] passed={passed} | time={elapsed_s:.2f}s")
        print(f"Answer preview: {answer[:180].replace(chr(10), ' ')}...\n")


if __name__ == "__main__":
    main()