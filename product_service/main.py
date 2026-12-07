from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import select, update
from sqlalchemy.orm import Session

import models
import schemas
from db import Base, engine, get_db
from security import require_admin


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Product Service", lifespan=lifespan)


@app.get("/health")
def health():
    return {"service": "product", "status": "ok"}


@app.get("/", response_model=list[schemas.ProductOut])
def list_products(
    q: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(models.Product).order_by(models.Product.id).limit(limit).offset(offset)
    if q:
        stmt = stmt.where(models.Product.name.ilike(f"%{q}%"))
    return db.scalars(stmt).all()


@app.post("/", response_model=schemas.ProductOut, status_code=201, dependencies=[Depends(require_admin)])
def create_product(body: schemas.ProductCreate, db: Session = Depends(get_db)):
    product = models.Product(**body.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@app.get("/{product_id}", response_model=schemas.ProductOut)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.get(models.Product, product_id)
    if not product:
        raise HTTPException(404, "Product not found")
    return product


# ---- Internal endpoints: called by order-service only. The gateway blocks /internal/* ----
@app.post("/internal/{product_id}/reduce-stock")
def reduce_stock(product_id: int, body: schemas.StockChange, db: Session = Depends(get_db)):
    # Atomic conditional UPDATE: no race condition, stock can never go negative
    result = db.execute(
        update(models.Product)
        .where(models.Product.id == product_id, models.Product.stock >= body.quantity)
        .values(stock=models.Product.stock - body.quantity)
    )
    db.commit()
    if result.rowcount == 0:
        raise HTTPException(409, "Insufficient stock or product not found")
    return {"ok": True}


@app.post("/internal/{product_id}/restock")
def restock(product_id: int, body: schemas.StockChange, db: Session = Depends(get_db)):
    db.execute(
        update(models.Product)
        .where(models.Product.id == product_id)
        .values(stock=models.Product.stock + body.quantity)
    )
    db.commit()
    return {"ok": True}
