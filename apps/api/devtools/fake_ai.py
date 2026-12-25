"""Local stand-in for the provider of AI drafts (ai-drafts spec). Developer machines and tests.

Run: eval "$(uv run python apps/api/devtools/fake_ai.py --env)"
     uv run python apps/api/devtools/fake_ai.py   (listens on http://localhost:9200)
Then start the API from the same shell.

It is no model: it hands back the first passages it was given, with their ids. It shows how the
product behaves around a draft and says nothing about how good a real one is.
"""

import json
import re
import sys
from typing import Any

from fastapi import FastAPI

ORIGIN = "http://localhost:9200"
PASSAGE = re.compile(
    r'<passage-(\w+) id="(S\d+)" about="([^"]*)">\n(.*?)\n</passage-\1>', re.DOTALL
)
app = FastAPI()


def parts(kinds: list[str], given: str) -> list[dict[str, Any]]:
    passages = [
        (m[2], m[3], re.sub(r"^#+ .*\n+", "", m[4]).strip()) for m in PASSAGE.finditer(given)
    ]
    if kinds == ["text"]:
        return [
            {"kind": "text", "sources": [i], "text": said} for i, _, said in passages[:2] if said
        ]
    return [
        {
            "kind": kinds[n % len(kinds)],
            "sources": [i],
            "text": f"Ask to see what supports this record: {about}. Start with the latest 3.",
        }
        for n, (i, about, _) in enumerate(passages[1:4])
    ]


@app.get("/")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/chat/completions")
def complete(body: dict[str, Any]) -> dict[str, Any]:
    system, user = (m["content"] for m in body["messages"])
    schema = body["response_format"]["json_schema"]["schema"]
    kinds = schema["properties"]["parts"]["items"]["properties"]["kind"]["enum"]
    said = json.dumps({"parts": parts(kinds, user)})
    return {
        "choices": [{"message": {"role": "assistant", "content": said}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": len(system + user) // 4,
            "completion_tokens": len(said) // 4,
        },
    }


ENV = {
    "ATESTA_AI_URL": f"{ORIGIN}/v1",
    "ATESTA_AI_KEY": "local",
    "ATESTA_AI_MODEL": "stand-in",
    "ATESTA_AI_PRICE_IN": "1",
    "ATESTA_AI_PRICE_OUT": "1",
    "ATESTA_AI_MONTHLY_LIMIT": "1",
}

if __name__ == "__main__":
    if "--env" in sys.argv:
        print("\n".join(f"export {k}='{v}'" for k, v in ENV.items()))
        sys.exit()
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=9200, log_level="warning")
