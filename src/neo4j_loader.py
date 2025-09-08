# src/neo4j_loader.py
import os
import json
import argparse
from pathlib import Path
from typing import List, Dict
from neo4j import GraphDatabase
from dotenv import load_dotenv

load_dotenv()

VOCAB = Path("data/vocab")
OUT   = Path("outputs")

def get_driver():
    uri  = os.environ["NEO4J_URI"]           # e.g. bolt+s://<id>.databases.neo4j.io
    user = os.environ["NEO4J_USER"]
    pwd  = os.environ["NEO4J_PASSWORD"]
    if not (uri and user and pwd):
        raise RuntimeError("Missing NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD in env")
    return GraphDatabase.driver(uri, auth=(user, pwd))

def read_jsonl(path: Path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            yield json.loads(line)

def read_vocab_names() -> Dict[str, str]:
    """Build id -> name map from vocab files."""
    id2name = {}
    for fn in ("disciplines.json", "subdisciplines.json", "specializations.json"):
        arr = json.loads((VOCAB / fn).read_text(encoding="utf-8"))
        for x in arr:
            if x.get("id") and x.get("name"):
                id2name[x["id"]] = x["name"]
    return id2name

def load_taxonomy(session):
    disciplines     = json.loads((VOCAB/"disciplines.json").read_text(encoding="utf-8"))
    subdisciplines  = json.loads((VOCAB/"subdisciplines.json").read_text(encoding="utf-8"))
    specializations = json.loads((VOCAB/"specializations.json").read_text(encoding="utf-8"))

    # Upsert nodes
    session.run("""
    UNWIND $rows AS r
    MERGE (d:Discipline {id:r.id})
      ON CREATE SET d.name = r.name
      ON MATCH  SET d.name = coalesce(r.name, d.name)
    """, rows=disciplines)

    session.run("""
    UNWIND $rows AS r
    MERGE (sd:SubDiscipline {id:r.id})
      ON CREATE SET sd.name = r.name
      ON MATCH  SET sd.name = coalesce(r.name, sd.name)
    """, rows=subdisciplines)

    session.run("""
    UNWIND $rows AS r
    MERGE (sp:Specialization {id:r.id})
      ON CREATE SET sp.name = r.name
      ON MATCH  SET sp.name = coalesce(r.name, sp.name)
    """, rows=specializations)

    # (optional) indexes on names to speed name-based matching
    session.run("CREATE INDEX IF NOT EXISTS FOR (n:Discipline) ON (n.name);")
    session.run("CREATE INDEX IF NOT EXISTS FOR (n:SubDiscipline) ON (n.name);")
    session.run("CREATE INDEX IF NOT EXISTS FOR (n:Specialization) ON (n.name);")

    # Wire taxonomy edges
    session.run("""
    UNWIND $rows AS r
    MATCH (d:Discipline {id:r.parent_discipline_id})
    MATCH (sd:SubDiscipline {id:r.id})
    MERGE (d)-[:HAS_SUBDISCIPLINE]->(sd)
    """, rows=[x for x in subdisciplines if x.get("parent_discipline_id")])

    session.run("""
    UNWIND $rows AS r
    MATCH (sd:SubDiscipline {id:r.parent_subdiscipline_id})
    MATCH (sp:Specialization {id:r.id})
    MERGE (sd)-[:HAS_SPECIALIZATION]->(sp)
    """, rows=[x for x in specializations if x.get("parent_subdiscipline_id")])

def create_constraints(session):
    session.run("CREATE CONSTRAINT discipline_id IF NOT EXISTS FOR (n:Discipline) REQUIRE n.id IS UNIQUE;")
    session.run("CREATE CONSTRAINT subdisc_id   IF NOT EXISTS FOR (n:SubDiscipline) REQUIRE n.id IS UNIQUE;")
    session.run("CREATE CONSTRAINT spec_id      IF NOT EXISTS FOR (n:Specialization) REQUIRE n.id IS UNIQUE;")
    session.run("CREATE CONSTRAINT person_id    IF NOT EXISTS FOR (n:Person) REQUIRE n.person_id IS UNIQUE;")

def preprocess_people_rows(raw_rows: List[dict]) -> List[dict]:
    """Flatten complex fields for Neo4j and keep labels as-is."""
    rows = []
    for r in raw_rows:
        contacts = r.get("contacts") or {}
        email = contacts.get("email") if isinstance(contacts, dict) else None
        website = contacts.get("website") if isinstance(contacts, dict) else None

        social_urls = []
        if isinstance(contacts, dict):
            sl = contacts.get("social_links") or []
            if isinstance(sl, list):
                for item in sl:
                    if isinstance(item, dict) and item.get("url"):
                        social_urls.append(item["url"])

        contacts_json = json.dumps(contacts, ensure_ascii=False) if contacts else None
        education_json = json.dumps(r.get("education") or [], ensure_ascii=False)

        rows.append({
            "person_id": r.get("person_id"),
            "name": r.get("name"),
            "profile_url": r.get("profile_url"),
            "class_year": r.get("class_year"),
            "category": r.get("category"),
            "email": email,
            "website": website,
            "social_urls": social_urls,
            "contacts_json": contacts_json,
            "education_json": education_json,
            "labels": r.get("labels") or {"disciplines": [], "subdisciplines": [], "specializations": []},
        })
    return rows

def enrich_label_names(rows: List[dict], id2name: Dict[str,str]):
    """Ensure every label in rows has a 'name' field filled from vocab when missing."""
    for p in rows:
        labs = p.get("labels") or {}
        for key in ("disciplines", "subdisciplines", "specializations"):
            for lab in labs.get(key, []):
                if not lab.get("name") and lab.get("id") in id2name:
                    lab["name"] = id2name[lab["id"]]

def load_people_files(session, files: List[Path], min_conf: float = 0.80, match_by_name: bool = False):
    # read all rows
    raw_rows = []
    for f in files:
        raw_rows.extend(list(read_jsonl(f)))
    if not raw_rows:
        print("No accepted rows found in given files.")
        return

    # preprocess + ensure labels have names
    rows = preprocess_people_rows(raw_rows)
    id2name = read_vocab_names()
    enrich_label_names(rows, id2name)

    # upsert people (with display_name for UI)
    session.run("""
    UNWIND $rows AS p
    MERGE (person:Person {person_id: p.person_id})
      SET person.name          = p.name,
          person.display_name  = p.name,
          person.profile_url   = p.profile_url,
          person.class_year    = p.class_year,
          person.category      = p.category,
          person.email         = p.email,
          person.website       = p.website,
          person.social_urls   = p.social_urls,
          person.contacts_json = p.contacts_json,
          person.education_json= p.education_json
    """, rows=rows)

    # relationship helpers (choose id or name matching)
    if match_by_name:
        # Disciplines by NAME
        session.run(f"""
        UNWIND $rows AS p
        WITH p, [lab IN p.labels.disciplines WHERE coalesce(lab.final_confidence, lab.confidence, 0.0) >= {min_conf}] AS labs
        UNWIND labs AS lab
        MATCH (person:Person {{person_id: p.person_id}})
        MATCH (d:Discipline {{name: lab.name}})
        MERGE (person)-[r:BELONGS_TO]->(d)
          ON CREATE SET r.confidence = coalesce(lab.final_confidence, lab.confidence),
                        r.level = 'Discipline',
                        r.taxon_name = d.name
          ON MATCH  SET r.confidence = coalesce(lab.final_confidence, lab.confidence, r.confidence),
                        r.level = 'Discipline',
                        r.taxon_name = coalesce(d.name, r.taxon_name)
        """, rows=rows)

        # SubDisciplines by NAME
        session.run(f"""
        UNWIND $rows AS p
        WITH p, [lab IN p.labels.subdisciplines WHERE coalesce(lab.final_confidence, lab.confidence, 0.0) >= {min_conf}] AS labs
        UNWIND labs AS lab
        MATCH (person:Person {{person_id: p.person_id}})
        MATCH (sd:SubDiscipline {{name: lab.name}})
        MERGE (person)-[r:BELONGS_TO]->(sd)
          ON CREATE SET r.confidence = coalesce(lab.final_confidence, lab.confidence),
                        r.level = 'SubDiscipline',
                        r.taxon_name = sd.name
          ON MATCH  SET r.confidence = coalesce(lab.final_confidence, lab.confidence, r.confidence),
                        r.level = 'SubDiscipline',
                        r.taxon_name = coalesce(sd.name, r.taxon_name)
        """, rows=rows)

        # Specializations by NAME
        session.run(f"""
        UNWIND $rows AS p
        WITH p, [lab IN p.labels.specializations WHERE coalesce(lab.final_confidence, lab.confidence, 0.0) >= {min_conf}] AS labs
        UNWIND labs AS lab
        MATCH (person:Person {{person_id: p.person_id}})
        MATCH (sp:Specialization {{name: lab.name}})
        MERGE (person)-[r:BELONGS_TO]->(sp)
          ON CREATE SET r.confidence = coalesce(lab.final_confidence, lab.confidence),
                        r.level = 'Specialization',
                        r.taxon_name = sp.name
          ON MATCH  SET r.confidence = coalesce(lab.final_confidence, lab.confidence, r.confidence),
                        r.level = 'Specialization',
                        r.taxon_name = coalesce(sp.name, r.taxon_name)
        """, rows=rows)

    else:
        # default (safer): match taxonomy by ID, but still annotate with names for UI
        session.run(f"""
        UNWIND $rows AS p
        WITH p, [lab IN p.labels.disciplines WHERE coalesce(lab.final_confidence, lab.confidence, 0.0) >= {min_conf}] AS labs
        UNWIND labs AS lab
        MATCH (person:Person {{person_id: p.person_id}})
        MATCH (d:Discipline {{id: lab.id}})
        MERGE (person)-[r:BELONGS_TO]->(d)
          ON CREATE SET r.confidence = coalesce(lab.final_confidence, lab.confidence),
                        r.level = 'Discipline',
                        r.taxon_name = coalesce(lab.name, d.name)
          ON MATCH  SET r.confidence = coalesce(lab.final_confidence, lab.confidence, r.confidence),
                        r.level = 'Discipline',
                        r.taxon_name = coalesce(lab.name, d.name, r.taxon_name)
        """, rows=rows)

        session.run(f"""
        UNWIND $rows AS p
        WITH p, [lab IN p.labels.subdisciplines WHERE coalesce(lab.final_confidence, lab.confidence, 0.0) >= {min_conf}] AS labs
        UNWIND labs AS lab
        MATCH (person:Person {{person_id: p.person_id}})
        MATCH (sd:SubDiscipline {{id: lab.id}})
        MERGE (person)-[r:BELONGS_TO]->(sd)
          ON CREATE SET r.confidence = coalesce(lab.final_confidence, lab.confidence),
                        r.level = 'SubDiscipline',
                        r.taxon_name = coalesce(lab.name, sd.name)
          ON MATCH  SET r.confidence = coalesce(lab.final_confidence, lab.confidence, r.confidence),
                        r.level = 'SubDiscipline',
                        r.taxon_name = coalesce(lab.name, sd.name, r.taxon_name)
        """, rows=rows)

        session.run(f"""
        UNWIND $rows AS p
        WITH p, [lab IN p.labels.specializations WHERE coalesce(lab.final_confidence, lab.confidence, 0.0) >= {min_conf}] AS labs
        UNWIND labs AS lab
        MATCH (person:Person {{person_id: p.person_id}})
        MATCH (sp:Specialization {{id: lab.id}})
        MERGE (person)-[r:BELONGS_TO]->(sp)
          ON CREATE SET r.confidence = coalesce(lab.final_confidence, lab.confidence),
                        r.level = 'Specialization',
                        r.taxon_name = coalesce(lab.name, sp.name)
          ON MATCH  SET r.confidence = coalesce(lab.final_confidence, lab.confidence, r.confidence),
                        r.level = 'Specialization',
                        r.taxon_name = coalesce(lab.name, sp.name, r.taxon_name)
        """, rows=rows)

def default_files():
    return sorted(OUT.glob("*_accepted.jsonl"))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="*", help="List of accepted.jsonl files; default = outputs/*_accepted.jsonl")
    ap.add_argument("--min-conf", type=float, default=0.80, help="Confidence threshold (default 0.80)")
    ap.add_argument("--match-by-name", action="store_true",
                    help="Match taxonomy nodes by their name property instead of id (be careful with duplicate names).")
    args = ap.parse_args()

    files = [Path(f) for f in (args.files or default_files())]
    if not files:
        raise SystemExit("No accepted files found. Provide --files or place *_accepted.jsonl in outputs/.")

    print("Loading from:")
    for f in files:
        print(" -", f)

    with get_driver() as driver, driver.session() as session:
        create_constraints(session)
        load_taxonomy(session)  # idempotent
        load_people_files(session, files, min_conf=args.min_conf, match_by_name=args.match_by_name)
        print("Loaded taxonomy + people into Neo4j.")

if __name__ == "__main__":
    main()
