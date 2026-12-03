import argparse
import asyncio
import json

import httpx
from mcp import McpError

from .assistant.pipeline import run_chat


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Pergunte ao Ollama sobre o acervo do PrevIA."
    )
    parser.add_argument("question", metavar="pergunta")
    parser.add_argument(
        "--think", action="store_true", help="Usa o modelo com modo pensar."
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(
            run_chat([{"role": "user", "content": args.question}], args.think)
        )
    except (httpx.HTTPError, McpError, ExceptionGroup) as error:
        while isinstance(error, ExceptionGroup) and len(error.exceptions) == 1:
            error = error.exceptions[0]
        parser.exit(1, f"Erro ao consultar o dataset: {error}\n")
    if not result["queries"]:
        parser.exit(1, result["message"] + "\n")
    print(json.dumps(result["queries"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
