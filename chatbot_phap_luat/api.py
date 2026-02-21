from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from chatbot_phapluat import answer_legal_question, get_hybrid_context

app = FastAPI(title="Legal GraphRAG API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    question: str


class ChatResponse(BaseModel):
    answer: str
    has_context: bool = True


@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    question = request.question.strip()
    if not question:
        return ChatResponse(answer="Vui lòng nhập câu hỏi pháp lý của bạn.", has_context=False)

    context = get_hybrid_context(question)
    if not context.strip():
        return ChatResponse(
            answer=(
                "Dữ liệu hiện tại không tìm thấy điều luật nào liên quan đến câu hỏi của bạn. "
                "Vui lòng cung cấp thêm thông tin hoặc tham khảo ý kiến của luật sư."
            ),
            has_context=False,
        )

    answer = answer_legal_question(question)
    return ChatResponse(answer=answer, has_context=True)


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "Legal GraphRAG API"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
