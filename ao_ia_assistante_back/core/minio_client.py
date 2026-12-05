# core/minio_client.py

from minio import Minio
from functools import lru_cache

from core.config import get_settings

settings = get_settings()


@lru_cache
def get_minio_client() -> Minio:
    """Client interne (conteneur -> conteneur), pour upload/delete réels."""
    client = Minio(
        f"{settings.MINIO_HOST}:{settings.MINIO_PORT}",
        access_key=settings.MINIO_ROOT_USER,
        secret_key=settings.MINIO_ROOT_PASSWORD,
        secure=settings.MINIO_SECURE,
    )
    if not client.bucket_exists(settings.MINIO_BUCKET_NAME):
        client.make_bucket(settings.MINIO_BUCKET_NAME)
    return client


@lru_cache
def get_minio_public_client() -> Minio:
    """Client pour signer des URLs valables depuis le navigateur."""
    return Minio(
        f"{settings.MINIO_PUBLIC_HOST}:{settings.MINIO_PUBLIC_PORT}",
        access_key=settings.MINIO_ROOT_USER,
        secret_key=settings.MINIO_ROOT_PASSWORD,
        secure=settings.MINIO_SECURE,
        region="us-east-1",
    )