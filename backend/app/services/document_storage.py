import hashlib
import os
import re
import uuid
import zipfile
from pathlib import Path
from typing import Protocol

from fastapi import HTTPException, UploadFile

from app.core.config import get_settings

ALLOWED_EXTENSIONS = {".pdf", ".docx"}


class StorageBackend(Protocol):
    def put(self, key: str, content: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalFilesystemStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        if not key.isalnum():
            raise ValueError("invalid storage key")
        path = (self.root / key).resolve()
        if path.parent != self.root:
            raise ValueError("invalid storage key")
        return path

    def put(self, key: str, content: bytes) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        destination = self._path(key)
        temporary = destination.with_suffix(".tmp")
        temporary.write_bytes(content)
        os.replace(temporary, destination)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class S3ObjectStorage:
    """Private S3-compatible object storage (Railway Buckets or similar)."""

    def __init__(self, *, client, bucket: str):
        self.client = client
        self.bucket = bucket

    @staticmethod
    def _validate_key(key: str) -> None:
        if not key.isalnum():
            raise ValueError("invalid storage key")

    def put(self, key: str, content: bytes) -> None:
        self._validate_key(key)
        self.client.put_object(Bucket=self.bucket, Key=key, Body=content)

    def get(self, key: str) -> bytes:
        self._validate_key(key)
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()

    def delete(self, key: str) -> None:
        self._validate_key(key)
        self.client.delete_object(Bucket=self.bucket, Key=key)


def _create_s3_client(settings):
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise RuntimeError("S3 document storage dependency is unavailable") from exc
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key_id,
        aws_secret_access_key=settings.s3_secret_access_key,
        region_name=settings.s3_region,
        config=Config(s3={"addressing_style": settings.s3_addressing_style}),
    )


def get_storage() -> StorageBackend:
    """Resolve persistent local or private S3-compatible object storage."""
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalFilesystemStorage(settings.storage_root)
    required = (settings.s3_endpoint_url, settings.s3_bucket, settings.s3_access_key_id, settings.s3_secret_access_key)
    if not all(required):
        raise RuntimeError("S3 document storage is not configured")
    client = _create_s3_client(settings)
    return S3ObjectStorage(client=client, bucket=settings.s3_bucket)


def persist_upload(filename: str | None, content: bytes, declared_media_type: str | None = None) -> tuple[str, str, str]:
    name = re.split(r"[\\/]", filename or "document")[-1].strip().replace("\x00", "")
    name = name or "document"
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(415, "Only PDF and DOCX documents are supported")
    if not content or len(content) > get_settings().max_upload_bytes:
        raise HTTPException(413, "Document is empty or exceeds the configured upload limit")
    if ext == ".pdf":
        if declared_media_type not in (None, "application/pdf", "application/octet-stream"):
            raise HTTPException(415, "Declared media type does not match PDF format")
        if not content.startswith(b"%PDF-"):
            raise HTTPException(415, "File content does not match PDF format")
        media_type = "application/pdf"
    else:
        if declared_media_type not in (None, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/octet-stream"):
            raise HTTPException(415, "Declared media type does not match DOCX format")
        if not content.startswith(b"PK"):
            raise HTTPException(415, "File content does not match DOCX format")
        try:
            import io
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())
                if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                    raise ValueError("invalid docx structure")
                infos = archive.infolist()
                uncompressed_size = sum(info.file_size for info in infos)
                if len(infos) > 10000 or uncompressed_size > min(get_settings().max_upload_bytes * 4, 250_000_000) or (uncompressed_size and uncompressed_size / max(1, len(content)) > 100):
                    raise ValueError("docx archive exceeds limits")
        except (zipfile.BadZipFile, ValueError):
            raise HTTPException(415, "File content is not a valid DOCX document") from None
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    key = uuid.uuid4().hex
    get_storage().put(key, content)
    return key, hashlib.sha256(content).hexdigest(), media_type


def read_file(storage_key: str) -> bytes:
    return get_storage().get(storage_key)


def remove_file(storage_key: str) -> None:
    if storage_key.isalnum():
        get_storage().delete(storage_key)

