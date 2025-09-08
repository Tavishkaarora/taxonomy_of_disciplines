# src/schema.py
SCHEMA = {
  "type": "object",
  "required": ["person_id","name","labels","education","contacts","profile_url"],
  "properties": {
    "person_id": {"type":"string"},
    "name": {"type":"string"},
    "profile_url": {"type":"string"},
    "class_year": {"type":["string","null"]},
    "category": {"type":["string","null"]},
    "contacts": {
      "type":"object",
      "properties": {
        "email":{"type":["string","null"]},
        "website":{"type":["string","null"]},
        "social_links":{"type":"array","items":{"type":"object","properties":{"platform":{"type":"string"},"url":{"type":"string"}}}}
      },
      "required":["social_links"]
    },
    "education": {
      "type":"array",
      "items":{
        "type":"object",
        "properties":{
          "university":{"type":["string","null"]},
          "degree_level":{"type":["string","null"]},
          "degree_field":{"type":["string","null"]},
          "confidence":{"type":"number"}
        },
        "required":["university","degree_level","degree_field","confidence"]
      }
    },
    "labels": {
      "type":"object",
      "required":["disciplines","subdisciplines","specializations"],
      "properties":{
        "disciplines": {
          "type":"array",
          "items":{"type":"object","required":["id","name","confidence"],"properties":{"id":{"type":"string"},"name":{"type":"string"},"confidence":{"type":"number"},"rationale":{"type":"string"}}}
        },
        "subdisciplines": {
          "type":"array",
          "items":{"type":"object","required":["id","name","parent_discipline_id","confidence"],"properties":{"id":{"type":"string"},"name":{"type":"string"},"parent_discipline_id":{"type":["string","null"]},"confidence":{"type":"number"},"rationale":{"type":"string"}}}
        },
        "specializations": {
          "type":"array",
          "items":{"type":"object","required":["id","name","parent_subdiscipline_id","confidence"],"properties":{"id":{"type":"string"},"name":{"type":"string"},"parent_subdiscipline_id":{"type":["string","null"]},"confidence":{"type":"number"},"rationale":{"type":"string"}}}
        }
      }
    }
  }
}
