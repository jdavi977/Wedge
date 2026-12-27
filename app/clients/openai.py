from math import ceil

from openai import OpenAI

from app.config.constants import OPENAI_MAX_RETRIES, TOKEN_ESTIMATE_CHARS_PER_TOKEN
from app.config.secrets import keyChecker

_client: OpenAI | None = None


def estimate_tokens(text: str) -> int:
    """Rough token count, biased high."""
    return ceil(len(text) / TOKEN_ESTIMATE_CHARS_PER_TOKEN)


def get_openai_client() -> OpenAI:
    """Created on first use, so a read-only deploy needs no OpenAI key."""
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=keyChecker("OPENAI_KEY"), max_retries=OPENAI_MAX_RETRIES
        )
    return _client


def create_chat_completion(
    messages: list[dict],
    model: str,
    temperature: float,
    max_tokens: int,
    response_format: dict | None = None,
) -> str:
    """Send a chat completion and return the reply text."""
    client = get_openai_client()
    kwargs = {} if response_format is None else {"response_format": response_format}
    response = client.chat.completions.create(
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        messages=messages,
        **kwargs,
    )
    return response.choices[0].message.content
