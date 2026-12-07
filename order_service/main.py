import os
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from db import Base, engine, get_db
from security import current_user

PRODUCT_URL = os.getenv("PRODUCT_SERVICE_URL", "http://product-service:8000")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Order Service", lifespan=lifespan)


@app.get("/health")
def health():
    return {"service": "order", "status": "ok"}


@app.post("/", response_model=schemas.OrderOut, status_code=201)
def create_order(body: schemas.OrderCreate, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    """Place an order.

    1. Fetch each product from product-service (price snapshot)
    2. Reserve stock atomically
    3. Save the order
    If anything fails midway, already-reserved stock is released
    (a simple compensating action, the idea behind the Saga pattern).
    """
    reserved: list[schemas.OrderItemIn] = []
    lines: list[models.OrderItem] = []

    with httpx.Client(base_url=PRODUCT_URL, timeout=5) as client:
        try:
            for item in body.items:
                r = client.get(f"/{item.product_id}")
                if r.status_code == 404:
                    raise HTTPException(404, f"Product {item.product_id} not found")
                r.raise_for_status()
                product = r.json()

                r = client.post(f"/internal/{item.product_id}/reduce-stock", json={"quantity": item.quantity})
                if r.status_code == 409:
                    raise HTTPException(409, f"Insufficient stock for '{product['name']}'")
                r.raise_for_status()
                reserved.append(item)

                lines.append(models.OrderItem(
                    product_id=item.product_id,
                    product_name=product["name"],
                    unit_price=product["price"],
                    quantity=item.quantity,
                ))

            order = models.Order(
                user_id=user["id"],
                total=round(sum(l.unit_price * l.quantity for l in lines), 2),
                items=lines,
            )
            db.add(order)
            db.commit()
            db.refresh(order)
            return order

        except Exception as exc:
            db.rollback()
            for item in reserved:  # compensating action
                try:
                    client.post(f"/internal/{item.product_id}/restock", json={"quantity": item.quantity})
                except httpx.HTTPError:
                    pass
            if isinstance(exc, HTTPException):
                raise
            if isinstance(exc, httpx.HTTPError):
                raise HTTPException(503, "Product service unavailable")
            raise


@app.get("/", response_model=list[schemas.OrderOut])
def my_orders(user: dict = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(models.Order).where(models.Order.user_id == user["id"]).order_by(models.Order.id.desc())
    return db.scalars(stmt).all()


@app.get("/{order_id}", response_model=schemas.OrderOut)
def get_order(order_id: int, user: dict = Depends(current_user), db: Session = Depends(get_db)):
    order = db.get(models.Order, order_id)
    if not order or order.user_id != user["id"]:
        raise HTTPException(404, "Order not found")
    return order
