"""Answer customer questions only from the FAQ / price list. If it is not there, say so."""
from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate

from ..llm import structured_step
from ..schemas import FaqAnswer
from .retriever import FaqRetriever, content_words

NOT_FOUND = ("I'm sorry, I don't have that information. I'm passing your question to our team "
             "and someone will call you back.")

PROMPT = ChatPromptTemplate.from_messages([
    ("system",
     "You answer questions for a home appliance repair service using ONLY the context below.\n"
     "Rules:\n"
     "- found=true only if the context directly and completely answers the question.\n"
     "- Do not guess, diagnose or estimate a total repair cost: that is only known after inspection unless the "
     "context gives that exact price.\n"
     "- If found=false, answer: say plainly you don't have that information and that a team member will call back. "
     "You may add one related fact that IS in the context (for example the visit charge).\n"
     "- Keep the answer to 1-2 short sentences. List the IDs you used in source_ids.\n\n"
     "Context:\n{context}"),
    ("human", "{question}"),
])


def _rules(inputs: dict) -> FaqAnswer:
    """Offline answer: accept the best entry only if it covers most of the question's content words."""
    q = content_words(inputs["question"])
    best, best_cov = None, 0.0
    for doc in inputs["docs"]:
        cov = len(q & content_words(doc.metadata["question"])) / max(len(q), 1)
        if cov > best_cov:
            best, best_cov = doc, cov
    if best is not None and best_cov >= 0.75:
        answer = best.page_content.split("A:", 1)[1].strip()
        return FaqAnswer(found=True, answer=answer, source_ids=[best.metadata["id"]])
    return FaqAnswer(found=False, answer=NOT_FOUND, source_ids=[])


_retriever = FaqRetriever(k=3)


def answer_question(question: str) -> dict:
    """Retrieve, then answer with the LLM (or rules). Returns FaqAnswer as dict plus retrieved ids."""
    docs = _retriever.invoke(question)
    if not docs:                                   # nothing even loosely related: don't call the LLM
        return {**FaqAnswer(found=False, answer=NOT_FOUND).model_dump(), "retrieved": []}
    context = "\n\n".join(f"[{d.metadata['id']}] {d.page_content}" for d in docs)
    step = structured_step("faq_answer", FaqAnswer, PROMPT, _rules)
    result: FaqAnswer = step.invoke({"question": question, "context": context, "docs": docs})
    if not result.found and not result.answer.strip():
        result.answer = NOT_FOUND
    return {**result.model_dump(), "retrieved": [d.metadata["id"] for d in docs]}
