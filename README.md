# Natural Language Processing Projects

A collection of Vietnamese-domain NLP applications built with GraphRAG, FAISS vector search, and large language models.

## Projects

### 1. Legal Chatbot (`chatbot_phap_luat`)

A retrieval-augmented generation (RAG) chatbot that answers questions about Vietnamese law.

**Key features:**
- Ingests raw legal documents (laws, decrees, circulars, etc.)
- Extracts structured knowledge using an LLM
- Builds a FAISS vector index for semantic search
- Constructs a knowledge graph for relational reasoning
- Exposes a REST API for querying

**Pipeline:**
```
data_raw/ → extract_knowledge.py → output/legal_knowledge.jsonl
                                 → build_faiss_index.py → vector_db/
                                 → build_knowledge_graph.py
```

**Run:**
```bash
pip install -r requirements.txt
python build_faiss_index.py
python api.py
```

---

### 2. Medical Chatbot (`chatbot_y_te`)

A GraphRAG-based chatbot for medical question answering sourced from Vinmec health articles.

**Key features:**
- Crawls and cleans medical articles from Vinmec
- Builds a FAISS vector index and a knowledge graph
- Answers health questions using graph-enhanced retrieval
- Ships with a Next.js frontend

**Pipeline:**
```
vinmec_crawl.py → vinmec_data.txt → output/vinmec_data.csv
                                  → build_faiss_index.py
                                  → build_knowledge_graph.py
```

**Run backend:**
```bash
pip install -r requirements.txt
python api.py
```

**Run frontend:**
```bash
cd frontend
npm install
npm run dev
```

---

## Requirements

- Python 3.10+
- An OpenAI-compatible API key (set as `OPENAI_API_KEY` environment variable)
- Node.js 18+ (for the medical chatbot frontend)

## Structure

```
.
├── chatbot_phap_luat/   # Vietnamese legal chatbot
│   ├── data_raw/        # Raw legal documents
│   ├── output/          # Extracted knowledge (JSONL)
│   └── vector_db/       # FAISS index (git-ignored)
├── chatbot_y_te/        # Vietnamese medical chatbot
│   ├── frontend/        # Next.js UI
│   └── output/          # Processed data & indexes
├── report/              # Project report
└── theory/              # Background reading
```
