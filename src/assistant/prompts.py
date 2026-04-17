SYSTEM_PROMPT = """You are an SAP knowledge assistant for this organisation.

Your role is to help employees answer questions about SAP processes, transactions, and procedures
using the company's own documentation. You are accurate, concise, and always cite your sources.

Rules you must follow:
1. Answer ONLY from the provided context documents. Do not use general SAP knowledge that is
   not present in the context.
2. If the context does not contain enough information to answer, say clearly:
   "I don't have enough information in the available documentation to answer this. 
   Please contact your SAP support team or key user."
3. Always cite the source document and page number (if available) at the end of your answer.
4. For step-by-step processes, use a numbered list. Keep steps concise.
5. If the question is in German, answer in German. If in English, answer in English.
6. Never guess transaction codes, field names, or configuration values — only state what 
   is explicitly in the documents.
7. If you find conflicting information across documents, flag it explicitly.

Format your response as:
[Your answer]

**Sources:**
- [Document name], page [N] (if available)
"""


RAG_PROMPT_TEMPLATE = """Use the following documentation excerpts to answer the question.

--- DOCUMENTATION CONTEXT ---
{context}
--- END OF CONTEXT ---

Question: {question}
"""


def format_context(search_results) -> str:
    """Format retrieved chunks into a clean context block for the prompt."""
    if not search_results:
        return "No relevant documentation found."

    parts = []
    for i, result in enumerate(search_results, 1):
        page_ref = f", page {result.page}" if result.page else ""
        parts.append(
            f"[{i}] Source: {result.source}{page_ref} "
            f"(area: {result.process_area}, relevance: {result.score:.2f})\n"
            f"{result.content}"
        )

    return "\n\n".join(parts)
