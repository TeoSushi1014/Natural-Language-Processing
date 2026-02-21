import json
import pickle
import numpy as np
import faiss
import torch
from transformers import AutoModel, AutoTokenizer
from pyvi import ViTokenizer

INDEX_PATH = "output/medical_faiss.index"
META_PATH  = "output/medical_metadata.pkl"
MODEL_ID   = "vinai/phobert-base-v2"
TOP_K      = 5

print("Đang tải PhoBERT...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
model     = AutoModel.from_pretrained(MODEL_ID)
model.eval()
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model.to(device)

print("Đang tải FAISS index...")
index = faiss.read_index(INDEX_PATH)
with open(META_PATH, "rb") as f:
    store = pickle.load(f)
metadata   = store["metadata"]
zscore_mean = store["zscore_mean"]
zscore_std  = store["zscore_std"]

def embed_query(text):
    segmented = ViTokenizer.tokenize(text)
    encoded = tokenizer(
        segmented,
        return_tensors="pt",
        max_length=256,
        truncation=True,
        padding=True
    ).to(device)
    with torch.no_grad():
        output = model(**encoded, output_hidden_states=True)
    hidden_states = output.hidden_states
    last_4 = torch.stack(hidden_states[-4:], dim=0)
    mean_last_4 = last_4.mean(dim=0)
    mask = encoded["attention_mask"].unsqueeze(-1).float()
    emb = (mean_last_4 * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
    emb = emb.cpu().numpy().astype("float32")
    emb = (emb - zscore_mean) / zscore_std
    faiss.normalize_L2(emb)
    return emb

def search(query, top_k=TOP_K):
    emb = embed_query(query)
    distances, indices = index.search(emb, top_k)
    results = []
    for rank, (idx, score) in enumerate(zip(indices[0], distances[0]), start=1):
        meta = metadata[idx]
        results.append({
            "rank": rank,
            "disease": meta["disease"],
            "specialties": meta.get("specialties", []),
            "score": float(score)
        })
    return results

print("\nHệ thống sẵn sàng. Gõ 'quit' để thoát.\n")

while True:
    query = input("Nhập triệu chứng: ").strip()
    if query.lower() in ("quit", "exit", "q"):
        break
    if not query:
        continue

    results = search(query)
    print(f"\nTop {TOP_K} bệnh liên quan đến: '{query}'")
    print("-" * 50)
    for r in results:
        specialties = ", ".join(r["specialties"]) if r["specialties"] else "Chưa phân loại"
        print(f"{r['rank']}. {r['disease']}")
        print(f"   Chuyên khoa: {specialties}")
        print(f"   Độ tương đồng: {r['score']:.4f}")
    print()
