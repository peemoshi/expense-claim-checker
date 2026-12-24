"""The structured receipt every part of the project works with."""

from pydantic import BaseModel, ConfigDict, Field

AMOUNT_FIELDS = (
    "subtotal",
    "tax",
    "service_charge",
    "discount",
    "total",
    "cash_paid",
    "change",
)


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    quantity: float | None = None
    unit_price: int | None = None
    line_price: int | None = None


class Receipt(BaseModel):
    """Money is in whole rupiah. Null means the value is not on the receipt."""

    model_config = ConfigDict(extra="forbid")

    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: int | None = None
    tax: int | None = None
    service_charge: int | None = None
    discount: int | None = None
    total: int | None = None
    cash_paid: int | None = None
    change: int | None = None
