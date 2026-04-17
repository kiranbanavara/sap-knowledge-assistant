"""
RAG chain — retrieve relevant chunks, call Claude, stream the response.

Supports:
  - Single-turn Q&A (ask)
  - Streaming (ask_stream) for real-time chat UI
  - Optional process_area and language filters to narrow retrieval
"""

import anthropic
from dataclasses import dataclass

from src.config import settings
from src.vectorstore import get_vector_store, SearchResult
from src.assistant.prompts import SYSTEM_PROMPT, RAG_PROMPT_TEMPLATE, format_context


@dataclass
class AssistantResponse:
    answer: str
    sources: list[SearchResult]
    tokens_used: int


class KnowledgeAssistant:
    def __init__(self):
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self._store = get_vector_store()

    def ask(
        self,
        question: str,
        process_area: str | None = None,
        language: str | None = None,
    ) -> AssistantResponse:
        """Single-turn Q&A — returns complete response."""

        sources = self._store.similarity_search(
            query=question,
            k=settings.retrieval_k,
            process_area=process_area,
            language=language,
        )

        context = format_context(sources)
        user_message = RAG_PROMPT_TEMPLATE.format(
            context=context,
            question=question,
        )

        response = self._client.messages.create(
            model=settings.llm_model,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        )

        answer = response.content[0].text
        tokens = response.usage.input_tokens + response.usage.output_tokens

        return AssistantResponse(
            answer=answer,
            sources=sources,
            tokens_used=tokens,
        )

    def ask_stream(
        self,
        question: str,
        process_area: str | None = None,
        language: str | None = None,
    ):
        """
        Streaming version — yields text chunks as they arrive.
        Use with FastAPI StreamingResponse for a real-time chat feel.

        Yields: str chunks (text deltas)
        Final yield: a dict {"sources": [...], "tokens": int}
        """

        sources = self._store.similarity_search(
            query=question,
            k=settings.retrieval_k,
            process_area=process_area,
            language=language,
        )

        context = format_context(sources)
        user_message = RAG_PROMPT_TEMPLATE.format(
            context=context,
            question=question,
        )

        with self._client.messages.stream(
            model=settings.llm_model,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
        ) as stream:
            for text in stream.text_stream:
                yield text

        usage = stream.get_final_message().usage
        yield {
            "sources": [
                {
                    "source": s.source,
                    "page": s.page,
                    "process_area": s.process_area,
                    "score": round(s.score, 3),
                }
                for s in sources
            ],
            "tokens": usage.input_tokens + usage.output_tokens,
        }
