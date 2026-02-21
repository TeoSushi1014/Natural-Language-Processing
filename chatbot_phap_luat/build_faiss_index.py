import json
import pickle
import re
import numpy as np
import faiss
import torch
from pathlib import Path
from tqdm import tqdm
from transformers import AutoModel, AutoTokenizer
from pyvi import ViTokenizer

DATA_FILE = "output/legal_knowledge.jsonl"
INDEX_PATH = "vector_db/legal_faiss.index"
META_PATH = "vector_db/legal_metadata.pkl"
MODEL_ID = "vinai/phobert-base-v2"
MAX_LEN = 256
BATCH_SIZE = 16
CHUNK_MAX_CHARS = 500

Path("vector_db").mkdir(exist_ok=True)


def chunk_article_text(raw_text: str, max_chars: int = CHUNK_MAX_CHARS) -> list[str]:
    sentences = re.split(r"(?<=[.;])\s+", raw_text.strip())
    chunks = []
    current = ""
    for sent in sentences:
        if len(current) + len(sent) + 1 <= max_chars:
            current = (current + " " + sent).strip()
        else:
            if current:
                chunks.append(current)
            current = sent[:max_chars]
    if current:
        chunks.append(current)
    return chunks if chunks else [raw_text[:max_chars]]


def encode_texts(texts: list[str], tokenizer, model, device) -> np.ndarray:
    all_embeddings = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i: i + BATCH_SIZE]
        segmented = [ViTokenizer.tokenize(t) for t in batch]
        encoded = tokenizer(
            segmented,
            padding=True,
            truncation=True,
            max_length=MAX_LEN,
            return_tensors="pt",
        ).to(device)
        with torch.no_grad():
            output = model(**encoded, output_hidden_states=True)
        hidden_states = output.hidden_states
        last_4 = torch.stack(hidden_states[-4:], dim=0)
        mean_last_4 = last_4.mean(dim=0)
        mask = encoded["attention_mask"].unsqueeze(-1).float()
        embeddings = (mean_last_4 * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
        all_embeddings.append(embeddings.cpu().numpy())
        if (i // BATCH_SIZE + 1) % 10 == 0:
            print(f"  Đã mã hóa {i + len(batch)}/{len(texts)} đoạn")
    return np.vstack(all_embeddings).astype("float32")


def main():
    if not Path(DATA_FILE).exists():
        print(f"[ERROR] Không tìm thấy tệp dữ liệu: {DATA_FILE}")
        print("Hãy chạy extract_knowledge.py trước.")
        return

    print("1. Đang tải mô hình PhoBERT...")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
    model = AutoModel.from_pretrained(MODEL_ID, output_hidden_states=True)
    model.eval()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    print(f"   Thiết bị: {device}")

    print("2. Đang tải dữ liệu pháp lý (từng điều luật)...")
    articles = []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    articles.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    print(f"   Số lượng điều luật: {len(articles)}")

    print("3. Đang chuẩn bị dữ liệu văn bản...")
    chunks = []
    metadata = []

    for art in tqdm(articles, desc="  Trích xuất văn bản"):
        doc_name = art.get("_file", "").replace(".txt", "")
        article_number = art.get("article_number", "?")
        sub_label = art.get("sub_chunk_label") or "full"
        raw_text = art.get("raw_text", "").strip()

        if not raw_text:
            continue

        chunks.append(raw_text)
        metadata.append({
            "document": doc_name,
            "article_number": article_number,
            "sub_chunk_label": sub_label,
            "chunk_text": raw_text,
        })

    print(f"   Tổng số đoạn văn để nhúng: {len(chunks)}")
    if len(chunks) == 0:
        print("[ERROR] Không có dữ liệu văn bản hợp lệ để xây dựng vector.")
        return

    print("4. Đang mã hóa embeddings (quá trình này có thể mất vài phút trên CPU)...")
    embeddings = encode_texts(chunks, tokenizer, model, device)
    print(f"   Kích thước ma trận: {embeddings.shape}")

    print("5. Đang chuẩn hóa Z-score...")
    mean_vec = embeddings.mean(axis=0)
    std_vec = embeddings.std(axis=0) + 1e-9
    embeddings = (embeddings - mean_vec) / std_vec

    print("6. Đang xây dựng chỉ mục FAISS...")
    faiss.normalize_L2(embeddings)
    index = faiss.IndexFlatIP(embeddings.shape[1])
    index.add(embeddings)
    print(f"   Tổng số vector trong chỉ mục: {index.ntotal}")

    print("7. Đang lưu kết quả vào đĩa...")
    faiss.write_index(index, INDEX_PATH)
    with open(META_PATH, "wb") as f:
        pickle.dump(
            {
                "metadata": metadata,
                "chunks": chunks,
                "zscore_mean": mean_vec,
                "zscore_std": std_vec,
            },
            f,
        )

    print(f"\nHoàn thành.")
    print(f"  Chỉ mục FAISS: {INDEX_PATH}")
    print(f"  Metadata: {META_PATH}")


if __name__ == "__main__":
    main()
