"""The writing agent as a LangGraph graph (handbook §11, §12.1).

    START -> extract -> research -> write -> fact_check -> editorial
    editorial    -> write          (issues and fewer than max_revisions writes)
                 -> human_review   (ok, or max reached)
    human_review -> finalize       (approve)
                 -> write          (regenerate, with the journalist's instructions)
    finalize -> END

The checkpointer saves the state after every step, key = thread_id = article_id:
    - worker killed mid-run -> the next run continues from the last finished step (T2-AC2)
    - human_review pauses for days without holding any process

Use:
    async with postgres_checkpointer(url) as saver:
        graph = build_graph(saver)
        await graph.ainvoke(start_state, thread(article_id), context=ctx)        # until the pause
        await graph.ainvoke(Command(resume={"action": "approve"}), thread(article_id), context=ctx)
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from agent import tracing
from agent.nodes.editorial import editorial
from agent.nodes.extract import extract
from agent.nodes.fact_check import fact_check
from agent.nodes.research import research
from agent.nodes.review import finalize, human_review
from agent.nodes.write import write
from agent.state import AgentContext, ArticleState

NODES = ["extract", "research", "write", "fact_check", "editorial", "human_review", "finalize"]


def route_after_editorial(state: ArticleState, runtime: Runtime[AgentContext]) -> str:
    if state.get("editorial_issues") and state.get("revision_count", 0) < runtime.context.max_revisions:
        return "write"
    return "human_review"


def route_after_review(state: ArticleState) -> str:
    return "finalize" if state.get("human_decision") == "approve" else "write"


def build_builder() -> StateGraph:
    builder = StateGraph(ArticleState, context_schema=AgentContext)
    for fn in (extract, research, write, fact_check, editorial, human_review, finalize):
        # Step 12: each node is a Langfuse span named after it (no-op when tracing is off)
        builder.add_node(fn.__name__, tracing.traced_node(fn.__name__, fn))
    builder.add_edge(START, "extract")
    builder.add_edge("extract", "research")
    builder.add_edge("research", "write")
    builder.add_edge("write", "fact_check")
    builder.add_edge("fact_check", "editorial")
    builder.add_conditional_edges("editorial", route_after_editorial, ["write", "human_review"])
    builder.add_conditional_edges("human_review", route_after_review, ["finalize", "write"])
    builder.add_edge("finalize", END)
    return builder


def build_graph(checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    return build_builder().compile(checkpointer=checkpointer)


def thread(article_id: str) -> dict:
    """LangGraph config: one thread (one saved history) per article."""
    return {"configurable": {"thread_id": article_id}}


def to_psycopg_url(url: str) -> str:
    """The app uses SQLAlchemy URLs (postgresql+asyncpg://); the checkpointer needs plain psycopg."""
    return url.replace("postgresql+asyncpg://", "postgresql://").replace("postgresql+psycopg://",
                                                                         "postgresql://")


@asynccontextmanager
async def postgres_checkpointer(database_url: str) -> AsyncIterator[AsyncPostgresSaver]:
    """Checkpoints in the app's Postgres database (tables checkpoint_*, created by setup())."""
    async with AsyncPostgresSaver.from_conn_string(to_psycopg_url(database_url)) as saver:
        await saver.setup()  # creates the checkpoint tables once; safe to call every time
        yield saver
