from pydantic import BaseModel, Field

# Deliberately loose: just enough to catch typos without an email-validator dependency
EMAIL_PATTERN = r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$"


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenData(BaseModel):
    username: str | None = None


class CodeRequest(BaseModel):
    email: str = Field(max_length=255, pattern=EMAIL_PATTERN)


class RegisterRequest(CodeRequest):
    name: str = Field(min_length=1, max_length=255, pattern=r"\S")


class CodeSent(BaseModel):
    """The same whether or not the address has an account."""

    challenge_id: str
    expires_in: int = Field(description="Seconds until the code expires")


class CodeSubmit(BaseModel):
    challenge_id: str = Field(max_length=64)
    code: str = Field(pattern=r"^[0-9]{6}$")
