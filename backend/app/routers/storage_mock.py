from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import FileResponse

from app.config import settings
from app.security import verify_local_token
from app.services.storage import storage_service


router = APIRouter(prefix="/api/storage", tags=["storage"])


@router.put("/signed")
async def upload_signed_local(
    request: Request,
    key: str = Query(...),
    op: str = Query(...),
    expires: int = Query(...),
    sig: str = Query(...),
):
    if settings.S3_MODE.lower() != "local":
        raise HTTPException(status_code=404, detail="Local storage endpoint disabled")
    if op != "put" or not verify_local_token(f"put:{key}", expires, sig):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired upload signature")

    body = await request.body()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(body) > max_bytes:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds maximum allowed size")

    size = storage_service.write_local_bytes(key, body)
    return {"ok": True, "key": key, "size_bytes": size}


@router.get("/signed")
def download_signed_local(
    key: str = Query(...),
    op: str = Query(...),
    expires: int = Query(...),
    sig: str = Query(...),
    download: str | None = Query(default=None),
):
    if settings.S3_MODE.lower() != "local":
        raise HTTPException(status_code=404, detail="Local storage endpoint disabled")
    if op != "get" or not verify_local_token(f"get:{key}", expires, sig):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or expired media access link")

    try:
        path = storage_service.read_local_path(key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Media object not found") from exc

    media_type = "video/mp4"
    suffix = path.suffix.lower()
    if suffix == ".mov":
        media_type = "video/quicktime"
    elif suffix == ".webm":
        media_type = "video/webm"
    elif suffix == ".png":
        media_type = "image/png"
    elif suffix in {".jpg", ".jpeg"}:
        media_type = "image/jpeg"
    elif suffix == ".mp3":
        media_type = "audio/mpeg"
    elif suffix == ".wav":
        media_type = "audio/wav"

    headers = {}
    if download:
        headers["Content-Disposition"] = f'attachment; filename="{download}"'
    return FileResponse(path=path, media_type=media_type, headers=headers)
