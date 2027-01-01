import json
import re
from typing import cast

from aiohttp import ClientResponse, ClientSession, InvalidUrlClientError
from sqlmodel import Session, select

from app.internal.models import (
    Audiobook,
    EventEnum,
    ManualBookRequest,
    Notification,
    NotificationBodyTypeEnum,
    User,
)
from app.util import json_type
from app.util.db import get_session
from app.util.log import log_url, logger

PLACEHOLDER_COVER_URL = "https://picsum.photos/id/24/500/500"


_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")


def _variables(
    users: list[User] | None = None,
    book_title: str | None = None,
    book_authors: str | None = None,
    book_narrators: str | None = None,
    book_cover: str | None = None,
    event_type: str | None = None,
    other_replacements: dict[str, str] | None = None,
) -> dict[str, str]:
    values: dict[str, str] = {}
    if users:
        user = users[0]
        values["eventUser"] = user.username
        if user.extra_data:
            values["eventUserExtraData"] = user.extra_data
        values["joinedUsers"] = ", ".join([u.username for u in users])
        joined_extra = ", ".join([u.extra_data for u in users if u.extra_data])
        if joined_extra:
            values["joinedUsersExtraData"] = joined_extra

    if book_title:
        values["bookTitle"] = book_title
    if book_authors:
        values["bookAuthors"] = book_authors
    if book_narrators:
        values["bookNarrators"] = book_narrators
    values["bookCover"] = book_cover or PLACEHOLDER_COVER_URL
    if event_type:
        values["eventType"] = event_type

    values.update(other_replacements or {})
    return values


def _substitute(text: str, values: dict[str, str]) -> str:
    # single pass: substituted values are never scanned for placeholders again
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), text)


def _substitute_json(value: json_type.JSON, values: dict[str, str]) -> json_type.JSON:
    if isinstance(value, str):
        return _substitute(value, values)
    if isinstance(value, list):
        return [_substitute_json(v, values) for v in value]
    if isinstance(value, dict):
        return {k: _substitute_json(v, values) for k, v in value.items()}
    return value


def _render_body(
    notification: Notification, values: dict[str, str]
) -> str | json_type.JSON:
    """Substitute after parsing so values cannot change the JSON structure."""
    if notification.body_type == NotificationBodyTypeEnum.json:
        parsed = cast(json_type.JSON, json.loads(notification.body, strict=False))
        return _substitute_json(parsed, values)
    return _substitute(notification.body, values)


def _raise_for_status(response: ClientResponse) -> None:
    # aiohttp's ClientResponseError text contains the full URL, which can hold a token
    if not response.ok:
        raise ValueError(f"Notification service returned status {response.status}")


async def _send(
    body: str | json_type.JSON,
    notification: Notification,
    client_session: ClientSession,
) -> int | None:
    try:
        if notification.body_type == NotificationBodyTypeEnum.json:
            async with client_session.post(
                notification.url,
                json=body,
                headers=notification.headers,
            ) as response:
                _raise_for_status(response)
                return response.status
        elif notification.body_type == NotificationBodyTypeEnum.text:
            async with client_session.post(
                notification.url,
                data=body,
                headers=notification.headers,
            ) as response:
                _raise_for_status(response)
                return response.status
    except InvalidUrlClientError:
        logger.error(
            "Failed to send notification. Invalid URL", url=log_url(notification.url)
        )
        raise ValueError("Invalid URL") from None


async def send_notification(
    session: Session,
    notification: Notification,
    book_asin: str | None = None,
    other_replacements: dict[str, str] | None = None,
) -> int | None:
    if other_replacements is None:
        other_replacements = {}
    book_title = None
    book_authors = None
    book_narrators = None
    book_cover = None
    requesters: list[User] | None = None
    if book_asin:
        book = session.exec(
            select(Audiobook).where(Audiobook.asin == book_asin)
        ).first()
        if book:
            book_title = book.title
            book_authors = ",".join(book.authors)
            book_narrators = ",".join(book.narrators)
            book_cover = book.cover_image
            requesters = [req.user for req in book.requests]

        if "bookASIN" not in other_replacements:
            other_replacements["bookASIN"] = book_asin

    body = _render_body(
        notification,
        _variables(
            users=requesters,
            book_title=book_title,
            book_authors=book_authors,
            book_narrators=book_narrators,
            book_cover=book_cover,
            event_type=notification.event.value,
            other_replacements=other_replacements,
        ),
    )

    logger.info(
        "Sending notification",
        url=log_url(notification.url),
        body=body,
        event_type=notification.event.value,
        body_type=notification.body_type.value,
        headers=list(notification.headers),
    )

    try:
        async with ClientSession() as client_session:
            status = await _send(body, notification, client_session)
        logger.info(
            "Individual notification sent successfully",
            url=log_url(notification.url),
            status=status,
        )
        return status
    except Exception as e:
        logger.error(
            "Failed to send individual notification",
            url=log_url(notification.url),
            body=body,
            error=str(e),
        )
        raise


async def send_all_notifications(
    event_type: EventEnum,
    book_asin: str | None = None,
    other_replacements: dict[str, str] | None = None,
):
    if other_replacements is None:
        other_replacements = {}
    with next(get_session()) as session:
        notifications = session.exec(
            select(Notification).where(
                Notification.event == event_type, Notification.enabled
            )
        ).all()
        for notification in notifications:
            try:
                await send_notification(
                    session=session,
                    notification=notification,
                    book_asin=book_asin,
                    other_replacements=other_replacements,
                )
            except Exception as e:
                logger.error(
                    "Failed to send notification",
                    url=log_url(notification.url),
                    error=str(e),
                )


async def send_manual_notification(
    notification: Notification,
    book: ManualBookRequest,
    requester: User | None = None,
    other_replacements: dict[str, str] | None = None,
):
    """Send a notification for manual book requests"""
    if other_replacements is None:
        other_replacements = {}
    try:
        book_authors = ",".join(book.authors)
        book_narrators = ",".join(book.narrators)

        body = _render_body(
            notification,
            _variables(
                users=[requester] if requester else None,
                book_title=book.title,
                book_authors=book_authors,
                book_narrators=book_narrators,
                event_type=notification.event.value,
                other_replacements=other_replacements,
            ),
        )

        logger.info(
            "Sending manual notification",
            url=log_url(notification.url),
            body=body,
            event_type=notification.event.value,
            body_type=notification.body_type.value,
            headers=list(notification.headers),
        )

        async with ClientSession() as client_session:
            return await _send(body, notification, client_session)

    except Exception as e:
        logger.error("Failed to send manual notification", error=str(e))
        return None


async def send_all_manual_notifications(
    event_type: EventEnum,
    book_request: ManualBookRequest,
    other_replacements: dict[str, str] | None = None,
):
    if other_replacements is None:
        other_replacements = {}
    with next(get_session()) as session:
        user = session.exec(
            select(User).where(User.username == book_request.user_username)
        ).first()
        notifications = session.exec(
            select(Notification).where(
                Notification.event == event_type, Notification.enabled
            )
        ).all()
        for notif in notifications:
            await send_manual_notification(
                notification=notif,
                book=book_request,
                requester=user,
                other_replacements=other_replacements,
            )
