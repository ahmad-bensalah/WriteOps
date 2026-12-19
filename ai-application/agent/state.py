"""The agent's shared state (handbook §11.3) and its run-time dependencies.

ArticleState  = the "folder" passed from node to node. Saved in Postgres after every step
                (checkpoint, thread_id = article_id), so it must contain only plain data.
AgentContext  = the tools a node needs (LLM, prompts, retriever, ...). Given at each run,
                NOT saved in the checkpoint (an LLM client cannot be saved in a database).

Reducers (how a node's update is merged into the state):
    default            -> the new value replaces the old one   (draft, claims, ...)
    operator.add       -> the new list is appended             (errors, warnings, llm_calls)
    merge_dicts        -> the new keys are added to the dict   (prompt_versions)
"""

import operator
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Literal, TypedDict

from agent.llm import CostTracker, LLMProvider
from agent.prompts_client import PromptClient
from agent.tools import Retriever


def merge_dicts(old: dict, new: dict) -> dict:
    return {**(old or {}), **(new or {})}


Verdict = Literal["supported", "unsupported", "contradicted", "unverified"]


class Claim(TypedDict):
    text: str
    verdict: Verdict          # "unverified" = we could not check it (RAG down)
    evidence_ids: list[str]   # "source" (the press release) or chunk ids from the RAG


class ArticleState(TypedDict, total=False):
    # --- input (given when the run starts) ---
    article_id: str
    execution_id: str
    title: str
    source_text: str               # the press release
    language: str                  # en | fr | ar
    target_length_words: int
    # --- filled by the nodes ---
    facts: list[str]                           # extract
    entities: list[dict]                       # extract: {"name", "type"}
    retrieved_chunks: list[dict]               # research: {"chunk_id", "url", "title", "text", ...}
    rag_unavailable: bool                      # research: Qdrant down -> claims "unverified"
    draft: str                                 # write
    claims: list[Claim]                        # fact_check
    editorial_issues: list[str]                # editorial (also the journalist's instructions)
    revision_count: int                        # how many times write ran since the last review
    human_decision: str | None                 # human_review: approve | regenerate
    finalized: bool                            # finalize
    # --- collected along the way (appended, never replaced) ---
    prompt_versions: Annotated[dict, merge_dicts]          # {"article-writer": 1, ...}
    warnings: Annotated[list[str], operator.add]           # shown to the journalist
    errors: Annotated[list[str], operator.add]             # technical problems
    llm_calls: Annotated[list[dict], operator.add]         # model, tokens, cost per call


TokenCallback = Callable[[str], Awaitable[None]]
FinalizeCallback = Callable[[ArticleState], Awaitable[None]]


@dataclass
class AgentContext:
    """Everything a node may use. The worker (Step 8) builds one per run."""

    llm: LLMProvider
    prompts: PromptClient
    retriever: Retriever | None = None            # None = no RAG (Qdrant not ready / down)
    tracker: CostTracker | None = None            # cost cap $0.50 per execution
    on_token: TokenCallback | None = None         # Step 10: push each word to Redis -> browser
    on_finalize: FinalizeCallback | None = None   # Step 8: save the article + outbox events
    prompt_label: str = "production"
    max_revisions: int = 2                        # editorial -> write loops (handbook §12)
    max_tool_calls: int = 4                       # search tool calls in research (handbook §13.2)
    extra: dict = field(default_factory=dict)
