import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from db import Base, engine, get_db
from security import create_token, current_user_id, hash_password, verify_password

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").lower()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="User Service", lifespan=lifespan)


@app.get("/health")
def health():
    return {"service": "user", "status": "ok"}


@app.post("/register", response_model=schemas.UserOut, status_code=201)
def register(body: schemas.UserCreate, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(models.User).where(models.User.email == email)):
        raise HTTPException(409, "Email already registered")
    user = models.User(
        email=email,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role="admin" if email == ADMIN_EMAIL else "customer",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@app.post("/login", response_model=schemas.Token)
def login(body: schemas.UserLogin, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return schemas.Token(access_token=create_token(user.id, user.email, user.role))


@app.get("/me", response_model=schemas.UserOut)
def me(user_id: int = Depends(current_user_id), db: Session = Depends(get_db)):
    user = db.get(models.User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    return user
