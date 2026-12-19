"""Cut a news article into chunks for the RAG (handbook §14.4: paragraph-aware, ~400 tokens, 60 overlap).

Why cut? One vector for a 3,000-word article mixes all its topics, and the model only reads
512 tokens anyway. Small chunks = precise search.

How (paragraph-aware):
    1. split the text into paragraphs (news text already has clean paragraphs)
    2. a paragraph too long for one chunk is split into sentences
    3. paragraphs are packed into a chunk until it would pass max_tokens
    4. the next chunk starts with the last ~60 tokens of the previous one (overlap), so a fact
       cut at the border ("...signed today. The amount is EUR 200 million") is not lost

    chunks = chunk_text(text, count_tokens, max_tokens=400, overlap=60)
    -> [Chunk(chunk_no=0, text="...", tokens=388), Chunk(chunk_no=1, ...)]

count_tokens is given by the caller: the real tokenizer of the embedding model (rag/embeddings.py),
so "400 tokens" means 400 tokens for THAT model. Tests use a simple word counter.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

TokenCounter = Callable[[str], int]
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
_SPACES = re.compile(r"[ \t ]+")


@dataclass
class Chunk:
    chunk_no: int
    text: str
    tokens: int


def clean_text(text: str) -> str:
    """Normalize spaces, keep paragraph breaks, drop empty lines."""
    lines = [_SPACES.sub(" ", line).strip() for line in text.replace("\r", "").split("\n")]
    return "\n".join(line for line in lines if line)


def split_paragraphs(text: str) -> list[str]:
    return [p for p in clean_text(text).split("\n") if p]


def _split_long(paragraph: str, count: TokenCounter, max_tokens: int) -> list[str]:
    """A paragraph bigger than one chunk -> sentences (-> words, for a giant sentence)."""
    pieces: list[str] = []
    for sentence in _SENTENCE_END.split(paragraph):
        if count(sentence) <= max_tokens:
            pieces.append(sentence)
            continue
        words, current = sentence.split(), []
        for word in words:
            if current and count(" ".join([*current, word])) > max_tokens:
                pieces.append(" ".join(current))
                current = []
            current.append(word)
        if current:
            pieces.append(" ".join(current))
    return pieces


def _tail(text: str, count: TokenCounter, overlap: int) -> str:
    """The last words of a chunk that fit in `overlap` tokens."""
    words = text.split()
    tail: list[str] = []
    for word in reversed(words):
        if count(" ".join([word, *tail])) > overlap:
            break
        tail.insert(0, word)
    return " ".join(tail)


def chunk_text(text: str, count: TokenCounter, *, max_tokens: int = 400,
               overlap: int = 60) -> list[Chunk]:
    if overlap >= max_tokens:
        raise ValueError("overlap must be smaller than max_tokens")
    pieces: list[str] = []
    for paragraph in split_paragraphs(text):
        if count(paragraph) <= max_tokens - overlap:
            pieces.append(paragraph)
        else:
            pieces.extend(_split_long(paragraph, count, max_tokens - overlap))

    chunks: list[Chunk] = []
    current: list[str] = []
    for piece in pieces:
        candidate = "\n".join([*current, piece])
        if current and count(candidate) > max_tokens:
            body = "\n".join(current)
            chunks.append(Chunk(len(chunks), body, count(body)))
            tail = _tail(body, count, overlap)
            current = [tail, piece] if tail else [piece]
        else:
            current.append(piece)
    if current:
        body = "\n".join(current)
        # the last chunk may be only the overlap of the previous one: nothing new, drop it
        if not chunks or body != _tail(chunks[-1].text, count, overlap):
            chunks.append(Chunk(len(chunks), body, count(body)))
    return chunks


def word_counter(text: str) -> int:
    """Simple counter for tests and offline tools (≈ tokens for English)."""
    return len(re.findall(r"\w+|[^\w\s]", text))
