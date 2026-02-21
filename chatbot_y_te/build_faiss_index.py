import json
import pickle
import numpy as np
import faiss
import torch
from transformers import AutoModel, AutoTokenizer
from pyvi import ViTokenizer
from pathlib import Path

DATA_PATH = "output/vinmec_data.json"
INDEX_PATH = "output/medical_faiss.index"
META_PATH  = "output/medical_metadata.pkl"
MODEL_ID   = "vinai/phobert-base-v2"
MAX_LEN    = 256
BATCH_SIZE = 16

Path("output").mkdir(exist_ok=True)

print("1. Loading PhoBERT...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
model     = AutoModel.from_pretrained(MODEL_ID)
model.eval()
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
model.to(device)
print(f"   Device: {device}")

print("2. Loading data...")
data = json.load(open(DATA_PATH, "r", encoding="utf-8"))
print(f"   Records: {len(data)}")

def build_rich_text(record):
    parts = []
    parts.append(f"bệnh: {record.get('disease', '').strip()}")
    specialties = record.get("specialties", [])
    if specialties:
        parts.append(f"chuyên khoa: {', '.join(specialties)}")
    symptoms = record.get("symptoms", [])
    if symptoms:
        parts.append(f"triệu chứng: {', '.join(symptoms)}")
    diagnosis = record.get("diagnosis", "").strip()
    if diagnosis:
        parts.append(f"chẩn đoán: {diagnosis[:300]}")
    prevention = record.get("prevention", "").strip()
    if prevention:
        parts.append(f"phòng ngừa: {prevention[:200]}")
    return ". ".join(parts)

def encode_texts(texts):
    all_embeddings = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i : i + BATCH_SIZE]
        segmented = [ViTokenizer.tokenize(t) for t in batch]
        encoded = tokenizer(
            segmented,
            padding=True,
            truncation=True,
            max_length=MAX_LEN,
            return_tensors="pt"
        ).to(device)
        with torch.no_grad():
            output = model(**encoded, output_hidden_states=True)
        hidden_states = output.hidden_states
        last_4 = torch.stack(hidden_states[-4:], dim=0)
        mean_last_4 = last_4.mean(dim=0)
        mask = encoded["attention_mask"].unsqueeze(-1).float()
        embeddings = (mean_last_4 * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
        all_embeddings.append(embeddings.cpu().numpy())
        if (i // BATCH_SIZE + 1) % 5 == 0:
            print(f"   Encoded {i + len(batch)}/{len(texts)} records")
    return np.vstack(all_embeddings).astype("float32")

print("3. Building rich text corpus...")
rich_texts = [build_rich_text(r) for r in data]
metadata   = [{"disease": r["disease"], "specialties": r.get("specialties", []), "symptoms": r.get("symptoms", [])} for r in data]

print("4. Encoding embeddings (this may take 10-20 minutes on CPU)...")
embeddings = encode_texts(rich_texts)
print(f"   Embeddings shape: {embeddings.shape}")

print("5. Z-score normalization...")
mean_vec = embeddings.mean(axis=0)
std_vec  = embeddings.std(axis=0) + 1e-9
embeddings = (embeddings - mean_vec) / std_vec
print(f"   Mean norm before L2: {np.linalg.norm(embeddings, axis=1).mean():.4f}")

print("6. Building FAISS index...")
faiss.normalize_L2(embeddings)
index = faiss.IndexFlatIP(embeddings.shape[1])
index.add(embeddings)
print(f"   Total vectors in index: {index.ntotal}")

print("7. Saving to disk...")
faiss.write_index(index, INDEX_PATH)
with open(META_PATH, "wb") as f:
    pickle.dump({
        "metadata": metadata,
        "rich_texts": rich_texts,
        "zscore_mean": mean_vec,
        "zscore_std": std_vec,
    }, f)

print(f"   Saved index    -> {INDEX_PATH}")
print(f"   Saved metadata -> {META_PATH}")
print(f"   (includes zscore_mean, zscore_std for query transform)")
print("Done.")
