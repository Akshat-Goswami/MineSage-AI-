import json
from urllib.error import HTTPError, URLError
import urllib.request

from app.core.config import get_settings
from app.services.document_processing import local_embedding


def embed(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    if not texts:
        return []
    if settings.embedding_provider == "local_hash":
        return [local_embedding(text, settings.embedding_dimensions) for text in texts]
    if settings.embedding_provider not in {"openai_compatible", "gemini"} or not settings.embedding_api_key:
        raise RuntimeError("Embedding provider is not configured")
    vectors = []
    if settings.embedding_provider == "gemini":
        for value in texts:
            url = f"{settings.embedding_base_url.rstrip('/')}/models/{settings.embedding_model}:embedContent"
            payload = json.dumps({"content": {"parts": [{"text": value}]}, "outputDimensionality": settings.embedding_dimensions}).encode()
            request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json", "x-goog-api-key": settings.embedding_api_key})
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    data = json.loads(response.read())
                vectors.append(data["embedding"]["values"])
            except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
                raise RuntimeError("Embedding provider request failed") from exc
            except (KeyError, TypeError) as exc:
                raise RuntimeError("Embedding provider returned a malformed response") from exc
    else:
        for start in range(0, len(texts), 64):
            payload = json.dumps({"model": settings.embedding_model, "input": texts[start:start + 64], "dimensions": settings.embedding_dimensions}).encode()
            request = urllib.request.Request(f"{settings.embedding_base_url.rstrip('/')}/embeddings", data=payload, headers={"Authorization": f"Bearer {settings.embedding_api_key}", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    data = json.loads(response.read())
                vectors.extend(item["embedding"] for item in sorted(data["data"], key=lambda item: item["index"]))
            except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
                raise RuntimeError("Embedding provider request failed") from exc
            except (KeyError, TypeError) as exc:
                raise RuntimeError("Embedding provider returned a malformed response") from exc
    if len(vectors) != len(texts) or any(len(vector) != settings.embedding_dimensions for vector in vectors):
        raise RuntimeError("Embedding model dimensions do not match configured database dimensions")
    return vectors

