

# Taxonomy KG — LLM-assisted People→Discipline Mapping

This repo builds a knowledge graph from a discipline taxonomy (GraphML) and raw profile data (JSON/JSONL). An LLM classifies each person into **Disciplines → SubDisciplines → Specializations** (multi-membership allowed at every level) and emits high-confidence links, which are then loaded into **Neo4j Aura**.

## Contents

* [Overview](#overview)
* [Folder Structure](#folder-structure)
* [Environment Setup (Windows / PowerShell)](#environment-setup-windows--powershell)
* [Configuration (.env)](#configuration-env)
* [Taxonomy Ingestion](#taxonomy-ingestion)
* [Vocabulary Build](#vocabulary-build)
* [LLM Extraction (single + batch)](#llm-extraction-single--batch)
* [Inputs & Outputs](#inputs--outputs)
* [Neo4j Load](#neo4j-load)
* [Scoring & Validation Rules](#scoring--validation-rules)
* [Multi-Membership](#multi-membership)
* [Troubleshooting](#troubleshooting)
* [Tuning & Options](#tuning--options)

---

## Overview

1. **Taxonomy**: You provide a GraphML that encodes a hierarchy:

   * `Discipline → SubDiscipline → Specialization` (directed edges parent→child).
2. **Vocab**: We parse the taxonomy and build JSON vocab files with explicit parents.
3. **LLM**: For each person profile (free-text bio/story + links), we ask the LLM to pick **0..N** labels at every level (multi-membership allowed).
4. **Validation**: We:

   * enforce **correct level types** (IDs must match their node type),
   * **backfill** parent IDs from the taxonomy,
   * compute **final\_confidence** and split into accepted (≥ 0.80) vs review (< 0.80).
5. **Graph**: We load taxonomy + people + `BELONGS_TO` edges into **Neo4j Aura**.

---

## Folder Structure

```
data/
  taxonomy/
    Taxonomy_of_Disciplines.repaired.graphml   # repaired/valid GraphML
  vocab/
    disciplines.json
    subdisciplines.json
    specializations.json
    parents.json
    node_types.json
  raw/
    ara_kusuma.json
    50_profiles_all.json
    ...
outputs/
  accepted.jsonl
  review_queue.jsonl

src/
  taxonomy.py             # GraphML loader / extractors
  build_vocab.py          # creates vocab JSONs from the GraphML
  prompt.py               # LLM prompt & lightweight prefilter
  llm_client.py           # Azure OpenAI (primary) / OpenAI (fallback)
  schema.py               # expected JSON structure (informational)
  validator.py            # hierarchy/type validation & scoring
  extract_one.py          # run one profile → accepted/review rows
  extract_batch.py        # run a batch (json/jsonl) → append outputs/*
  validate_inputs.py      # optional input sanity checker
  neo4j_loader.py         # load taxonomy + people into Neo4j
```

---

## Environment Setup (Windows / PowerShell)

From the repo root:

```powershell
# create + activate venv (use quotes to handle spaces in path)
python -m venv ".\.venv"
& ".\.venv\Scripts\Activate.ps1"

# if PowerShell blocks activation, allow local scripts:
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser

# install deps
pip install -r requirements.txt
pip install openai>=1.40.0 neo4j==5.23.0 python-dotenv
```

> If `.\.venv\Scripts\Activate.ps1` isn’t found, delete `.venv` and recreate it with the commands above.

---

## Configuration (.env)

Create a `.env` in the project root. We primarily use **Azure OpenAI**; OpenAI fallback is supported.

**Azure OpenAI (primary)**

```
AZURE_OPENAI_API_KEY=...
AZURE_OPENAI_ENDPOINT=https://<your-endpoint>.openai.azure.com
AZURE_OPENAI_API_VERSION=2025-03-01-preview
AZURE_OPENAI_CHAT_DEPLOYMENT=gpt-4.1-nano
```

**OpenAI fallback (optional)**

```
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini
```

**Neo4j Aura (for loading later)**

```
NEO4J_URI=bolt+s://<your-aura-id>.databases.neo4j.io
NEO4J_USER=neo4j
NEO4J_PASSWORD=<password>
```

---

## Taxonomy Ingestion

Use a **valid GraphML** (repaired if necessary) at:

```
data/taxonomy/Taxonomy_of_Disciplines.repaired.graphml
```

We assume these node labels/types exist in the GraphML:

* `:Discipline`, `:SubDiscipline`, `:Specialization`
  with directed edges: `Discipline → SubDiscipline` and `SubDiscipline → Specialization`.

If your GraphML is malformed, fix/re-export, or repair it and save as `...repaired.graphml`.

---

## Vocabulary Build

Parse the taxonomy and write vocab JSONs:

```powershell
python -m src.build_vocab
```

This creates:

* `data/vocab/disciplines.json`
* `data/vocab/subdisciplines.json` (with `parent_discipline_id`)
* `data/vocab/specializations.json` (with `parent_subdiscipline_id`)
* `data/vocab/parents.json` (generic `child_id -> parent_id`)
* `data/vocab/node_types.json` (`id -> "Discipline" | "SubDiscipline" | "Specialization"`)

> Re-run this step whenever the GraphML changes.

---

## LLM Extraction (single & batch)

### Single profile

Put a person JSON in `data/raw/ara_kusuma.json` (your sample format). Then:

```powershell
python -m src.extract_one data/raw/ara_kusuma.json
```

### Batch run

Handles `.jsonl` (one object per line) or `.json` (single object, array, or dict containing `people`/`profiles`/`items`/`data` list). Example:

```powershell
# start clean
python -m src.extract_batch --fresh data/raw/50_profiles_all.json
```

---

## Inputs & Outputs

### Input person format (minimum)

```json
{
  "name": "Full Name",
  "profile_url": "https://example.com/profile",
  "title": "Role or Title",
  "class_year": "2025",
  "location": "City, Country",
  "category": "Advocates",
  "social_links": [
    {"platform": "LinkedIn", "url": "https://..."},
    {"platform": "Website", "url": "https://..."}
  ],
  "bio": "short bio",
  "story": "longer text or markdown",
  "tagline": "optional"
}
```

### Output artifacts

`outputs/accepted.jsonl` — one JSON per person with **only accepted** labels:

```json
{
  "person_id": "...",                // defaults to profile_url
  "name": "Ara Kusuma",
  "profile_url": "...",
  "class_year": "2025",
  "category": "Advocates",
  "contacts": {
    "email": null,
    "website": "https://...",
    "social_links": [{"platform":"LinkedIn","url":"..."}]
  },
  "education": [],                   // may be empty
  "labels": {
    "disciplines": [
      {"id":"n10","name":"Education","confidence":1.0,"rationale":"...", "final_confidence":1.0}
    ],
    "subdisciplines": [
      {"id":"n150","name":"Educational Administration and Supervision","parent_discipline_id":"n10","confidence":0.9,"final_confidence":0.92}
    ],
    "specializations": [
      {"id":"n484","name":"Adult and Continuing Education Administration","parent_subdiscipline_id":"n150","confidence":0.7,"final_confidence":0.84}
    ]
  },
  "raw_labels_model": { ... }        // model selections post level-enforcement
}
```

`outputs/review_queue.jsonl` — same shape, but `labels` contains the **below-threshold** picks, for human review.

---

## Scoring & Validation Rules

* **Level enforcement**: every predicted ID must match the level (`node_types.json`).

  * Misplaced items (e.g., a SubDiscipline ID in Specializations) are dropped from that level.
* **Parent backfill**: missing `parent_discipline_id` / `parent_subdiscipline_id` are filled from `parents.json`.
* **Parent type check**:

  * SubDiscipline must have a **Discipline** parent.
  * Specialization must have a **SubDiscipline** parent.
* **Final confidence**:

  * **Disciplines**: `final = model_confidence`
  * **SubDisciplines / Specializations**:
    `final = 0.8 * model_confidence + 0.2 * (1 if parent_ok else 0)`
* **Acceptance threshold**: `final_confidence ≥ 0.80` → **accepted**; otherwise goes to **review**.

> **Implied disciplines** (auto-adding ancestor disciplines) are **disabled** per current workflow. If desired later, we can enable `add_implied_disciplines()` with thresholds.

---

## Multi-Membership

A person may belong to multiple Disciplines, SubDisciplines, and Specializations. There’s no limit. The loader creates one `BELONGS_TO` edge per accepted label.

---

## Troubleshooting

**Circular import in `llm_client.py`**

* Ensure the file doesn’t import itself. Use the provided `src/llm_client.py`.

**GraphML parse errors**

* Ensure the file is proper XML (`<?xml ...?>` header).
* Save a repaired version as `data/taxonomy/Taxonomy_of_Disciplines.repaired.graphml`.
* Re-run `build_vocab`.

**Many items in review**

* Your text might not reference the right terms. Consider raising the LLM prefilter cap in `src/prompt.py` (`MAX_PER_LIST`), or lower the threshold (not recommended), or improve bios.

---

## Tuning & Options

* **Threshold**: change `min_conf=0.80` in `src/extract_one.py` when calling `validate_and_score`.
* **Model**: change `AZURE_OPENAI_CHAT_DEPLOYMENT` (or `OPENAI_MODEL`) in `.env`.
* **Prompt prefilter**: `src/prompt.py` uses light keyword matching to pass a smaller candidate list to the LLM. Increase `MAX_PER_LIST` if your text is sparse.
* **Batch isolation**: use `--fresh` flag to clear `outputs/*` before each run.
* **Input validation**: run `python -m src.validate_inputs <file.json|jsonl>` to catch bad URLs / missing keys before extraction.

---

