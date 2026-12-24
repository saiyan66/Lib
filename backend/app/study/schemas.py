from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.study.models import RoomVisibility


class RoomMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    visibility: RoomVisibility
