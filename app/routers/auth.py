"""Login (token para API e cookie para o painel), logout, usuário atual e gestão de atendentes."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.schemas import LoginIn, TokenOut, UserCreate, UserOut, UserUpdate
from app.security import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    client_ip,
    create_access_token,
    current_user,
    hash_password,
    login_limiter,
    new_csrf_token,
    require_admin,
    verify_password,
)
from app.seed import AGENTS as DEMO_AGENTS

DEMO_USERNAMES = {username for username, _, _ in DEMO_AGENTS}
router = APIRouter(prefix="/api")


def _authenticate(db: Session, request: Request, username: str, password: str) -> User:
    key = f"{client_ip(request)}|{username.lower()}"
    if login_limiter.blocked(key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas. Aguarde alguns minutos.",
        )
    user = db.scalar(select(User).where(User.username == username.lower()))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        login_limiter.fail(key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário ou senha inválidos.")
    login_limiter.reset(key)
    return user


@router.post(
    "/auth/token",
    response_model=TokenOut,
    summary="Token JWT para clientes da API (OAuth2 password)",
    tags=["autenticação"],
)
def token(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = _authenticate(db, request, form.username, form.password)
    return TokenOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


@router.post(
    "/auth/login",
    response_model=UserOut,
    summary="Login do painel web (grava cookies de sessão)",
    tags=["autenticação"],
)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = _authenticate(db, request, body.username, body.password)
    settings = get_settings()
    max_age = settings.token_expire_minutes * 60
    response.set_cookie(
        ACCESS_COOKIE,
        create_access_token(user),
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        new_csrf_token(),
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return user


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT, tags=["autenticação"])
def logout(response: Response):
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


@router.get("/auth/me", response_model=UserOut, tags=["autenticação"])
def me(user: User = Depends(current_user)):
    return user


@router.get("/users", response_model=list[UserOut], tags=["usuários"])
def list_users(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.full_name)).all()


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED, tags=["usuários"])
def create_user(body: UserCreate, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = User(
        username=body.username,
        full_name=body.full_name,
        role=body.role.value,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Nome de usuário já existe.") from None
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut, tags=["usuários"])
def update_user(user_id: int, body: UserUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuário não encontrado.")
    if user.id == admin.id and (body.is_active is False or (body.role and body.role.value != admin.role)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Você não pode desativar nem rebaixar a si.")
    if get_settings().demo_mode and user.username in DEMO_USERNAMES:
        # Demo pública com senha compartilhada: impede que um visitante tranque os usuários de demonstração.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Usuários de demonstração são protegidos.")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(user, field, value.value if hasattr(value, "value") else value)
    db.commit()
    db.refresh(user)
    return user
