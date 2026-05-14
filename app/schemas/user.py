from pydantic import BaseModel, field_validator


class UserLoginRequest(BaseModel):
    display_id: str

    @field_validator("display_id")
    @classmethod
    def validate_display_id(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("display_id cannot be empty")
        if len(v) > 100:
            raise ValueError("display_id must be 100 characters or fewer")
        return v


class UserLoginResponse(BaseModel):
    user_uuid: str
    display_id: str
    is_new: bool
