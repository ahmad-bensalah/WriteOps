"""Step 9 - the research node judges the candidates ONCE per article (not once per search)."""

from langgraph.checkpoint.memory import InMemorySaver

from agent.graph import build_graph, thread
from agent.llm import new_tracker
from agent.llm.fake import FakeLLM
from agent.prompts_client import PromptClient
from agent.state import AgentContext
from app.config import PROJECT_ROOT
from tests.unit.test_agent_graph import CHUNKS, START, FakeRetriever, Script


class JudgingRetriever(FakeRetriever):
    """Returns 10 candidates per search; its judge prefers chunk c_9 and drops c_0."""

    def __init__(self):
        super().__init__()
        self.judge_calls: list[tuple[str, int]] = []

    async def search_news(self, query, *, language, since, limit=None):
        self.queries.append(query)
        return [{**CHUNKS[0], "chunk_id": f"c_{i}", "score": 1 - i / 10} for i in range(10)]

    async def rerank(self, query, chunks, top_k=None):
        self.judge_calls.append((query, len(chunks)))
        judged = sorted(chunks, key=lambda c: c["chunk_id"], reverse=True)   # c_9 first
        return [c for c in judged if c["chunk_id"] != "c_0"][:top_k]


async def test_judge_is_called_once_with_all_candidates():
    script = Script()
    script.searches = [{"name": "search_news", "arguments": {"query": f"query {i}"}}
                       for i in range(3)]
    retriever = JudgingRetriever()
    ctx = AgentContext(llm=FakeLLM(responder=script), prompts=PromptClient(PROJECT_ROOT / "prompts"),
                       retriever=retriever, tracker=new_tracker())
    result = await build_graph(InMemorySaver()).ainvoke(START, thread("art_1"), context=ctx)

    assert len(retriever.queries) == 3                  # 3 searches asked by the model ...
    assert len(retriever.judge_calls) == 1              # ... but the judge runs only once
    subject, n_candidates = retriever.judge_calls[0]
    assert n_candidates == 10                           # the same chunk found 3 times = once
    assert subject.startswith("Tunisia-Italy cable deal.")   # title + main facts
    news = [c["chunk_id"] for c in result["retrieved_chunks"] if c.get("kind") == "news"]
    assert news == ["c_9", "c_8", "c_7", "c_6", "c_5", "c_4"]   # judge order, top 6


async def test_the_model_sees_only_the_top_5_of_a_search():
    script = Script()
    script.searches = [{"name": "search_news", "arguments": {"query": "ELMED"}}]
    retriever = JudgingRetriever()
    llm = FakeLLM(responder=script)
    ctx = AgentContext(llm=llm, prompts=PromptClient(PROJECT_ROOT / "prompts"),
                       retriever=retriever, tracker=new_tracker())
    await build_graph(InMemorySaver()).ainvoke(START, thread("art_1"), context=ctx)
    research_msgs = [m for m in llm.received if "background research" in m[0]["content"]][-1]
    tool_answer = next(m["content"] for m in research_msgs if m["role"] == "tool")
    assert tool_answer.count('"chunk_id"') == 5
