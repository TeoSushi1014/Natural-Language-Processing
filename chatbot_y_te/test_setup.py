import torch
import faiss
import numpy as np
from transformers import AutoModel, AutoTokenizer
from pyvi import ViTokenizer

print("==================================================")
print("Testing PhoBERT + FAISS Integration")
print("==================================================")

print("1. Loading PhoBERT model...")
model_id = "vinai/phobert-base-v2"
phobert = AutoModel.from_pretrained(model_id)
tokenizer = AutoTokenizer.from_pretrained(model_id)
phobert.eval()
print("✓ PhoBERT loaded successfully!")

print()
print("2. Testing Vietnamese text encoding...")
sentences = [
    "Bệnh nhân bị đau đầu và sốt cao",
    "Triệu chứng gồm ho khan và khó thở",
    "Đau bụng dữ dội kèm buồn nôn"
]
segmented = [ViTokenizer.tokenize(s) for s in sentences]

embeddings = []
with torch.no_grad():
    for s in segmented:
        input_ids = tokenizer.encode(s, return_tensors="pt", max_length=256, truncation=True)
        out = phobert(input_ids)
        emb = out.last_hidden_state[:, 0, :].cpu().numpy()[0]
        embeddings.append(emb)

embeddings = np.array(embeddings).astype("float32")
print("✓ Generated embeddings shape:", embeddings.shape)

print()
print("3. Testing FAISS vector search...")
faiss.normalize_L2(embeddings)
index = faiss.IndexFlatIP(embeddings.shape[1])
index.add(embeddings)

distances, indices = index.search(embeddings[0:1], 2)
print("✓ Search successful!")
for rank, (idx, dist) in enumerate(zip(indices[0], distances[0]), start=1):
    print(f"{rank}. {sentences[idx]} (similarity: {float(dist):.4f})")

print("==================================================")
print("✓ All tests passed!")
print("==================================================")
