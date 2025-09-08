# src/validator.py
from typing import Dict, Tuple

def validate_and_score(
    result: dict,
    parent_of_child: Dict[str, str],
    min_conf: float = 0.80,
    node_types: Dict[str, str] | None = None,
) -> Tuple[dict, dict]:
    """
    Splits model results into (accepted, review), computing final_confidence.

    Scoring:
      - Disciplines: final = model_conf
      - SubDisciplines: final = 0.8*model_conf + 0.2*(1 if parent_ok else 0)
      - Specializations: final = 0.8*model_conf + 0.2*(1 if parent_ok else 0)

    parent_ok() checks BOTH:
      - taxonomy parent id matches
      - taxonomy parent type is correct (Discipline for subdisc, SubDiscipline for specialization)
    """
    node_types = node_types or {}

    def clamp(x: float) -> float:
        return 1.0 if x > 1.0 else (0.0 if x < 0.0 else x)

    def parent_ok(child_id: str, expected_parent_id: str | None, required_parent_type: str | None) -> bool:
        if not expected_parent_id:
            return False
        # parent id must match the taxonomy
        if parent_of_child.get(child_id) != expected_parent_id:
            return False
        # parent type must be as required
        if required_parent_type and node_types.get(expected_parent_id) != required_parent_type:
            return False
        return True

    acc = {"disciplines": [], "subdisciplines": [], "specializations": []}
    rev = {"disciplines": [], "subdisciplines": [], "specializations": []}

    # --- Disciplines (no parent validation) ---
    for d in result["labels"].get("disciplines", []):
        conf = float(d.get("confidence", 0.0))
        final = clamp(conf)
        (acc if final >= min_conf else rev)["disciplines"].append({**d, "final_confidence": final})

    # --- SubDisciplines ---
    for sd in result["labels"].get("subdisciplines", []):
        conf = float(sd.get("confidence", 0.0))
        ok = parent_ok(sd.get("id"), sd.get("parent_discipline_id"), "Discipline")
        final = clamp(0.8 * conf + 0.2 * (1.0 if ok else 0.0))
        (acc if final >= min_conf else rev)["subdisciplines"].append({**sd, "final_confidence": final})

    # --- Specializations ---
    for sp in result["labels"].get("specializations", []):
        conf = float(sp.get("confidence", 0.0))
        ok = parent_ok(sp.get("id"), sp.get("parent_subdiscipline_id"), "SubDiscipline")
        final = clamp(0.8 * conf + 0.2 * (1.0 if ok else 0.0))
        (acc if final >= min_conf else rev)["specializations"].append({**sp, "final_confidence": final})

    return acc, rev
