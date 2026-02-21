from neo4j import GraphDatabase
import json

URI = "bolt://localhost:7687"
AUTH = ("neo4j", "1RGp6AzoyLQ9ysA1mu0aunzvj75o2Y18nm7k9gxG0YPjY6dWdQbHibe97ZNt2ruge421vNzR1KUTkiNmrzNXjjLz1Tip3tvVxwMp")

def build_knowledge_graph(file_path):
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    with GraphDatabase.driver(URI, auth=AUTH) as driver:
        with driver.session() as session:
            for item in data:
                disease_name = item.get("disease", "").strip()
                if not disease_name:
                    continue

                diagnosis = item.get("diagnosis", "").strip()
                prevention = item.get("prevention", "").strip()
                symptoms = item.get("symptoms", [])
                specialties = item.get("specialties", [])

                query_disease = """
                MERGE (d:Disease {name: $disease_name})
                SET d.diagnosis = $diagnosis, d.prevention = $prevention
                """
                session.run(query_disease, disease_name=disease_name, diagnosis=diagnosis, prevention=prevention)

                for sym in symptoms:
                    sym_name = sym.strip()
                    if sym_name:
                        query_sym = """
                        MATCH (d:Disease {name: $disease_name})
                        MERGE (s:Symptom {name: $sym_name})
                        MERGE (d)-[:HAS_SYMPTOM]->(s)
                        """
                        session.run(query_sym, disease_name=disease_name, sym_name=sym_name)

                for spec in specialties:
                    spec_name = spec.strip()
                    if spec_name:
                        query_spec = """
                        MATCH (d:Disease {name: $disease_name})
                        MERGE (sp:Specialty {name: $spec_name})
                        MERGE (d)-[:BELONGS_TO]->(sp)
                        """
                        session.run(query_spec, disease_name=disease_name, spec_name=spec_name)
    print("Graph generation completed.")

if __name__ == "__main__":
    build_knowledge_graph("output/vinmec_data.json")
