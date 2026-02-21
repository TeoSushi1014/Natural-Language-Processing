import os
import re
import json
import time
import requests
from pathlib import Path
from tqdm import tqdm

DATA_RAW_DIR = "data_raw"
OUTPUT_DIR = "output"
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "legal_knowledge.jsonl")
OLLAMA_API_URL = "http://localhost:11434/api/generate"
QWEN_MODEL = "qwen2.5:7b"
WORD_LIMIT_PER_CHUNK = 500
NUM_CTX = 4096
TEMPERATURE = 0.1
REQUEST_TIMEOUT = 300

RE_LAW_NAME = re.compile(
    r"^(LUẬT|BỘ\s+LUẬT|NGHỊ\s+ĐỊNH|PHÁP\s+LỆNH|HIẾN\s+PHÁP)\b",
    re.IGNORECASE,
)
RE_CHAPTER = re.compile(r"^CHƯƠNG\s+[IVXLCDMivxlcdm\d]+", re.IGNORECASE)
RE_SECTION = re.compile(r"^MỤC\s+\d+", re.IGNORECASE)
RE_ARTICLE = re.compile(r"^Điều\s+(\d+[a-z]?)\.", re.IGNORECASE)
RE_CLAUSE = re.compile(r"^(\d+)\.\s+")

Path(OUTPUT_DIR).mkdir(exist_ok=True)

EXTRACT_PROMPT_TEMPLATE = """Bạn là AI chuyên trích xuất dữ liệu pháp luật Việt Nam. Nhiệm vụ là chuyển đổi văn bản luật thành JSON.
KHÔNG giải thích. KHÔNG chào hỏi. KHÔNG viết markdown. Chỉ trả về chuỗi JSON thô hợp lệ.

Phần [NGỮ CẢNH] ở đầu văn bản cung cấp bối cảnh cấu trúc (tên luật, chương, mục). Hãy sử dụng thông tin này để điền chính xác trường "title" và xác định đúng chủ thể pháp lý.

Cấu trúc JSON bắt buộc:
{{"article_number":"<số điều>","title":"<tiêu đề điều luật nếu có, để trống nếu không có>","chapter":"<tên chương từ ngữ cảnh>","entities":[{{"type":"<Subject|Behavior|Norm|Sanction>","name":"<tên>","description":"<mô tả ngắn>"}}],"relations":[{{"from":"<tên thực thể nguồn>","to":"<tên thực thể đích>","type":"<PROHIBITS|REQUIRES|PENALIZES|REGULATES|APPLIES_TO|REFERENCES>"}}]}}

Quy tắc đặt tên: Dùng tên thực thể nhất quán (ví dụ: "người lao động" phải giống nhau trong cả entities lẫn relations). Không đổi tên cùng một đối tượng ở các phần khác nhau.

[QUY TẮc GIẢI QUYẾT THAM CHIẾU CHÉO]: Nếu văn bản có cụm từ dạng "đối tượng quy định tại Điều X" hoặc "điều kiện nêu tại Khoản Y", KHÔNG được tạo Entity có tên chứa cụm "quy định tại" hoặc "nêu tại". Thay vào đó, tạo một Relation loại REFERENCES với trường "to" là tên điều luật được dẫn chiếu (ví dụ: "Điều 14" hoặc "Khoản 2 Điều 14").

Loại thực thể:
- Subject: chủ thể pháp lý (cá nhân, tổ chức, cơ quan)
- Behavior: hành vi pháp lý (bị cấm, bắt buộc, được phép)
- Norm: quy phạm (điều kiện, tiêu chuẩn, quy định)
- Sanction: chế tài (hình phạt, phạt tiền, bồi thường)

VĂN BẢN LUẬT:
{article_text}

Bắt đầu ngay bằng dấu {{ và kết thúc bằng dấu }}:"""


def call_ollama(article_text: str) -> str:
    payload = {
        "model": QWEN_MODEL,
        "prompt": EXTRACT_PROMPT_TEMPLATE.format(article_text=article_text),
        "stream": False,
        "options": {
            "temperature": TEMPERATURE,
            "num_ctx": NUM_CTX,
        },
    }
    response = requests.post(OLLAMA_API_URL, json=payload, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.json()["response"]


def _build_chunk_text(
    doc_name: str,
    chapter: str,
    section: str,
    article_title: str,
    content_lines: list[str],
) -> str:
    header = (
        f"[NGỮ CẢNH]\n"
        f"- Văn bản: {doc_name}\n"
        f"- {chapter}\n"
        f"- {section}\n"
        f"---\n"
        f"[NỘI DUNG]\n"
    )
    body = article_title + "\n" + "\n".join(content_lines)
    return header + body


def _sub_chunk_by_clause(
    doc_name: str,
    chapter: str,
    section: str,
    article_title: str,
    article_number: str,
    content_lines: list[str],
) -> list[dict]:
    clauses: list[tuple[str, list[str]]] = []
    current_label = "(khoản 1)"
    current_lines: list[str] = []
    for line in content_lines:
        m = RE_CLAUSE.match(line)
        if m:
            if current_lines:
                clauses.append((current_label, current_lines))
            current_label = f"(khoản {m.group(1)})"
            current_lines = [line]
        else:
            current_lines.append(line)
    if current_lines:
        clauses.append((current_label, current_lines))

    chunks = []
    for label, lines in clauses:
        sub_title = f"{article_title} {label}"
        text = _build_chunk_text(doc_name, chapter, section, sub_title, lines)
        chunks.append({
            "article_number": article_number,
            "sub_chunk_label": label,
            "chunk_text": text,
        })
    return chunks


def parse_legal_document(file_path: Path) -> list[dict]:
    doc_name = file_path.stem
    current_chapter = "Chương: Không xác định"
    current_section = "Mục: Không xác định"
    current_article_title = ""
    current_article_number = ""
    current_content: list[str] = []
    all_chunks: list[dict] = []

    def _flush():
        if not current_article_title:
            return
        text = _build_chunk_text(
            doc_name, current_chapter, current_section,
            current_article_title, current_content,
        )
        word_count = len(text.split())
        if word_count < WORD_LIMIT_PER_CHUNK:
            all_chunks.append({
                "article_number": current_article_number,
                "sub_chunk_label": None,
                "chunk_text": text,
            })
        else:
            sub_chunks = _sub_chunk_by_clause(
                doc_name, current_chapter, current_section,
                current_article_title, current_article_number,
                current_content,
            )
            all_chunks.extend(sub_chunks)

    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if RE_LAW_NAME.match(line):
            doc_name = line[:120]
            continue
        if RE_CHAPTER.match(line):
            _flush()
            current_article_title = ""
            current_article_number = ""
            current_content = []
            current_chapter = line[:120]
            continue
        if RE_SECTION.match(line):
            current_section = line[:120]
            continue
        m_art = RE_ARTICLE.match(line)
        if m_art:
            _flush()
            current_article_number = m_art.group(1)
            current_article_title = line
            current_content = []
            continue
        if current_article_title:
            current_content.append(line)

    _flush()
    return all_chunks


def extract_json_from_response(response: str) -> dict:
    text = response.strip()
    start_idx = text.find("{")
    end_idx = text.rfind("}")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        text = text[start_idx: end_idx + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    return {}


def extract_knowledge_from_file(file_path: Path, output_file: str, processed_articles: set) -> int:
    chunks = parse_legal_document(file_path)
    if not chunks:
        print(f"  [WARN] Không tìm thấy điều luật nào trong: {file_path.name}")
        return 0

    count = 0
    for chunk in tqdm(chunks, desc=f"  Xử lý {file_path.name}", leave=False):
        article_number = chunk["article_number"]
        chunk_text = chunk["chunk_text"]
        sub_label = chunk["sub_chunk_label"]
        article_key = f"{file_path.name}::{article_number}::{sub_label}"

        if article_key in processed_articles:
            continue

        start = time.time()
        try:
            raw_response = call_ollama(chunk_text)
            extracted = extract_json_from_response(raw_response)
            extracted["article_number"] = article_number
            extracted["raw_text"] = chunk_text
            extracted["sub_chunk_label"] = sub_label
            extracted["_file"] = file_path.name
            extracted["_article_key"] = article_key
            extracted.setdefault("entities", [])
            extracted.setdefault("relations", [])
            extracted.setdefault("title", "")
            extracted.setdefault("chapter", "")
        except requests.exceptions.ConnectionError:
            print(f"\n  [ERROR] Không thể kết nối Ollama. Hãy chắc chắn Ollama đang chạy tại {OLLAMA_API_URL}")
            raise
        except requests.exceptions.Timeout:
            print(f"  [WARN] Điều {article_number}{' ' + sub_label if sub_label else ''} vượt quá {REQUEST_TIMEOUT}s. Bỏ qua.")
            extracted = {
                "article_number": article_number, "raw_text": chunk_text,
                "sub_chunk_label": sub_label, "_file": file_path.name,
                "_article_key": article_key, "title": "", "chapter": "",
                "entities": [], "relations": [],
            }
        except Exception as e:
            print(f"  [ERROR] Điều {article_number}: {e}")
            extracted = {
                "article_number": article_number, "raw_text": chunk_text,
                "sub_chunk_label": sub_label, "_file": file_path.name,
                "_article_key": article_key, "title": "", "chapter": "",
                "entities": [], "relations": [],
            }

        with open(output_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(extracted, ensure_ascii=False) + "\n")

        processed_articles.add(article_key)
        elapsed = time.time() - start
        label_str = f" {sub_label}" if sub_label else ""
        tqdm.write(f"    Điều {article_number}{label_str}: {elapsed:.1f}s")
        count += 1

    return count


def main():
    raw_dir = Path(DATA_RAW_DIR)
    txt_files = list(raw_dir.rglob("*.txt"))

    if not txt_files:
        print(f"[ERROR] Không tìm thấy tệp .txt nào trong thư mục '{DATA_RAW_DIR}'.")
        return

    print(f"Đã tìm thấy {len(txt_files)} tệp văn bản luật.\n")
    Path(OUTPUT_DIR).mkdir(parents=True, exist_ok=True)

    processed_articles = set()
    processed_files = set()
    if os.path.exists(OUTPUT_FILE):
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        doc = json.loads(line)
                        processed_articles.add(doc.get("_article_key"))
                        processed_files.add(doc.get("_file"))
                    except json.JSONDecodeError:
                        continue
        print(f"[INFO] Khôi phục: {len(processed_articles)} điều luật đã xử lý từ {len(processed_files)} văn bản.")

    for file_path in txt_files:
        print(f"Đang xử lý: {file_path.name}")
        count = extract_knowledge_from_file(file_path, OUTPUT_FILE, processed_articles)
        print(f"  Xong {file_path.name} ({count} điều mới).\n")

    print(f"\nHoàn thành! Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
