# src/extract_batch.py
import json
import sys
import argparse
from pathlib import Path
from typing import Iterable, Tuple, Any
from src.extract_one import run_for_person

OUT_DIR = Path("outputs")

def iter_records(path: Path) -> Iterable[Tuple[int, dict]]:
    """
    Yield (index, record_dict) from a .jsonl or .json file.
    Supports:
      - JSON Lines (one object per line)
      - JSON array of objects
      - JSON object with array under: people | profiles | items | data
      - single JSON object
    """
    text = path.read_text(encoding="utf-8")

    if path.suffix.lower() == ".jsonl":
        for i, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
                yield i, obj
            except json.JSONDecodeError as e:
                print(f"[WARN] line {i}: JSON decode error: {e}")
        return

    if path.suffix.lower() == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise SystemExit(f"JSON decode error in {path}: {e}")

        if isinstance(data, list):
            for i, obj in enumerate(data, 1):
                if isinstance(obj, dict):
                    yield i, obj
                else:
                    print(f"[WARN] index {i}: expected object, got {type(obj).__name__}")
            return

        if isinstance(data, dict):
            # common containers
            for key in ("people", "profiles", "items", "data"):
                if key in data and isinstance(data[key], list):
                    for i, obj in enumerate(data[key], 1):
                        if isinstance(obj, dict):
                            yield i, obj
                        else:
                            print(f"[WARN] {key}[{i}]: expected object, got {type(obj).__name__}")
                    return
            # single object
            yield 1, data
            return

        raise SystemExit(f"Unsupported JSON root type: {type(data).__name__}")

    raise SystemExit("Pass a .jsonl or .json file")

def write_tmp(obj: dict, idx: int, tmp_dir: Path) -> Path:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    p = tmp_dir / f"__tmp_{idx}.json"
    p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return p

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_path", help="Path to .jsonl or .json")
    ap.add_argument("--fresh", action="store_true", help="Clear outputs/accepted.jsonl and outputs/review_queue.jsonl before running")
    args = ap.parse_args()

    in_path = Path(args.input_path)
    if not in_path.exists():
        print(f"Not found: {in_path}")
        sys.exit(1)

    if args.fresh:
        for fn in ("accepted.jsonl", "review_queue.jsonl"):
            p = OUT_DIR / fn
            if p.exists():
                try:
                    p.unlink()
                    print(f"[fresh] removed {p}")
                except Exception as e:
                    print(f"[fresh] could not remove {p}: {e}")

    tmp_dir = Path(".batch_tmp")
    processed = ok = fail = 0

    for idx, obj in iter_records(in_path):
        processed += 1
        try:
            tmp_file = write_tmp(obj, idx, tmp_dir)
            run_for_person(str(tmp_file))
            ok += 1
        except Exception as e:
            print(f"[ERROR] record {idx}: {e}")
            fail += 1

    # Cleanup tmp files
    try:
        for p in tmp_dir.glob("__tmp_*.json"):
            p.unlink(missing_ok=True)
        tmp_dir.rmdir()
    except Exception:
        pass

    print(f"\n=== Batch complete ===")
    print(f"Processed: {processed} | OK: {ok} | Failed: {fail}")
    print(f"Outputs:\n  - {OUT_DIR/'accepted.jsonl'}\n  - {OUT_DIR/'review_queue.jsonl'}")

if __name__ == "__main__":
    main()
