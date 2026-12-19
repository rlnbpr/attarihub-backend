from pydantic import BaseModel, Field, StringConstraints
from typing import Annotated

# reusable constrained strings
TitleStr = Annotated[str, Field(min_length=1, max_length=80)]
FullNameStr = Annotated[str, Field(min_length=1, max_length=120)]
AddressStr = Annotated[str, Field(min_length=1, max_length=1000)]
PostalCodeStr = Annotated[str | None, Field(max_length=20)]
PhoneStr = Annotated[str | None, Field(max_length=20)]


class CustomerAddressIn(BaseModel):
    """Create / update a customer address."""
    title: TitleStr
    full_name: FullNameStr
    phone: PhoneStr = None
    address: AddressStr
    postal_code: PostalCodeStr = None
    is_default: bool = False


class CustomerAddressOut(BaseModel):
    id: int
    title: str
    full_name: str
    phone: str | None
    address: str
    postal_code: str | None
    is_default: bool
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}
