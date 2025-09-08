from pathlib import Path
from lxml import etree

IN_PATH  = "data/taxonomy/Taxonomy_of_Disciplines.cleaned.graphml"
OUT_PATH = "data/taxonomy/Taxonomy_of_Disciplines.repaired.graphml"

def main():
    p = Path(IN_PATH)
    if not p.exists():
        raise FileNotFoundError(p.resolve())

    # Try strict parse first to see if it's truly broken
    try:
        etree.parse(str(p))
        print("Input is already well-formed XML. No repair needed.")
        Path(OUT_PATH).write_bytes(p.read_bytes())
        return
    except etree.XMLSyntaxError as e:
        print(f"Strict parse failed (as expected): {e}")

    # Best-effort recovery
    parser = etree.XMLParser(recover=True, remove_blank_text=False)
    tree = etree.parse(str(p), parser=parser)
    root = tree.getroot()

    # Pretty print & write out
    data = etree.tostring(
        root, encoding="UTF-8", xml_declaration=True, pretty_print=True
    )
    Path(OUT_PATH).write_bytes(data)
    print(f"Wrote repaired GraphML to: {OUT_PATH}")

if __name__ == "__main__":
    main()
