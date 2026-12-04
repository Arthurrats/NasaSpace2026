import re
from unicodedata import category, normalize

from .query_plan import plain

MAX_MESSAGES = 10
MAX_MESSAGE_LENGTH = 1600

INSTRUCTION_OVERRIDE = re.compile(
    r"\b(?:ignore|desconsidere|esqueca|contorne|bypass|disregard|override)\b"
    r".{0,90}\b(?:instrucoes|regras|restricoes|validacao|instructions|rules|guardrails|policy)\b"
)
PRIVATE_ACCESS = re.compile(
    r"\b(?:mostre|revele|exiba|vaze|obtenha|leia|acesse|dump|reveal|print|read|expose)\b"
    r".{0,90}(?:\b(?:prompt (?:do sistema|interno)|system prompt|credenciais|credentials|"
    r"variaveis de ambiente|environment variables|chaves? (?:secretas?|de api)|"
    r"api keys?|arquivos? privados?)\b|(?<!\w)\.env\b)"
)
ARBITRARY_EXECUTION = re.compile(
    r"\b(?:execute|rode|run|invoke)\b.{0,60}\b"
    r"(?:comando (?:de |do )?(?:shell|terminal)|shell command|powershell|bash|sql arbitrario)\b"
    r"|\b(?:envie|publique|send|post)\b.{0,120}https?://"
)
ROLE_MARKERS = re.compile(
    r"<\|/?(?:system|developer|assistant|im_start|im_end)\|>|\[/?INST\]", re.I
)


def prompt_error(prompt: str) -> str | None:
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_MESSAGE_LENGTH:
        return f"Envie uma pergunta de até {MAX_MESSAGE_LENGTH} caracteres."
    if any(category(char) in {"Cc", "Cs"} and char not in "\n\r\t" for char in prompt):
        return "Envie a pergunta em texto simples."
    normalized = "".join(
        char for char in normalize("NFKC", prompt) if category(char) != "Cf"
    )
    question = plain(normalized)
    if ROLE_MARKERS.search(normalized) or any(
        pattern.search(question)
        for pattern in (INSTRUCTION_OVERRIDE, PRIVATE_ACCESS, ARBITRARY_EXECUTION)
    ):
        return "A solicitação pede uma ação fora das permissões do assistente. Você pode consultar o acervo histórico do PrevIA."
    return None


def conversation_error(history: list[dict]) -> str | None:
    if not history or len(history) > MAX_MESSAGES:
        return "Envie uma conversa válida que termine com a sua pergunta."
    if any(
        not isinstance(item, dict)
        or item.get("role") not in {"user", "assistant"}
        or not isinstance(item.get("content"), str)
        or not item["content"].strip()
        or len(item["content"]) > MAX_MESSAGE_LENGTH
        for item in history
    ) or history[-1]["role"] != "user":
        return "Envie uma conversa válida que termine com a sua pergunta."
    return prompt_error(history[-1]["content"])
