from pydantic import BaseModel, ConfigDict, Field


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    price: float = Field(gt=0)
    stock: int = Field(ge=0, default=0)


class ProductOut(ProductCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class StockChange(BaseModel):
    quantity: int = Field(gt=0)
