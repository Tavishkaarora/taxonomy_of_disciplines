# src/llm_client.py
import os
import json
from typing import Dict
from dotenv import load_dotenv

# Load .env once at import
load_dotenv()

def _azure_client():
    """
    Returns (client, deployment_name) for Azure OpenAI Chat Completions.
    Requires these env vars:
      AZURE_OPENAI_API_KEY
      AZURE_OPENAI_ENDPOINT           (e.g., https://cbp-ai-4.openai.azure.com)
      AZURE_OPENAI_API_VERSION        (e.g., 2025-03-01-preview)
      AZURE_OPENAI_CHAT_DEPLOYMENT    (e.g., gpt-4.1-nano)
    """
    required = [
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_VERSION",
        "AZURE_OPENAI_CHAT_DEPLOYMENT",
    ]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise RuntimeError(f"Missing Azure env vars: {', '.join(missing)}")

    from openai import AzureOpenAI
    client = AzureOpenAI(
        api_key=os.environ["AZURE_OPENAI_API_KEY"],
        api_version=os.environ["AZURE_OPENAI_API_VERSION"],
        azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/"),
        timeout=60.0,
    )
    deployment = os.environ["AZURE_OPENAI_CHAT_DEPLOYMENT"]
    return client, deployment

def _openai_client():
    """
    Fallback to OpenAI (non-Azure). Needs:
      OPENAI_API_KEY
    Optional:
      OPENAI_MODEL (default: gpt-4o-mini)
    """
    if not os.getenv("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY not set and Azure config not found.")
    from openai import OpenAI
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=60.0)
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    return client, model

def call_llm(system: str, user: Dict) -> Dict:
    """
    Calls Chat Completions and enforces JSON output.
    Prefers Azure if Azure vars are present; otherwise uses OpenAI.
    """
    use_azure = all(os.getenv(k) for k in [
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_VERSION",
        "AZURE_OPENAI_CHAT_DEPLOYMENT",
    ])

    if use_azure:
        client, deployment = _azure_client()
        resp = client.chat.completions.create(
            model=deployment,                 # deployment name (e.g., "gpt-4.1-nano")
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
            ],
        )
        return json.loads(resp.choices[0].message.content)

    # Fallback to OpenAI
    client, model = _openai_client()
    resp = client.chat.completions.create(
        model=model,                         # model id (e.g., "gpt-4o-mini")
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
        ],
    )
    return json.loads(resp.choices[0].message.content)
