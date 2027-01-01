import json
import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Response, Security
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.internal.auth.authentication import AnyAuth, DetailedUser
from app.internal.models import (
    EventEnum,
    GroupEnum,
    Notification,
    NotificationBodyTypeEnum,
)
from app.internal.notifications import send_notification
from app.util.db import get_session
from app.util.url import validate_upstream_url

router = APIRouter(prefix="/notifications", tags=["Notifications"])

# own messages are ValueErrors; other errors can carry upstream text and are only logged
_SEND_FAILED = "Failed to send the notification"


class NotificationRequest(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=1)
    url: str = Field(min_length=1)
    event_type: str = Field(
        json_schema_extra={"enum": [event.value for event in EventEnum]},
        description=(
            "Legacy values `onSuccessfulDownload` and `onFailedDownload` are "
            "accepted but deprecated."
        ),
    )
    body: str
    body_type: NotificationBodyTypeEnum
    headers: str = "{}"


@router.get("", response_model=list[Notification])
def list_notifications(
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    return session.exec(select(Notification)).all()


_LEGACY_EVENT_TYPES = {
    "onSuccessfulDownload": EventEnum.on_fulfilled,
    "onFailedDownload": EventEnum.on_failed_fulfillment,
}


def _parse_event_type(event_type: str) -> EventEnum:
    if legacy := _LEGACY_EVENT_TYPES.get(event_type):
        return legacy
    try:
        return EventEnum(event_type)
    except ValueError:
        raise HTTPException(400, "Invalid event type")


def _validate_headers(headers: str) -> dict[str, str]:
    try:
        headers_json = json.loads(headers or "{}")  # pyright: ignore[reportAny]
        if not isinstance(headers_json, dict) or any(
            not isinstance(v, str)
            for v in cast(dict[str, object], headers_json).values()
        ):
            raise HTTPException(400, "Invalid headers JSON. Not of type object/dict")
        headers_json = cast(dict[str, str], headers_json)
        return headers_json
    except json.JSONDecodeError, ValueError:
        raise HTTPException(400, "Invalid headers JSON")


def _upsert_notification(
    name: str,
    url: str,
    event_type: str,
    body: str,
    body_type: NotificationBodyTypeEnum,
    headers: str,
    session: Session,
    notification_id: uuid.UUID | None = None,
):
    validate_upstream_url(url)
    headers_json = _validate_headers(headers)
    try:
        if body_type == NotificationBodyTypeEnum.json:
            json_body = json.loads(body, strict=False)  # pyright: ignore[reportAny]
            if not isinstance(json_body, dict):
                raise HTTPException(422, "Invalid body. Not a JSON object")
            body = json.dumps(json_body, indent=2)
    except json.JSONDecodeError, ValueError:
        raise HTTPException(422, "Body is invalid JSON")

    event_enum = _parse_event_type(event_type)

    try:
        body_enum = NotificationBodyTypeEnum(body_type)
    except ValueError:
        raise HTTPException(400, "Invalid notification service type")

    if notification_id:
        notification = session.get(Notification, notification_id)
        if not notification:
            raise HTTPException(404, "Notification not found")
        notification.name = name
        notification.url = url
        notification.event = event_enum
        notification.body_type = body_enum
        notification.body = body
        notification.headers = headers_json
        notification.enabled = True
    else:
        notification = Notification(
            name=name,
            url=url,
            event=event_enum,
            body_type=body_enum,
            body=body,
            headers=headers_json,
            enabled=True,
        )
    session.add(notification)
    session.commit()
    session.refresh(notification)

    return notification


@router.post("", response_model=Notification)
def create_notification(
    body: NotificationRequest,
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    return _upsert_notification(
        notification_id=body.id,
        name=body.name,
        url=body.url,
        event_type=body.event_type,
        body=body.body,
        body_type=body.body_type,
        headers=body.headers,
        session=session,
    )


@router.delete("/{id}", status_code=204)
def delete_notification(
    id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    notif = session.get(Notification, id)
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")

    session.delete(notif)
    session.commit()
    return Response(status_code=204)


@router.post("/{id}/test")
async def test_notification_id(
    id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    notif = session.get(Notification, id)
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")

    try:
        await send_notification(session, notif)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        raise HTTPException(status_code=400, detail=_SEND_FAILED)

    return Response(status_code=200)


@router.patch("/{id}/enable", response_model=Notification)
def toggle_notification(
    id: uuid.UUID,
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    notif = session.get(Notification, id)
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")

    notif.enabled = not notif.enabled
    session.add(notif)
    session.commit()
    session.refresh(notif)
    return notif


@router.post("/test")
async def test_notification(
    body: NotificationRequest,
    session: Annotated[Session, Depends(get_session)],
    _: Annotated[DetailedUser, Security(AnyAuth(GroupEnum.admin))],
):
    headers_json = _validate_headers(body.headers)
    event_enum = _parse_event_type(body.event_type)
    try:
        await send_notification(
            session,
            Notification(
                name=body.name,
                url=body.url,
                event=event_enum,
                body=body.body,
                body_type=body.body_type,
                headers=headers_json,
                enabled=True,
            ),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        raise HTTPException(status_code=400, detail=_SEND_FAILED)

    return Response(status_code=200)
