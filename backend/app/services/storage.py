from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import shutil
from urllib.parse import urlencode

import boto3
from botocore.client import Config

from app.config import settings
from app.security import sign_local_token


logger = logging.getLogger("editflow.storage")


class StorageService:
    def __init__(self) -> None:
        self.mode = settings.S3_MODE.lower()
        self.bucket = settings.S3_BUCKET
        self.local_root = Path(settings.LOCAL_STORAGE_DIR).resolve()
        if self.mode == "local":
            if settings.APP_ENV == "production":
                logger.warning(
                    "S3_MODE=local is active in production; uploads will be lost on ephemeral container restarts. Configure S3_MODE=s3."
                )
            (self.local_root / self.bucket).mkdir(parents=True, exist_ok=True)
            self._s3 = None
        else:
            if not (self.bucket and settings.S3_ACCESS_KEY_ID and settings.S3_SECRET_ACCESS_KEY):
                raise RuntimeError(
                    "S3_MODE=s3 requires S3_BUCKET, S3_ACCESS_KEY_ID, and S3_SECRET_ACCESS_KEY."
                )
            kwargs: dict = {
                "region_name": settings.S3_REGION,
                "config": Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                    request_checksum_calculation="when_required",
                    response_checksum_validation="when_required",
                ),
            }
            if settings.S3_ENDPOINT_URL:
                kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL
            kwargs["aws_access_key_id"] = settings.S3_ACCESS_KEY_ID
            kwargs["aws_secret_access_key"] = settings.S3_SECRET_ACCESS_KEY
            self._s3 = boto3.client("s3", **kwargs)

    def _safe_local_path(self, key: str) -> Path:
        clean_key = key.lstrip("/")
        target = (self.local_root / self.bucket / clean_key).resolve()
        bucket_root = (self.local_root / self.bucket).resolve()
        if not str(target).startswith(str(bucket_root)):
            raise ValueError("Invalid storage key path")
        return target

    def generate_presigned_upload_url(self, key: str, content_type: str, ttl_seconds: int | None = None) -> str:
        ttl = ttl_seconds or settings.PRESIGNED_URL_TTL_SECONDS
        if self.mode == "local":
            expires = int((datetime.now(timezone.utc) + timedelta(seconds=ttl)).timestamp())
            sig = sign_local_token(f"put:{key}", expires)
            qs = urlencode({"key": key, "op": "put", "expires": expires, "sig": sig})
            return f"{settings.BACKEND_URL.rstrip('/')}/api/storage/signed?{qs}"

        return self._s3.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=ttl,
        )

    def generate_presigned_download_url(
        self,
        key: str,
        ttl_seconds: int | None = None,
        download_filename: str | None = None,
    ) -> str:
        ttl = ttl_seconds or settings.PRESIGNED_URL_TTL_SECONDS
        if self.mode == "local":
            expires = int((datetime.now(timezone.utc) + timedelta(seconds=ttl)).timestamp())
            sig = sign_local_token(f"get:{key}", expires)
            params: dict[str, str | int] = {"key": key, "op": "get", "expires": expires, "sig": sig}
            if download_filename:
                params["download"] = download_filename
            qs = urlencode(params)
            return f"{settings.BACKEND_URL.rstrip('/')}/api/storage/signed?{qs}"

        params = {"Bucket": self.bucket, "Key": key}
        if download_filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{download_filename}"'
        return self._s3.generate_presigned_url("get_object", Params=params, ExpiresIn=ttl)

    def object_exists(self, key: str) -> bool:
        if self.mode == "local":
            return self._safe_local_path(key).is_file()
        try:
            self._s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def get_object_size(self, key: str) -> int:
        if self.mode == "local":
            p = self._safe_local_path(key)
            return p.stat().st_size if p.is_file() else 0
        resp = self._s3.head_object(Bucket=self.bucket, Key=key)
        return int(resp["ContentLength"])

    def download_to_path(self, key: str, dest_path: Path) -> Path:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if self.mode == "local":
            src = self._safe_local_path(key)
            if not src.is_file():
                raise FileNotFoundError(f"Object not found in storage: {key}")
            shutil.copyfile(src, dest_path)
            return dest_path
        self._s3.download_file(self.bucket, key, str(dest_path))
        return dest_path

    def upload_from_path(self, src_path: Path, key: str, content_type: str = "application/octet-stream") -> int:
        size = src_path.stat().st_size
        if self.mode == "local":
            dest = self._safe_local_path(key)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_path, dest)
            return size
        self._s3.upload_file(
            str(src_path),
            self.bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        return size

    def delete_object(self, key: str | None) -> None:
        if not key:
            return
        if self.mode == "local":
            p = self._safe_local_path(key)
            if p.is_file():
                p.unlink()
            return
        try:
            self._s3.delete_object(Bucket=self.bucket, Key=key)
        except Exception:
            pass

    def write_local_bytes(self, key: str, data: bytes) -> int:
        dest = self._safe_local_path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return len(data)

    def read_local_path(self, key: str) -> Path:
        p = self._safe_local_path(key)
        if not p.is_file():
            raise FileNotFoundError(f"Storage object not found: {key}")
        return p


storage_service = StorageService()
