#handle request , validasi input
from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RegisterBuyerIn(BaseModel):
    username: str = Field(min_length=3)
    password: str = Field(min_length=6)


class MeOut(BaseModel):
    id: int
    username: str
    role: str


# Items
class ItemIn(BaseModel):
    sku: str
    name: str
    price: float


class ItemOut(BaseModel):
    id: int
    sku: str
    name: str
    price: float

    class Config:
        from_attributes = True


class StockInIn(BaseModel):
    item_id: int
    qty: int = Field(gt=0)


# Orders
class SOLineIn(BaseModel):
    item_id: int
    qty: int = Field(gt=0)


class SOCreateIn(BaseModel):
    lines: List[SOLineIn]


class SOLineOut(BaseModel):
    item_id: int
    qty: int
    unit_price: float

    class Config:
        from_attributes = True


class InvoiceOut(BaseModel):
    id: int
    invoice_no: str
    total: float
    created_at: datetime

    class Config:
        from_attributes = True


class SOOut(BaseModel):
    id: int
    buyer_user_id: int
    status: str
    created_at: datetime
    lines: List[SOLineOut] = []
    invoice: Optional[InvoiceOut] = None

    class Config:
        from_attributes = True
