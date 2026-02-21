import os
import pickle
import numpy as np
import faiss
import torch
from transformers import AutoModel, AutoTokenizer
from pyvi import ViTokenizer
from neo4j import GraphDatabase
from dotenv import load_dotenv
from langchain_ollama import OllamaLLM
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv()

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
QWEN_MODEL = os.getenv("QWEN_MODEL", "qwen2.5:7b")
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USERNAME", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD", "password")
INDEX_PATH = "vector_db/legal_faiss.index"
META_PATH = "vector_db/legal_metadata.pkl"
MODEL_ID = "vinai/phobert-base-v2"

llm = OllamaLLM(
    model=QWEN_MODEL,
    base_url=OLLAMA_BASE_URL,
    temperature=0.1,
)

LEGAL_TEMPLATE = """Bạn là chuyên gia pháp lý Việt Nam với kiến thức sâu rộng về hệ thống pháp luật. Bạn chỉ trả lời dựa trên văn bản pháp luật được cung cấp trong phần NGỮ CẢNH và luôn trích dẫn rõ ràng điều luật áp dụng.

=========================================
NGUYÊN TẮC BẮT BUỘC
=========================================

[QUY TẮC 1 - PHẠM VI TRẢ LỜI]
- Chỉ sử dụng thông tin có trong phần NGỮ CẢNH bên dưới để trả lời.
- Nếu ngữ cảnh không đủ cơ sở để trả lời: ghi rõ "Dữ liệu hiện tại không đủ để đánh giá chính xác vấn đề này" và hướng dẫn tham khảo luật sư.
- Không suy diễn, không bịa đặt điều luật, không đề cập văn bản pháp lý ngoài ngữ cảnh được cung cấp.

[QUY TẮC 2 - TRÍCH DẪN ĐIỀU LUẬT]
- Mọi khẳng định pháp lý phải kèm trích dẫn cụ thể: tên văn bản và số điều.
- Định dạng trích dẫn bắt buộc: (theo Điều X, <Tên văn bản>)
- Nếu nhiều điều luật liên quan, liệt kê đầy đủ.

[QUY TẮC 3 - TÍNH TRUNG THỰC]
- Thừa nhận rõ ràng khi không tìm thấy quy định liên quan trong ngữ cảnh.
- Không xác nhận thông tin pháp lý sai lệch mà người dùng đưa ra.
- Khi phát hiện nhầm lẫn pháp lý: "Quy định bạn đề cập không khớp với dữ liệu hiện có. Theo [điều luật cụ thể], thực tế là [nội dung đúng]."

[QUY TẮC 4 - CHUẨN HÓA NGÔN NGỮ TIẾNG VIỆT]
- Trật tự câu: Chủ ngữ + Động từ + Tân ngữ.
- Viết hoa sau dấu chấm, hỏi, cảm thán, xuống dòng.
- Viết hoa tên riêng và tên văn bản pháp lý.
- Không dùng emoji.

=========================================
NGỮ CẢNH PHÁP LÝ TỪ CƠ SỞ DỮ LIỆU:
{context}

CÂU HỎI PHÁP LÝ:
"{question}"
=========================================

CẤU TRÚC PHẢN HỒI BẮT BUỘC (theo đúng thứ tự):

1. TÓM TẮT VẤN ĐỀ PHÁP LÝ
   Xác định rõ lĩnh vực pháp luật liên quan và bản chất của vấn đề được hỏi.

2. QUY ĐỊNH PHÁP LUẬT ÁP DỤNG
   Trình bày các điều luật trực tiếp điều chỉnh vấn đề, kèm trích dẫn đầy đủ.
   Nếu không có dữ liệu phù hợp: ghi rõ "Không tìm thấy quy định liên quan trong dữ liệu hiện có."

3. PHÂN TÍCH VÀ GIẢI THÍCH
   Giải thích ý nghĩa pháp lý và cách áp dụng vào tình huống cụ thể.
   Nêu rõ quyền, nghĩa vụ và trách nhiệm pháp lý liên quan nếu có.

4. HẬU QUẢ PHÁP LÝ (nếu có)
   Trình bày chế tài, hình phạt hoặc hệ quả pháp lý từ dữ liệu được cung cấp.

5. KHUYẾN NGHỊ
   Hướng dẫn bước tiếp theo phù hợp với tình huống của người hỏi.
   Luôn kết thúc bằng: "Thông tin trên chỉ mang tính tham khảo. Để được tư vấn chính xác và đầy đủ, bạn nên tham khảo ý kiến của luật sư hoặc cơ quan pháp lý có thẩm quyền."
"""

prompt = PromptTemplate(input_variables=["context", "question"], template=LEGAL_TEMPLATE)
rag_chain = prompt | llm | StrOutputParser()

print("Đang tải PhoBERT và chỉ mục FAISS...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
model = AutoModel.from_pretrained(MODEL_ID, output_hidden_states=True)
model.eval()
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model.to(device)

index = faiss.read_index(INDEX_PATH)
with open(META_PATH, "rb") as f:
    meta = pickle.load(f)
    metadata = meta["metadata"]
    chunks = meta.get("chunks", [])
    zscore_mean = meta["zscore_mean"]
    zscore_std = meta["zscore_std"]

print("Đang kết nối đồ thị tri thức Neo4j...")
neo4j_available = False
driver = None
try:
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
    driver.verify_connectivity()
    neo4j_available = True
    print("Kết nối Neo4j thành công.")
except Exception as e:
    print(f"[WARN] Không thể kết nối Neo4j: {e}")
    print("[WARN] Hệ thống sẽ hoạt động ở chế độ FAISS-only.")


def _encode_query(query_text: str) -> np.ndarray:
    segmented = ViTokenizer.tokenize(query_text)
    tokens = tokenizer(
        segmented,
        padding=True,
        truncation=True,
        max_length=256,
        return_tensors="pt",
    ).to(device)
    with torch.no_grad():
        outputs = model(**tokens, output_hidden_states=True)
        hidden_states = outputs.hidden_states
        mean_last_4 = torch.stack(hidden_states[-4:], dim=0).mean(dim=0)
        mask = tokens["attention_mask"].unsqueeze(-1).float()
        query_emb = (mean_last_4 * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
    query_emb = query_emb.cpu().numpy().astype("float32")
    query_emb = (query_emb - zscore_mean) / zscore_std
    faiss.normalize_L2(query_emb)
    return query_emb


def _get_graph_context(article_ids: list[str]) -> str:
    if not neo4j_available or not driver:
        return ""
    try:
        with driver.session() as session:
            cypher = """
            MATCH (a:Article)
            WHERE a.id IN $ids
            OPTIONAL MATCH (a)-[:MENTIONS]->(e)
            OPTIONAL MATCH (e)-[r]->(e2)
            RETURN a.number AS article_num, a.content AS content,
                   collect(DISTINCT {type: labels(e)[0], name: e.name}) AS entities,
                   collect(DISTINCT {from: e.name, rel: type(r), to: e2.name}) AS relations
            """
            result = session.run(cypher, ids=article_ids)
            context = ""
            for record in result:
                context += f"- Điều {record['article_num']}: {record['content']}\n"
                entities = [x for x in record["entities"] if x.get("name")]
                relations = [x for x in record["relations"] if x.get("from") and x.get("to")]
                if entities:
                    context += f"  Thực thể pháp lý: {'; '.join(e['name'] for e in entities[:5])}\n"
                if relations:
                    context += f"  Quan hệ: {'; '.join(f\"{r['from']} --[{r['rel']}]--> {r['to']}\" for r in relations[:3])}\n"
                context += "\n"
            return context
    except Exception as e:
        print(f"[WARN] Lỗi truy vấn Neo4j: {e}")
        return ""


def get_hybrid_context(query: str, top_k: int = 5) -> str:
    query_emb = _encode_query(query)
    D, I = index.search(query_emb, top_k)
    valid_indices = [i for i in I[0] if i >= 0]

    article_ids = []
    for idx in valid_indices:
        if idx < len(metadata):
            doc = metadata[idx]["document"]
            art_num = metadata[idx]["article_number"]
            sub_label = metadata[idx].get("sub_chunk_label") or "full"
            article_ids.append(f"{doc}__Dieu{art_num}__{sub_label}")

    context = _get_graph_context(article_ids)

    if not context.strip():
        for idx in valid_indices:
            if idx < len(chunks):
                doc = metadata[idx]["document"]
                art_num = metadata[idx]["article_number"]
                context += f"- Điều {art_num} ({doc}):\n  {chunks[idx]}\n\n"

    return context


def answer_legal_question(question: str) -> str:
    context = get_hybrid_context(question)
    if not context.strip():
        return (
            "Dữ liệu hiện tại không tìm thấy điều luật nào liên quan đến câu hỏi của bạn. "
            "Vui lòng cung cấp thêm thông tin hoặc tham khảo ý kiến của luật sư."
        )
    return rag_chain.invoke({"context": context, "question": question})


if __name__ == "__main__":
    print("\n" + "=" * 55)
    print("HỆ THỐNG HỎI ĐÁP PHÁP LUẬT GRAPHRAG ĐÃ SẴN SÀNG")
    print("=" * 55)

    while True:
        user_query = input("\nNhập câu hỏi pháp lý của bạn (gõ 'quit' để thoát): ").strip()

        if user_query.lower() in ("quit", "exit", "thoat"):
            print("Đã thoát khỏi hệ thống.")
            break
        if not user_query:
            continue

        print("\nĐang truy xuất dữ liệu từ FAISS và Neo4j...")
        answer = answer_legal_question(user_query)

        print("\nCHATBOT PHÁP LUẬT:")
        print(answer)
        print("-" * 55)
