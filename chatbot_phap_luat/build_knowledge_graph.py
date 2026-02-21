import os
import json
from pathlib import Path
from dotenv import load_dotenv
from neo4j import GraphDatabase
from tqdm import tqdm

load_dotenv()

DATA_FILE = "output/legal_knowledge.jsonl"
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USERNAME", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD", "password")

VALID_ENTITY_TYPES = {"Subject", "Behavior", "Norm", "Sanction"}
VALID_RELATION_TYPES = {"PROHIBITS", "REQUIRES", "PENALIZES", "REGULATES", "APPLIES_TO", "REFERENCES"}


def clear_database(session):
    session.run("MATCH (n) DETACH DELETE n")
    print("Đã xóa toàn bộ dữ liệu cũ trong Neo4j.")


def create_constraints(session):
    constraints = [
        "CREATE CONSTRAINT IF NOT EXISTS FOR (d:LegalDocument) REQUIRE d.name IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (a:Article) REQUIRE a.id IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (s:Subject) REQUIRE s.name IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (b:Behavior) REQUIRE b.name IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (n:Norm) REQUIRE n.name IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (sc:Sanction) REQUIRE sc.name IS UNIQUE",
    ]
    for constraint in constraints:
        try:
            session.run(constraint)
        except Exception:
            pass
    print("Đã thiết lập ràng buộc dữ liệu (constraints).")


def create_document_node(session, doc_name: str):
    session.run(
        "MERGE (d:LegalDocument {name: $name})",
        name=doc_name,
    )


def create_article_node(session, article_id: str, article_number: str, raw_text: str, doc_name: str, chapter: str, sub_label: str):
    session.run(
        """
        MERGE (a:Article {id: $article_id})
        SET a.number = $number, a.content = $content, a.chapter = $chapter, a.sub_chunk = $sub_label
        WITH a
        MATCH (d:LegalDocument {name: $doc_name})
        MERGE (d)-[:CONTAINS]->(a)
        """,
        article_id=article_id,
        number=article_number,
        content=raw_text[:1000],
        doc_name=doc_name,
        chapter=chapter,
        sub_label=sub_label,
    )


def create_entity_node(session, entity_type: str, entity_name: str, description: str, article_id: str):
    if entity_type not in VALID_ENTITY_TYPES:
        return
    session.run(
        f"""
        MERGE (e:{entity_type} {{name: $name}})
        ON CREATE SET e.description = $description
        WITH e
        MATCH (a:Article {{id: $article_id}})
        MERGE (a)-[:MENTIONS]->(e)
        """,
        name=entity_name,
        description=description,
        article_id=article_id,
    )


def create_relation(session, from_name: str, to_name: str, relation_type: str):
    if relation_type not in VALID_RELATION_TYPES:
        return
    session.run(
        f"""
        MATCH (a {{name: $from_name}})
        MATCH (b {{name: $to_name}})
        MERGE (a)-[:{relation_type}]->(b)
        """,
        from_name=from_name,
        to_name=to_name,
    )


def build_knowledge_graph():
    if not Path(DATA_FILE).exists():
        print(f"[ERROR] Không tìm thấy tệp dữ liệu: {DATA_FILE}")
        print("Hãy chạy extract_knowledge.py trước.")
        return

    articles = []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    articles.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

    print(f"Đang kết nối Neo4j tại {NEO4J_URI}...")
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
    driver.verify_connectivity()
    print("Kết nối thành công.\n")

    with driver.session() as session:
        clear_database(session)
        create_constraints(session)

        for art in tqdm(articles, desc="Đang nạp điều luật vào đồ thị"):
            doc_name = art.get("_file", "Unknown").replace(".txt", "")
            article_number = art.get("article_number", "?")
            raw_text = art.get("raw_text", "")
            sub_label = art.get("sub_chunk_label") or "full"
            chapter = art.get("chapter", "")
            article_id = f"{doc_name}__Dieu{article_number}__{sub_label}"

            create_document_node(session, doc_name)
            create_article_node(session, article_id, article_number, raw_text, doc_name, chapter, sub_label)

            for entity in art.get("entities", []):
                etype = entity.get("type", "").strip()
                ename = entity.get("name", "").strip()
                edesc = entity.get("description", "").strip()
                if etype and ename:
                    create_entity_node(session, etype, ename, edesc, article_id)

            for rel in art.get("relations", []):
                from_name = rel.get("from", "").strip()
                to_name = rel.get("to", "").strip()
                rel_type = rel.get("type", "").strip().upper()
                if from_name and to_name and rel_type:
                    create_relation(session, from_name, to_name, rel_type)

    print(f"\nHoàn thành xây dựng đồ thị tri thức.")
    print(f"  Tổng số điều luật nạp: {len(articles)}")
    driver.close()


if __name__ == "__main__":
    build_knowledge_graph()
