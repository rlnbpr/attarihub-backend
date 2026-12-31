from pydantic import BaseModel, Field, EmailStr


class EmailRequestIn(BaseModel):
    email: EmailStr


class EmailRequestOut(BaseModel):
    message: str = "کد ورود به ایمیل شما ارسال شد"
    dev_token: str | None = None  # فقط development بدون Resend


class EmailVerifyIn(BaseModel):
    email: EmailStr
    token: str


class RegisterCompleteIn(BaseModel):
    email: EmailStr
    token: str
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class PhoneLoginIn(BaseModel):
    phone: str


class TokenPairOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshIn(BaseModel):
    refresh_token: str


class EmailSendIn(BaseModel):
    to: EmailStr
    subject: str
    text: str | None = None
    html: str | None = None


class CustomerOut(BaseModel):
    id: int
    email: str | None = None
    email_verified: bool = False
    phone: str | None = None
    phone_verified: bool = False
    display_name: str | None = None
    bale_linked: bool = False
    is_admin: bool = False
