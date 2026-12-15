"""Tools the research node offers to the LLM (handbook §13.2).

The LLM never touches Qdrant. It only ASKS: "call search_news(query=...)".
Our code checks the arguments with Pydantic, runs the search, and gives the result back.

Retriever = the interface the agent needs. The real one (Qdrant: hybrid search + rerank) is
built in Step 9 (rag/retriever.py); tests use a fake one.
"""

from datetime import UTC, datetime, timedelta
from typing import Protocol

from pydantic import BaseModel, Field, ValidationError


class Retriever(Protocol):
    """Implemented by rag/retriever.py (Qdrant). It may also have
    `async rerank(query, chunks, top_k) -> chunks`: the judge, called once at the end of research."""

    async def search_news(self, query: str, *, language: str, since: datetime,
                          limit: int | None = None) -> list[dict]:
        """Candidates -> [{"chunk_id", "doc_id", "url", "title", "text", "published_at", "score"}]"""
        ...

    async def get_guideline(self, topic: str, *, limit: int = 2) -> list[dict]:
        """Editorial guidelines (style guide) -> same shape as search_news."""
        ...


class SearchNewsArgs(BaseModel):
    query: str = Field(min_length=2, max_length=200)
    days: int = Field(default=30, ge=1, le=365)


class GetGuidelineArgs(BaseModel):
    topic: str = Field(min_length=2, max_length=100)


# OpenAI "tools" format: LiteLLM translates it for Groq, OpenRouter and NVIDIA NIM
TOOLS = [
    {"type": "function", "function": {
        "name": "search_news",
        "description": "Search recent news articles related to the press release. "
                       "Use short keyword queries (names, places, numbers).",
        "parameters": SearchNewsArgs.model_json_schema()}},
    {"type": "function", "function": {
        "name": "get_guideline",
        "description": "Get the newsroom's editorial guideline about a topic "
                       "(e.g. 'numbers', 'quotes', 'headlines').",
        "parameters": GetGuidelineArgs.model_json_schema()}},
]


async def run_tool(retriever: Retriever, name: str, arguments: dict, *,
                   language: str) -> list[dict]:
    """Validate the LLM's arguments, then run the tool. Bad arguments -> ValueError."""
    try:
        if name == "search_news":
            args = SearchNewsArgs.model_validate(arguments)
            since = datetime.now(UTC) - timedelta(days=args.days)
            return await retriever.search_news(args.query, language=language, since=since)
        if name == "get_guideline":
            args = GetGuidelineArgs.model_validate(arguments)
            return await retriever.get_guideline(args.topic)
    except ValidationError as e:
        raise ValueError(f"bad arguments for {name}: {e.errors(include_url=False)}") from e
    raise ValueError(f"unknown tool {name!r}")
