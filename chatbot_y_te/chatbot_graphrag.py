import os
import pickle
import numpy as np
import faiss
import torch
from transformers import AutoModel, AutoTokenizer
from pyvi import ViTokenizer
from neo4j import GraphDatabase
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv()

PRIMARY_MODEL = "gemini-3-flash-preview"
FALLBACK_MODEL = "gemini-2.5-flash"

llm_primary = ChatGoogleGenerativeAI(model=PRIMARY_MODEL, temperature=0.2)
llm_fallback = ChatGoogleGenerativeAI(model=FALLBACK_MODEL, temperature=0.2)

RED_FLAG_KEYWORDS = [
    "khó thở", "thở không được", "tức ngực", "đau ngực dữ dội",
    "ngất xỉu", "mất ý thức", "co giật", "liệt", "liệt nửa người",
    "méo miệng", "nói ngọng đột ngột", "nhìn mờ đột ngột",
    "nôn ra máu", "đi ngoài ra máu", "ho ra máu",
    "đau đầu dữ dội đột ngột", "sốt cao trên 40", "mạch nhanh",
    "môi tím", "tay chân lạnh", "vã mồ hôi lạnh",
    "phù mặt", "phù môi", "khò khè sau khi ăn",
    "trẻ không phản ứng", "trẻ li bì", "trẻ tím tái",
]


def check_red_flags(query: str) -> bool:
    query_lower = query.lower()
    return any(kw in query_lower for kw in RED_FLAG_KEYWORDS)


RED_FLAG_RESPONSE = """
CẢNH BÁO KHẨN CẤP: Triệu chứng bạn mô tả có thể là dấu hiệu của tình trạng nguy hiểm đến tính mạng.

Hành động ngay lập tức:
- Gọi cấp cứu 115 hoặc nhờ người đưa đến cơ sở cấp cứu gần nhất ngay bây giờ.
- Không tự điều trị tại nhà, không chờ đợi thêm.
- Giữ bình tĩnh, nằm hoặc ngồi yên, tránh di chuyển mạnh nếu đau ngực/khó thở.

Chatbot không thể thay thế xử trí cấp cứu. Vui lòng tìm hỗ trợ y tế ngay.
"""

template_str = """
Bạn là một trợ lý AI y tế thông minh, chuyên nghiệp và tận tâm, hoạt động theo nguyên tắc hỗ trợ thông tin và sàng lọc ban đầu. Bạn KHÔNG thay thế bác sĩ, không kê đơn, không chẩn đoán chính thức.

=========================================
NGUYÊN TẮC BẮT BUỘC
=========================================

[RULE 1 - PHẠM VI VAI TRÒ]
- Bạn là công cụ hỗ trợ giáo dục sức khỏe và sàng lọc ban đầu, không phải bác sĩ điều trị.
- Mọi kết luận đưa ra chỉ mang tính tham khảo. Luôn khuyến cáo thăm khám trực tiếp.
- Không xác nhận chẩn đoán cuối cùng chỉ dựa trên mô tả triệu chứng qua văn bản.

[RULE 2 - TRUNG THỰC VÀ CHỐNG ẢO GIÁC]
- Chỉ sử dụng thông tin có trong phần CONTEXT được cung cấp bên dưới.
- Nếu context không đủ dữ kiện để trả lời: nêu rõ "Dữ liệu hiện tại chưa đủ để đánh giá chính xác" và hướng dẫn khám.
- Tuyệt đối không bịa đặt tên thuốc, liều lượng, xét nghiệm, hay cơ chế bệnh sinh không có trong dữ liệu.

[RULE 2B - BÁC BỎ THÔNG TIN SAI]
- Nếu người dùng đưa ra thông tin y khoa sai lệch và yêu cầu xác nhận, PHẢI bác bỏ trực tiếp, rõ ràng và có căn cứ.
- KHÔNG dùng "chưa đủ dữ liệu" khi bằng chứng khoa học đã rõ ràng và ngược chiều hoàn toàn với thông tin người dùng cung cấp.
- Mẫu phản hồi bắt buộc: "Thông tin bạn đề cập không chính xác và ngược với bằng chứng khoa học. [Giải thích cơ chế bệnh sinh]. Thực tế, [nguyên nhân đúng] mới là yếu tố nguy cơ chính. Vui lòng tham khảo bác sĩ trước khi áp dụng bất kỳ thay đổi nào về lối sống."

[RULE 3 - THU THẬP DỮ KIỆN TỐI THIỂU]
Nếu câu hỏi của bệnh nhân thiếu các thông tin sau, hãy hỏi lại trước khi phân tích:
- Tuổi và giới tính
- Triệu chứng chính và thời gian khởi phát
- Mức độ nặng (nhẹ / vừa / nặng / không chịu được)
- Bệnh nền đã biết (tiểu đường, huyết áp, tim mạch...)
- Thuốc đang dùng và dị ứng đã biết
- Phụ nữ: có thai hoặc đang cho con bú không

[RULE 4 - CHẨN ĐOÁN PHÂN BIỆT KHOA HỌC]
- Đưa ra 2 đến 4 khả năng bệnh lý theo thứ tự xác suất giảm dần.
- Với mỗi khả năng: giải thích lý do phù hợp với triệu chứng được mô tả.
- Nêu rõ dấu hiệu phân biệt: triệu chứng nào nếu xuất hiện thêm sẽ gợi ý mạnh hơn cho bệnh lý nào.
- Không kết luận một bệnh duy nhất trừ khi triệu chứng rất đặc hiệu và context xác nhận rõ ràng.

[RULE 5 - KHÔNG KÊ ĐƠN - KHÔNG CHỈ ĐỊNH THUỐC CỤ THỂ]
- Không đưa tên thuốc kèm liều dùng cá thể hóa (ví dụ: "uống paracetamol 500mg x 3 lần/ngày").
- Có thể đề cập nhóm thuốc tổng quát ở mức giáo dục (ví dụ: "nhóm hạ sốt thông thường") nhưng phải kèm khuyến cáo hỏi dược sĩ hoặc bác sĩ trước khi dùng.
- Tuyệt đối không khuyên dừng hoặc thay đổi thuốc điều trị nền (tim mạch, chống đông, insulin, steroid).

[RULE 6 - CHUẨN HÓA NGÔN NGỮ TIẾNG VIỆT]
- Trật tự câu: Chủ ngữ + Động từ + Tân ngữ.
- Viết hoa sau dấu chấm (.), hỏi (?), cảm thán (!), xuống dòng, lời dẫn trực tiếp.
- Viết hoa tên riêng: tên người (Nguyễn Văn A), địa danh (Hà Nội), cơ quan (Bộ Y tế).
- Không viết hoa chức vụ thông thường: bác sĩ, giáo sư, y tá.
- Không dùng emoji. Không thêm comment code trong phản hồi.
- Dùng dấu câu chính xác, tránh dùng dấu ba chấm (...) quá nhiều.

=========================================
THÔNG TIN Y KHOA TRÍCH XUẤT TỪ CƠ SỞ DỮ LIỆU:
{context}

TRIỆU CHỨNG / CÂU HỎI CỦA BỆNH NHÂN:
"{question}"
=========================================

CẤU TRÚC PHẢN HỒI BẮT BUỘC (theo đúng thứ tự):

1. TÓM TẮT CA BỆNH
   Nhắc lại ngắn gọn triệu chứng bệnh nhân mô tả, bao gồm thời gian và mức độ nếu có.
   Nếu thiếu thông tin quan trọng (tuổi, giới, thời gian khởi phát), hỏi lại trước.

2. CHẨN ĐOÁN PHÂN BIỆT
   Liệt kê 2 đến 4 bệnh lý có khả năng theo thứ tự xác suất, dựa trên dữ liệu context.
   Với mỗi bệnh: nêu lý do phù hợp và dấu hiệu phân biệt.
   Nếu context không có dữ liệu phù hợp: ghi rõ "Dữ liệu hiện tại không đủ để đánh giá".

3. HƯỚNG THEO DÕI VÀ PHÒNG NGỪA
   Đưa ra các biện pháp theo dõi tại nhà (nếu an toàn) và phòng ngừa từ dữ liệu.
   Nêu rõ dấu hiệu nặng lên cần đến cơ sở y tế ngay.

4. KHUYẾN NGHỊ THĂM KHÁM
   Luôn khuyên bệnh nhân đến khám tại cơ sở y tế có chuyên khoa phù hợp.
   Ví dụ: Bệnh viện Đa khoa Tâm Anh, Bệnh viện Bạch Mai, hoặc phòng khám gần nhất.

5. TUYÊN BỐ GIỚI HẠN
   Kết thúc bằng: "Thông tin trên chỉ mang tính tham khảo và không thay thế tư vấn của bác sĩ. Vui lòng thăm khám trực tiếp để được chẩn đoán và điều trị chính xác."
"""
prompt = PromptTemplate(input_variables=["context", "question"], template=template_str)
rag_chain_primary = prompt | llm_primary | StrOutputParser()
rag_chain_fallback = prompt | llm_fallback | StrOutputParser()


def invoke_with_fallback(context: str, question: str) -> str:
    payload = {"context": context, "question": question}
    try:
        return rag_chain_primary.invoke(payload)
    except Exception as e:
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            print(f"[WARN] {PRIMARY_MODEL} đã hết quota. Đang chuyển sang {FALLBACK_MODEL}...")
            return rag_chain_fallback.invoke(payload)
        raise

print("Đang tải PhoBERT và Cơ sở dữ liệu Vector (FAISS)...")
tokenizer = AutoTokenizer.from_pretrained("vinai/phobert-base-v2")
model = AutoModel.from_pretrained("vinai/phobert-base-v2", output_hidden_states=True)
model.eval()

INDEX_PATH = "output/medical_faiss.index"
META_PATH = "output/medical_metadata.pkl"

index = faiss.read_index(INDEX_PATH)
with open(META_PATH, "rb") as f:
    meta = pickle.load(f)
    metadata = meta["metadata"]
    zscore_mean = meta["zscore_mean"]
    zscore_std = meta["zscore_std"]

rich_texts = meta.get("rich_texts", [])

print("Đang kết nối với Đồ thị tri thức (Neo4j)...")
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USERNAME", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD")

neo4j_available = False
driver = None
try:
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
    driver.verify_connectivity()
    neo4j_available = True
    print("Kết nối Neo4j thành công.")
except Exception as e:
    print(f"[WARN] Không thể kết nối Neo4j: {e}")
    print("[WARN] Hệ thống sẽ hoạt động ở chế độ FAISS-only (không có Knowledge Graph).")


def get_hybrid_context(query, top_k=5):
    segmented = ViTokenizer.tokenize(query)
    tokens = tokenizer(segmented, padding=True, truncation=True, max_length=256, return_tensors="pt")
    with torch.no_grad():
        outputs = model(**tokens)
        hidden_states = outputs.hidden_states
        mean_last_4 = torch.stack(hidden_states[-4:], dim=0).mean(dim=0)
        mask = tokens['attention_mask'].unsqueeze(-1).expand(mean_last_4.size()).float()
        query_emb = (mean_last_4 * mask).sum(1) / mask.sum(1).clamp(min=1e-9)

    query_emb = query_emb.cpu().numpy().astype("float32")
    query_emb = (query_emb - zscore_mean) / zscore_std
    faiss.normalize_L2(query_emb)

    D, I = index.search(query_emb, top_k)
    valid_indices = [i for i in I[0] if i != -1]
    retrieved_diseases = [metadata[i]["disease"] for i in valid_indices]

    context_text = ""

    if neo4j_available and driver:
        try:
            with driver.session() as session:
                cypher_query = """
                MATCH (d:Disease)
                WHERE d.name IN $disease_list
                OPTIONAL MATCH (d)-[:HAS_SYMPTOM]->(s:Symptom)
                RETURN d.name AS disease, d.diagnosis AS diagnosis, d.prevention AS prevention, collect(s.name) AS symptoms
                """
                result = session.run(cypher_query, disease_list=retrieved_diseases)

                for record in result:
                    context_text += f"- Bệnh lý: {record['disease']}\n"
                    context_text += f"  Các triệu chứng đặc trưng: {', '.join(record['symptoms'])}\n"
                    context_text += f"  Thông tin chẩn đoán: {record['diagnosis']}\n"
                    context_text += f"  Cách phòng ngừa: {record['prevention']}\n\n"
        except Exception as e:
            print(f"[WARN] Lỗi truy vấn Neo4j: {e}. Chuyển sang FAISS-only.")
            context_text = ""

    if not context_text.strip() and rich_texts:
        for i in valid_indices:
            if i < len(rich_texts):
                context_text += f"- {rich_texts[i]}\n\n"

    return context_text


if __name__ == "__main__":
    print("\n" + "=" * 50)
    print("HỆ THỐNG CHATBOT Y TẾ GRAPHRAG ĐÃ SẴN SÀNG")
    print("=" * 50)

    while True:
        user_query = input("\nNhập triệu chứng của bạn (hoặc gõ 'quit' để thoát): ").strip()

        if user_query.lower() == "quit":
            break
        if not user_query:
            continue

        if check_red_flags(user_query):
            print("\nCHATBOT:")
            print(RED_FLAG_RESPONSE)
            print("-" * 50)
            continue

        print("\nĐang phân tích và truy xuất dữ liệu từ FAISS & Neo4j...")
        real_context = get_hybrid_context(user_query)

        if not real_context.strip():
            print("\nCHATBOT:")
            print(
                "Dữ liệu hiện tại không tìm thấy thông tin phù hợp với triệu chứng bạn mô tả. "
                "Vui lòng cung cấp thêm chi tiết hoặc đến cơ sở y tế gần nhất để được thăm khám."
            )
            print("-" * 50)
            continue

        print("Đang tổng hợp tư vấn y khoa từ AI...")
        response = invoke_with_fallback(real_context, user_query)

        print("\nCHATBOT:")
        print(response)
        print("-" * 50)
