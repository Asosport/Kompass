from __future__ import annotations

import re

from fastapi import HTTPException

MEETING_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def check_meeting_id(meeting_id: str) -> str:
    if not MEETING_ID_RE.fullmatch(meeting_id):
        raise HTTPException(status_code=422, detail="meeting_id must be 1-64 chars of [A-Za-z0-9_-].")
    return meeting_id
