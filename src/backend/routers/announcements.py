"""Announcement endpoints for the High School Management System API."""

from datetime import date
from typing import Optional
import uuid

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, validator

from ..database import announcements_collection, teachers_collection

router = APIRouter(prefix="/announcements", tags=["announcements"])


class AnnouncementCreate(BaseModel):
    message: str = Field(..., min_length=1, max_length=500)
    start_date: Optional[str] = None
    expiration_date: str
    teacher_username: Optional[str] = None

    @validator("start_date", "expiration_date")
    def validate_date(cls, value):
        if value is None:
            return value
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError("Dates must use YYYY-MM-DD format")
        return value

    @validator("expiration_date")
    def validate_expiration(cls, value, values):
        expiration = date.fromisoformat(value)
        start = values.get("start_date")
        if start:
            if date.fromisoformat(start) > expiration:
                raise ValueError("Expiration date must not be before start date")
        return value


class AnnouncementUpdate(BaseModel):
    message: Optional[str] = Field(None, min_length=1, max_length=500)
    start_date: Optional[str] = None
    expiration_date: Optional[str] = None
    teacher_username: Optional[str] = None

    @validator("start_date", "expiration_date")
    def validate_date(cls, value):
        if value is None:
            return value
        try:
            date.fromisoformat(value)
        except ValueError:
            raise ValueError("Dates must use YYYY-MM-DD format")
        return value


def require_teacher(username: Optional[str]) -> dict:
    if not username:
        raise HTTPException(status_code=401, detail="Authentication required")
    teacher = teachers_collection.find_one({"_id": username})
    if not teacher:
        raise HTTPException(status_code=401, detail="Invalid teacher credentials")
    return teacher


def serialize(announcement: dict) -> dict:
    return {
        "id": str(announcement["_id"]),
        "message": announcement["message"],
        "start_date": announcement.get("start_date") or None,
        "expiration_date": announcement["expiration_date"],
    }


def is_active(announcement: dict, today: str) -> bool:
    start_date = announcement.get("start_date")
    return (not start_date or start_date <= today) and announcement["expiration_date"] >= today


@router.get("", response_model=list[dict])
@router.get("/", response_model=list[dict])
def get_announcements(
    include_expired: bool = False,
    teacher_username: Optional[str] = Query(None),
) -> list[dict]:
    """List active announcements publicly, or all announcements for a signed-in teacher."""
    if include_expired:
        require_teacher(teacher_username)
        announcements = announcements_collection.find({}).sort("expiration_date", 1)
        return [serialize(item) for item in announcements]

    today = date.today().isoformat()
    announcements = announcements_collection.find({})
    return [serialize(item) for item in announcements if is_active(item, today)]


@router.get("/all", response_model=list[dict])
def get_all_announcements(teacher_username: Optional[str] = Query(None)) -> list[dict]:
    """List every announcement, including expired ones, for a signed-in teacher."""
    require_teacher(teacher_username)
    announcements = announcements_collection.find({}).sort("expiration_date", 1)
    return [serialize(item) for item in announcements]


@router.post("", status_code=201)
@router.post("/", status_code=201)
def create_announcement(
    announcement: AnnouncementCreate,
    teacher_username: Optional[str] = Query(None),
) -> dict:
    """Create an announcement. Requires a signed-in teacher."""
    username = teacher_username or announcement.teacher_username
    require_teacher(username)

    announcement_id = str(uuid.uuid4())

    document = {
        "_id": announcement_id,
        "message": announcement.message.strip(),
        "start_date": announcement.start_date or None,
        "expiration_date": announcement.expiration_date,
    }
    if not document["message"]:
        raise HTTPException(status_code=422, detail="Announcement message is required")

    result = announcements_collection.insert_one(document)
    return serialize(document)


@router.put("/{announcement_id}")
def update_announcement(
    announcement_id: str,
    announcement: AnnouncementUpdate,
    teacher_username: Optional[str] = Query(None),
) -> dict:
    """Modify an existing announcement. Requires a signed-in teacher."""
    username = teacher_username or announcement.teacher_username
    require_teacher(username)

    existing = announcements_collection.find_one({"_id": announcement_id})
    if not existing:
        raise HTTPException(status_code=404, detail="Announcement not found")

    updates = {
        key: value
        for key, value in announcement.dict(exclude={"teacher_username"}).items()
        if value is not None
    }
    if "message" in updates:
        updates["message"] = updates["message"].strip()
        if not updates["message"]:
            raise HTTPException(status_code=422, detail="Announcement message is required")

    start_date = updates.get("start_date", existing.get("start_date"))
    expiration_date = updates.get("expiration_date", existing.get("expiration_date"))
    if expiration_date is None:
        raise HTTPException(status_code=422, detail="Expiration date is required")
    if start_date and date.fromisoformat(start_date) > date.fromisoformat(expiration_date):
        raise HTTPException(status_code=422, detail="Expiration date must not be before start date")

    if "start_date" in announcement.dict(exclude={"teacher_username"}) and announcement.start_date is None:
        updates["start_date"] = None

    result = announcements_collection.update_one({"_id": announcement_id}, {"$set": updates})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found")

    existing.update(updates)
    return serialize(existing)


@router.delete("/{announcement_id}")
def delete_announcement(
    announcement_id: str,
    teacher_username: Optional[str] = Query(None),
) -> dict:
    """Delete an announcement. Requires a signed-in teacher."""
    require_teacher(teacher_username)
    result = announcements_collection.delete_one({"_id": announcement_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Announcement not found")
    return {"message": "Announcement deleted"}
