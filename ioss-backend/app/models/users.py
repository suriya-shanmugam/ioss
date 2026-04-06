from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class AuthenticatedUser(BaseModel):
    username: str | None = None
    email: str | None = None
    name: str | None = None
    sub: str | None = None

    @property
    def identifier(self) -> str:
        return self.username or self.email or self.name or self.sub or "unknown"


class UserProfile(BaseModel):
    user_id: str
    email: str = ""
    display_name: str = ""
    phone_number: str | None = None
    sms_opt_in: bool = False
    email_opt_in: bool = False
    created_at: str | None = None
    updated_at: str | None = None


class UpdateUserProfileRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: str | None = None
    display_name: str | None = None
    phone_number: str | None = None
    sms_opt_in: bool = False
    email_opt_in: bool = False

    @field_validator("phone_number")
    @classmethod
    def validate_phone_number(cls, value: str | None) -> str | None:
        if value in (None, ""):
            return None

        normalized = "".join(char for char in value if char.isdigit() or char == "+")
        if normalized.startswith("00"):
            normalized = f"+{normalized[2:]}"
        if not normalized.startswith("+"):
            normalized = f"+{normalized}"

        digits_only = normalized[1:]
        if not digits_only.isdigit() or not 8 <= len(digits_only) <= 15:
            raise ValueError("phone_number must be a valid international number")

        return normalized

    @model_validator(mode="after")
    def validate_sms_settings(self):
        if self.sms_opt_in and not self.phone_number:
            raise ValueError("phone_number is required when sms_opt_in is enabled")
        return self
