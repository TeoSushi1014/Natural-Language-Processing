from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from chatbot_graphrag import (
    get_hybrid_context,
    invoke_with_fallback,
    check_red_flags,
    RED_FLAG_RESPONSE,
)

app = FastAPI(title="Medical GraphRAG API", version="1.0")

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
    is_red_flag: bool = False
    is_empty_context: bool = False


@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    user_query = request.question.strip()

    if not user_query:
        return ChatResponse(answer="Vui lòng nhập triệu chứng của bạn.")

    if check_red_flags(user_query):
        return ChatResponse(answer=RED_FLAG_RESPONSE.strip(), is_red_flag=True)

    real_context = get_hybrid_context(user_query)

    if not real_context.strip():
        return ChatResponse(
            answer=(
                "Dữ liệu hiện tại không tìm thấy thông tin phù hợp với triệu chứng bạn mô tả. "
                "Vui lòng cung cấp thêm chi tiết hoặc đến cơ sở y tế gần nhất để được thăm khám."
            ),
            is_empty_context=True,
        )

    response = invoke_with_fallback(real_context, user_query)
    return ChatResponse(answer=response)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
