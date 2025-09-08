# src/prompt.py
import re
from typing import Dict, List

MAX_PER_LIST = 60    # cap allowed choices to keep tokens sane (can bump later)
TOP_K = 60

def _text_blob(person: dict) -> str:
    parts = []
    for k in ["name", "title", "class_year", "location", "category", "profile_url", "bio", "story", "tagline"]:
        v = person.get(k)
        if v:
            parts.append(f"{k}: {v}")
    if sl := person.get("social_links"):
        parts.append("social_links: " + ", ".join([f'{x.get("platform")}: {x.get("url")}' for x in sl]))
    return "\n".join(parts)

def _prefilter(choices: List[Dict], text: str, key="name", top_k=TOP_K) -> List[Dict]:
    """
    Very light keyword filter: rank by presence of any word from the choice in text.
    If nothing matches, just return the first N (stable order).
    """
    text_low = text.lower()
    scored = []
    for c in choices:
        name = c.get(key, "")
        # count word overlaps
        tokens = re.findall(r"[a-zA-Z]+", name.lower())
        score = sum(1 for t in tokens if t and t in text_low)
        scored.append((score, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    res = [c for s, c in scored if s > 0][:top_k]
    if not res:
        res = choices[:top_k]
    return res

def build_messages(person: dict, disciplines: List[Dict], subdisciplines: List[Dict], specializations: List[Dict]):
    # Prefilter allowed lists to reduce prompt size
    blob = _text_blob(person)
    d_allow = _prefilter(disciplines, blob)[:MAX_PER_LIST]
    sd_allow = _prefilter(subdisciplines, blob)[:MAX_PER_LIST]
    sp_allow = _prefilter(specializations, blob)[:MAX_PER_LIST]

    system = (
        "You are a strict taxonomy labeler.\n"
        "- Output ONLY valid JSON (no prose) matching the provided schema.\n"
        "- A person may belong to multiple items at ANY level (Disciplines, SubDisciplines, Specializations).\n"
        "- Choose labels ONLY from the allowed lists provided.\n"
        "- Ensure hierarchy consistency: every SubDiscipline must belong to its parent Discipline; every Specialization to its parent SubDiscipline.\n"
        "- For each selection, provide confidence in [0,1] and a one-sentence rationale.\n"
        "- If nothing applies at a level, return an empty array for that level.\n"
    )
    user = {
        "person": person,
        "allowed_values": {
            "disciplines": [{"id": x["id"], "name": x["name"]} for x in d_allow],
            "subdisciplines": [{"id": x["id"], "name": x["name"], "parent_discipline_id": x.get("parent_discipline_id")} for x in sd_allow],
            "specializations": [{"id": x["id"], "name": x["name"], "parent_subdiscipline_id": x.get("parent_subdiscipline_id")} for x in sp_allow],
        },
        "schema_reminder": "Return JSON with keys: person_id, name, labels{disciplines[],subdisciplines[],specializations[]}, education[], contacts{}, profile_url, class_year, category."
    }
    return system, user
