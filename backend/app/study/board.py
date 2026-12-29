from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.study.models import BoardItem, StudyRoom
from app.study.service import Reader, member_room_query, study_transaction

router = APIRouter(prefix="/api/v1/study-rooms/{room_id}/board", tags=["Study room boards"])
PAGE_SIZE = 100
Point = tuple[Annotated[int, Field(strict=True, ge=0, le=900)], Annotated[int, Field(strict=True, ge=0, le=480)]]


class Mark(BaseModel):
    model_config = ConfigDict(extra="forbid")
    color: Literal["ink", "olive", "clay", "blue"]


class Stroke(Mark):
    kind: Literal["stroke"]
    points: Annotated[list[Point], Field(min_length=1, max_length=1024)]


class Label(Mark):
    kind: Literal["text"]
    position: Point
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00-\x1f]+$")]


Content = Annotated[Stroke | Label, Field(discriminator="kind")]


class Change(BaseModel):
    id: UUID
    revision: int
    author_id: UUID
    author_name: str
    content: Content | None


class BoardPage(BaseModel):
    changes: list[Change]
    revision: int
    has_more: bool


def get_room(session: Session, room_id: UUID, reader_id: UUID, *, lock: bool = False) -> StudyRoom:
    statement = member_room_query(room_id, reader_id)
    if lock:
        # Assign revisions in commit order, including simultaneous edits by different members.
        statement = statement.with_for_update(of=StudyRoom)
    room = session.scalar(statement)
    if room is None:
        raise HTTPException(404, "Study room not found", headers={"Cache-Control": "no-store"})
    return room


def change_for(item: BoardItem, email: str) -> Change:
    return Change(
        id=item.id, revision=item.revision, author_id=item.author_id,
        author_name=email.partition("@")[0], content=item.content,
    )


@router.get("", summary="Read board changes since the last revision")
def read_board(
    room_id: UUID, reader: Reader, response: Response, after: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> BoardPage:
    response.headers["Cache-Control"] = "no-store"
    with study_transaction() as session:
        room = get_room(session, room_id, reader.id)
        if after == room.board_revision:
            return BoardPage(changes=[], revision=after, has_more=False)
        statement = (
            select(BoardItem, User.email)
            .join(User, User.id == BoardItem.author_id)
            .where(BoardItem.room_id == room_id, BoardItem.revision > after, BoardItem.revision <= room.board_revision)
            .order_by(BoardItem.revision)
            .limit(PAGE_SIZE + 1)
        )
        if after == 0:
            statement = statement.where(BoardItem.content.is_not(None))
        rows = session.execute(statement).all()
        changes = [change_for(item, email) for item, email in rows[:PAGE_SIZE]]
        more = len(rows) > PAGE_SIZE
        return BoardPage(changes=changes, revision=changes[-1].revision if more else room.board_revision, has_more=more)


@router.put("/{item_id}", summary="Add to the shared board")
def add_mark(room_id: UUID, item_id: UUID, payload: Content, reader: Reader, response: Response) -> Change:
    response.headers["Cache-Control"] = "no-store"
    content = payload.model_dump(mode="json")
    with study_transaction() as session:
        room = get_room(session, room_id, reader.id, lock=True)
        item = session.get(BoardItem, (room_id, item_id))
        if item is None:
            room.board_revision += 1
            item = BoardItem(
                room_id=room_id, id=item_id, author_id=reader.id, revision=room.board_revision, content=content,
            )
            session.add(item)
        elif item.author_id != reader.id or item.content != content:
            raise HTTPException(409, "Board item ID already used")
        return change_for(item, reader.email)


@router.delete("/{item_id}", summary="Undo one of your own board items")
def undo_mark(room_id: UUID, item_id: UUID, reader: Reader, response: Response) -> Change:
    response.headers["Cache-Control"] = "no-store"
    with study_transaction() as session:
        room = get_room(session, room_id, reader.id, lock=True)
        item = session.get(BoardItem, (room_id, item_id))
        if item is None or item.author_id != reader.id:
            raise HTTPException(404, "Board item not found")
        if item.content is not None:
            # Keep the ID so a retried write cannot bring back an erased mark.
            room.board_revision += 1
            item.revision = room.board_revision
            item.content = None
        return change_for(item, reader.email)
