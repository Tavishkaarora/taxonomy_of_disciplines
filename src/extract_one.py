# src/extract_one.py
import json
from pathlib import Path
from src.prompt import build_messages
from src.llm_client import call_llm
from src.validator import validate_and_score

VOCAB_DIR = Path("data/vocab")
OUT_DIR = Path("outputs")
OUT_DIR.mkdir(parents=True, exist_ok=True)

def load_vocab():
    disciplines = json.loads((VOCAB_DIR / "disciplines.json").read_text(encoding="utf-8"))
    subdisciplines = json.loads((VOCAB_DIR / "subdisciplines.json").read_text(encoding="utf-8"))
    specializations = json.loads((VOCAB_DIR / "specializations.json").read_text(encoding="utf-8"))
    parents = json.loads((VOCAB_DIR / "parents.json").read_text(encoding="utf-8"))
    node_types = json.loads((VOCAB_DIR / "node_types.json").read_text(encoding="utf-8"))
    # Optional: quick id->name map for filling names during implied-discipline add
    id2name = {x["id"]: x["name"] for x in disciplines + subdisciplines + specializations}
    return disciplines, subdisciplines, specializations, parents, node_types, id2name

def normalize_person(raw: dict) -> dict:
    return {
        "person_id": raw.get("profile_url") or raw.get("name"),
        "name": raw.get("name"),
        "title": raw.get("title"),
        "class_year": raw.get("class_year"),
        "location": raw.get("location"),
        "category": raw.get("category"),
        "bio": raw.get("bio"),
        "story": raw.get("story"),
        "tagline": raw.get("tagline"),
        "profile_url": raw.get("profile_url"),
        "social_links": raw.get("social_links", []),
    }

def postprocess_contacts(person: dict) -> dict:
    website = None
    for s in person.get("social_links", []):
        if s.get("platform", "").lower() in {"website", "site"}:
            website = s.get("url")
    return {
        "email": None,
        "website": website,
        "social_links": person.get("social_links", []),
    }

def ensure_contacts(result_obj: dict, person_norm: dict):
    """If contacts missing or empty, populate from the person’s social_links/website."""
    if not isinstance(result_obj.get("contacts"), dict) or not result_obj["contacts"]:
        result_obj["contacts"] = postprocess_contacts(person_norm)

def enforce_level_and_parents(result_labels: dict, parents_map: dict, node_types: dict):
    """Drop items whose IDs don't match the expected level type, and backfill parents from taxonomy."""
    def keep_of_type(items, want_type):
        kept = []
        for it in items:
            nid = it.get("id")
            if node_types.get(nid) == want_type:
                kept.append(it)
        return kept

    # Ensure correct level typing
    result_labels["disciplines"] = keep_of_type(result_labels.get("disciplines", []), "Discipline")
    result_labels["subdisciplines"] = keep_of_type(result_labels.get("subdisciplines", []), "SubDiscipline")
    result_labels["specializations"] = keep_of_type(result_labels.get("specializations", []), "Specialization")

    # Backfill parents from taxonomy
    for sd in result_labels["subdisciplines"]:
        sd.setdefault("parent_discipline_id", parents_map.get(sd["id"]))
    for sp in result_labels["specializations"]:
        sp.setdefault("parent_subdiscipline_id", parents_map.get(sp["id"]))

def add_implied_disciplines(accepted: dict, parents_map: dict, node_types: dict, id2name: dict | None = None):
    """
    Ensure that for every accepted SubDiscipline/Specialization, the ancestor Discipline is also present.
    If missing, add it with final_confidence=1.0 (reason: inferred from accepted child).
    """
    existing = {d["id"] for d in accepted.get("disciplines", [])}

    def walk_to_discipline(child_id: str):
        cur = child_id
        # follow the taxonomy upwards until we hit a Discipline or no parent
        while cur in parents_map:
            parent = parents_map[cur]
            if node_types.get(parent) == "Discipline":
                yield parent
                break
            cur = parent

    to_add = []
    # From accepted subdisciplines
    for sd in accepted.get("subdisciplines", []):
        for did in walk_to_discipline(sd["id"]):
            if did not in existing:
                to_add.append({
                    "id": did,
                    "name": (id2name or {}).get(did),
                    "confidence": 1.0,
                    "rationale": "inferred from accepted subdiscipline",
                    "final_confidence": 1.0
                })
                existing.add(did)

    # From accepted specializations
    for sp in accepted.get("specializations", []):
        for did in walk_to_discipline(sp["id"]):
            if did not in existing:
                to_add.append({
                    "id": did,
                    "name": (id2name or {}).get(did),
                    "confidence": 1.0,
                    "rationale": "inferred from accepted specialization",
                    "final_confidence": 1.0
                })
                existing.add(did)

    if to_add:
        accepted["disciplines"].extend(to_add)

def run_for_person(person_raw_path: str):
    raw = json.loads(Path(person_raw_path).read_text(encoding="utf-8"))
    person = normalize_person(raw)

    disciplines, subdisciplines, specializations, parents, node_types, id2name = load_vocab()
    system, user = build_messages(person, disciplines, subdisciplines, specializations)
    result = call_llm(system, user)

    # Ensure labels container exists
    result.setdefault("labels", {"disciplines": [], "subdisciplines": [], "specializations": []})

    # Enforce correct levels + fill parents for hierarchy validation
    enforce_level_and_parents(result["labels"], parents, node_types)

    # Ensure contacts/education present (and contacts not empty)
    ensure_contacts(result, person)
    if "education" not in result or not isinstance(result["education"], list):
        result["education"] = []

    # Score & split into accepted vs review (with parent/type checks)
    accepted, review = validate_and_score(result, parents, min_conf=0.80, node_types=node_types)

    # Make sure all ancestor disciplines are included based on accepted children
    add_implied_disciplines(accepted, parents, node_types, id2name=id2name)

    # Prepare row for downstream graph load
    person_row = {
        "person_id": result.get("person_id", person["person_id"]),
        "name": result.get("name", person["name"]),
        "profile_url": result.get("profile_url", person["profile_url"]),
        "class_year": result.get("class_year", person.get("class_year")),
        "category": result.get("category", person.get("category")),
        "contacts": result.get("contacts"),
        "education": result.get("education"),
        "labels": accepted,                 # accepted-only for graph
        "raw_labels_model": result.get("labels"),  # keep model output too (post-enforcement)
    }

    with open(OUT_DIR / "accepted.jsonl", "a", encoding="utf-8") as fa:
        fa.write(json.dumps(person_row, ensure_ascii=False) + "\n")

    with open(OUT_DIR / "review_queue.jsonl", "a", encoding="utf-8") as fr:
        review_row = {**person_row, "labels": review}
        fr.write(json.dumps(review_row, ensure_ascii=False) + "\n")

    print("Done. Wrote to outputs/accepted.jsonl and outputs/review_queue.jsonl")

if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        print("Usage: python -m src.extract_one <path-to-person-json>")
        sys.exit(1)
    run_for_person(sys.argv[1])
