from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_ollama import ChatOllama

from app.config import settings

llm = ChatOllama(
    model=settings.ollama_llm_model,
    base_url=settings.ollama_base_url,
    temperature=0,
)

_QA_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You are a helpful research assistant.
Answer the question using ONLY the provided context.
If the answer is not in the context, say "I don't have enough information."
Be concise and cite source URLs when possible.""",
        ),
        ("human", "Context:\n{context}\n\nQuestion: {question}"),
    ]
)

qa_chain = _QA_PROMPT | llm | StrOutputParser()


async def answer_from_context(question: str, context: str) -> str:
    return await qa_chain.ainvoke({"context": context, "question": question})
