from pydantic import BaseModel, Field


class EmailRequestIn(BaseModel):
    email: str


class EmailRequestOut(BaseModel):
    message: str = "کد ورود به ایمیل شما ارسال شد"
    dev_token: str | None = None  # فقط development بدون Resend


class EmailVerifyIn(BaseModel):
    email: str
    token: str


class PhoneLoginIn(BaseModel):
    phone: str


class TokenPairOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshIn(BaseModel):
    refresh_token: str


class CustomerOut(BaseModel):
    id: int
    email: str | None = None
    email_verified: bool = False
    phone: str | None = None
    phone_verified: bool = False
    display_name: str | None = None
    bale_linked: bool = False
