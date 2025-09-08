# src/taxonomy.py
from pathlib import Path
import tempfile
from typing import Dict, Any, List, Tuple
import networkx as nx

# Field names present in your GraphML
FIELD_MAIN = "Main Discipline"
FIELD_SUB = "Sub-discipline"
FIELD_SPEC = "Specialized Sub-discipline"
FIELD_LABELS = "labels"    # contains strings like ":Discipline"

ALT_NAME_KEYS = ["label", "labels", "name", "Label", "Title"]  # fallbacks

def _trim_to_xml(raw: bytes) -> bytes:
    """Trim everything before the first '<' to tolerate stray bytes/BOM."""
    i = raw.find(b"<")
    if i == -1:
        raise ValueError("No '<' found; not valid XML/GraphML.")
    return raw[i:]

def load_graphml(graphml_path: str) -> nx.Graph:
    """
    Robust loader: trims stray leading bytes and parses with NetworkX.
    Works with your repaired/cleaned GraphML too.
    """
    p = Path(graphml_path)
    if not p.exists():
        raise FileNotFoundError(f"GraphML not found at: {p.resolve()}")

    raw = _trim_to_xml(p.read_bytes())
    with tempfile.NamedTemporaryFile(suffix=".graphml", delete=False) as tmp:
        tmp.write(raw)
        tmp_path = tmp.name
    try:
        G = nx.read_graphml(tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    return G

def _derive_type_and_name(data: Dict[str, Any], nid: str) -> Tuple[str, str]:
    """
    Determine node type and name using your schema:
      - Type:
          Prefer labels (':Discipline', etc.). Otherwise infer by which
          taxonomy field is present (SPEC > SUB > MAIN).
      - Name:
          By type, pick the corresponding field. Fallbacks if absent.
    """
    # Normalize values to strings when present
    def _val(key):
        v = data.get(key)
        if v is None:
            return None
        s = str(v).strip()
        return s if s and s.lower() != "none" else None

    labels_str = _val(FIELD_LABELS)  # e.g., ":Discipline"
    main_val = _val(FIELD_MAIN)
    sub_val = _val(FIELD_SUB)
    spec_val = _val(FIELD_SPEC)

    # 1) Type from labels if available
    node_type = None
    if labels_str:
        # Accept common label variants; keep it simple and explicit
        if ":Discipline" in labels_str:
            node_type = "Discipline"
        elif ":SubDiscipline" in labels_str or ":Sub-discipline" in labels_str:
            node_type = "SubDiscipline"
        elif ":Specialization" in labels_str or ":Specialized" in labels_str:
            node_type = "Specialization"

    # 2) If labels didn't specify, infer by which taxonomy field is populated
    if node_type is None:
        if spec_val:
            node_type = "Specialization"
        elif sub_val:
            node_type = "SubDiscipline"
        elif main_val:
            node_type = "Discipline"

    # 3) Name by type
    node_name = None
    if node_type == "Specialization":
        node_name = spec_val or sub_val or main_val
    elif node_type == "SubDiscipline":
        node_name = sub_val or main_val
    elif node_type == "Discipline":
        node_name = main_val

    # 4) Fallbacks for name
    if not node_name:
        for k in ALT_NAME_KEYS:
            v = _val(k)
            if v:
                node_name = v
                break
    if not node_name:
        node_name = str(nid)

    if node_type is None:
        node_type = "UNSPECIFIED"

    return node_type, node_name

def extract_nodes_edges(G: nx.Graph) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    nodes: List[Dict[str, Any]] = []
    for nid, data in G.nodes(data=True):
        ntype, nname = _derive_type_and_name(data, nid)
        nodes.append({
            "id": str(nid),          # use GraphML node id as stable id
            "name": nname,
            "type": ntype,
            "raw": dict(data),
        })

    edges: List[Dict[str, Any]] = []
    for u, v, edata in G.edges(data=True):
        edges.append({"src": str(u), "dst": str(v), "raw": dict(edata)})
    return nodes, edges

def summarize(nodes: List[Dict[str, Any]]):
    counts: Dict[str, int] = {}
    for n in nodes:
        t = n.get("type") or "UNSPECIFIED"
        counts[t] = counts.get(t, 0) + 1
    return counts
