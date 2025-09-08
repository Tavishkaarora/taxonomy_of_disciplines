# src/build_vocab.py
from pathlib import Path
from typing import Dict, Any, List
from collections import defaultdict
import json

from src.taxonomy import load_graphml, extract_nodes_edges

GRAPH_PATH = "data/taxonomy/Taxonomy_of_Disciplines.repaired.graphml"
OUT_DIR = Path("data/vocab")

def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    G = load_graphml(GRAPH_PATH)
    nodes, edges = extract_nodes_edges(G)

    # Index nodes by id and by type
    by_id: Dict[str, Dict[str, Any]] = {n["id"]: n for n in nodes}
    by_type: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for n in nodes:
        by_type[n["type"]].append(n)

    # Build parent map from edges (directed: parent -> child)
    parent_of_child: Dict[str, str] = {}  # child_id -> parent_id
    for e in edges:
        src, dst = e["src"], e["dst"]
        if src in by_id and dst in by_id:
            parent_of_child[dst] = src  # latest wins (taxonomy should be unique anyway)

    # Compose vocab lists with explicit parents
    disciplines = [{"id": n["id"], "name": n["name"]} for n in by_type.get("Discipline", [])]

    subdisciplines = []
    for sd in by_type.get("SubDiscipline", []):
        pid = parent_of_child.get(sd["id"])
        ptype = by_id.get(pid, {}).get("type") if pid else None
        subdisciplines.append({
            "id": sd["id"],
            "name": sd["name"],
            "parent_discipline_id": pid if ptype == "Discipline" else None
        })

    specializations = []
    for sp in by_type.get("Specialization", []):
        pid = parent_of_child.get(sp["id"])
        ptype = by_id.get(pid, {}).get("type") if pid else None
        specializations.append({
            "id": sp["id"],
            "name": sp["name"],
            "parent_subdiscipline_id": pid if ptype == "SubDiscipline" else None
        })

    # (Optional) stable sort by name for nicer diffs
    keyfn = lambda x: x["name"].lower()
    disciplines.sort(key=keyfn)
    subdisciplines.sort(key=keyfn)
    specializations.sort(key=keyfn)

    # Write vocab files
    (OUT_DIR / "disciplines.json").write_text(json.dumps(disciplines, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "subdisciplines.json").write_text(json.dumps(subdisciplines, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "specializations.json").write_text(json.dumps(specializations, ensure_ascii=False, indent=2), encoding="utf-8")

    # Parents and node types
    (OUT_DIR / "parents.json").write_text(json.dumps(parent_of_child, ensure_ascii=False, indent=2), encoding="utf-8")
    node_types = {n["id"]: n["type"] for n in nodes}
    (OUT_DIR / "node_types.json").write_text(json.dumps(node_types, ensure_ascii=False, indent=2), encoding="utf-8")

    # Summary
    print("Wrote vocab to:", OUT_DIR.as_posix())
    print(f"  disciplines:     {len(disciplines)}")
    print(f"  subdisciplines:  {len(subdisciplines)} (with parent_discipline_id)")
    print(f"  specializations: {len(specializations)} (with parent_subdiscipline_id)")
    # Quick sanity: how many missing parents?
    missing_sd = sum(1 for x in subdisciplines if x["parent_discipline_id"] is None)
    missing_sp = sum(1 for x in specializations if x["parent_subdiscipline_id"] is None)
    if missing_sd or missing_sp:
        print(f"  (note) missing parents – subdisciplines: {missing_sd}, specializations: {missing_sp}")

if __name__ == "__main__":
    main()
