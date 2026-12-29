"""Admin broadcasts and video upload."""
import re, uuid
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from backend.models import DoctorPost, EducationalContent, User
from backend.routers.admin import DB, AdminUser
from backend.services import audit_service
from backend.services.notification_service import notify
from backend.utils.exceptions import BadRequest, NotFound

router = APIRouter(tags=["admin"])
MEDIA = Path(__file__).resolve().parents[2] / "media"
MAX_BYTES = 200 * 1024 * 1024

class Broadcast(BaseModel):
    audience: Literal["doctor", "lab", "patient", "all"]
    message: str = Field(min_length=3, max_length=2000)
    post_to_doctors: bool = False

@router.post("/api/admin/broadcast")
def broadcast(data: Broadcast, request: Request, admin: AdminUser, db: DB):
    roles = ["doctor", "lab", "patient"] if data.audience == "all" else [data.audience]
    ids = db.scalars(select(User.id).where(User.role.in_(roles), User.is_active.is_(True), User.is_approved.is_(True))).all()
    for uid in ids:
        notify(db, uid, "notif_admin_message", {"text": data.message})
    if data.post_to_doctors:
        db.add(DoctorPost(author_id=admin.id, title=data.message[:80], content=data.message, category="news"))
    audit_service.log_event(db, "broadcast_sent", user_id=admin.id, request=request,
                            details={"audience": data.audience, "count": len(ids)})
    db.commit()
    return {"sent": len(ids)}

@router.post("/api/admin/videos", status_code=201)
async def upload_video(request: Request, admin: AdminUser, db: DB, title: str = Query(min_length=3, max_length=200)):
    ext = {"video/mp4": "mp4", "video/webm": "webm"}.get(request.headers.get("content-type"))
    if not ext:
        raise BadRequest("invalid_video", "Only MP4 or WebM")
    MEDIA.mkdir(exist_ok=True)
    name, size = f"{uuid.uuid4().hex}.{ext}", 0
    path = MEDIA / name
    try:
        with path.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise BadRequest("video_too_large", "200 MB maximum")
                out.write(chunk)
        if not size:
            raise BadRequest("invalid_video", "Empty file")
    except Exception:
        path.unlink(missing_ok=True)
        raise
    item = EducationalContent(title_fr=title, title_ar=title, title_en=title, content_fr=title, content_ar=title,
                              content_en=title, category="general", is_published=True,
                              video_url=f"{request.base_url}api/public/media/{name}")
    db.add(item)
    db.flush()
    audit_service.log_event(db, "content_created", user_id=admin.id, resource_type="content", resource_id=item.id, request=request)
    db.commit()
    return {"id": item.id}

@router.get("/api/public/media/{name}")
def media(name: str):
    if not re.fullmatch(r"[0-9a-f]{32}\.(mp4|webm)", name) or not (MEDIA / name).is_file():
        raise NotFound("content_not_found", "Not found")
    return FileResponse(MEDIA / name)
