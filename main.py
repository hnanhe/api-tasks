import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pwdlib import PasswordHash
from pydantic import BaseModel, StringConstraints
from sqlmodel import Field, Session, SQLModel, create_engine, select

# ---------- Configuration (lue dans l'environnement) ----------

JWT_SECRET = os.environ.get("JWT_SECRET")
if not JWT_SECRET:
    raise RuntimeError("La variable d'environnement JWT_SECRET n'est pas définie")

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")
JWT_ALGORITHM = "HS256"
TOKEN_MINUTES = 30

Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
]
Username = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=3, max_length=30, pattern=r"^[a-zA-Z0-9_]+$"),
]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]


# ---------- Modèles : utilisateurs ----------

class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)
    hashed_password: str
    role: str = "user"


class UserIn(SQLModel):
    username: Username
    password: Password


class UserOut(SQLModel):
    id: int
    username: str
    role: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ---------- Modèles : tâches ----------

class TaskBase(SQLModel):
    title: Title
    completed: bool = False


class Task(TaskBase, table=True):
    id: int | None = Field(default=None, primary_key=True)
    owner_id: int = Field(foreign_key="user.id")


class TaskIn(TaskBase):
    pass


class TaskUpdate(SQLModel):
    title: Title | None = None
    completed: bool | None = None


class TaskOut(TaskBase):
    id: int
    owner_id: int


# ---------- Base de données ----------

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///tasks.db")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)


def get_session():
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]

password_hash = PasswordHash.recommended()


def create_admin_if_missing():
    if not ADMIN_PASSWORD:
        return
    with Session(engine) as session:
        if session.exec(select(User).where(User.username == "admin")).first():
            return
        admin = User(
            username="admin",
            hashed_password=password_hash.hash(ADMIN_PASSWORD),
            role="admin",
        )
        session.add(admin)
        session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    SQLModel.metadata.create_all(engine)
    create_admin_if_missing()
    yield


app = FastAPI(title="API Tasks", lifespan=lifespan)


# ---------- Authentification ----------

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# Hash factice : on vérifie toujours un mot de passe, même si l'utilisateur
# n'existe pas, pour que le temps de réponse ne révèle pas les comptes existants.
DUMMY_HASH = password_hash.hash("mot-de-passe-factice")


def authenticate(session: Session, username: str, password: str) -> User | None:
    user = session.exec(select(User).where(User.username == username)).first()
    if user is None:
        password_hash.verify(password, DUMMY_HASH)
        return None
    if not password_hash.verify(password, user.hashed_password):
        return None
    return user


def create_access_token(user: User) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    payload = {"sub": user.username, "role": user.role, "exp": expire}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)], session: SessionDep
) -> User:
    unauthorized = HTTPException(
        status_code=401,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.InvalidTokenError:
        raise unauthorized
    user = session.exec(select(User).where(User.username == payload.get("sub"))).first()
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    return user


def get_task_or_404(session: Session, task_id: int) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


def check_can_edit(task: Task, user: User):
    if task.owner_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Not your task")


# ---------- Endpoints : santé et comptes ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/users", status_code=201)
def register(user_in: UserIn, session: SessionDep) -> UserOut:
    exists = session.exec(select(User).where(User.username == user_in.username)).first()
    if exists:
        raise HTTPException(status_code=409, detail="Username already taken")
    user = User(
        username=user_in.username,
        hashed_password=password_hash.hash(user_in.password),
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


@app.post("/token")
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], session: SessionDep
) -> Token:
    user = authenticate(session, form.username, form.password)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(access_token=create_access_token(user))


@app.get("/users/me")
def me(user: CurrentUser) -> UserOut:
    return user


# ---------- Endpoints : tâches ----------

@app.get("/tasks")
def list_tasks(session: SessionDep) -> list[TaskOut]:
    return session.exec(select(Task)).all()


@app.get("/tasks/{task_id}")
def get_task(task_id: int, session: SessionDep) -> TaskOut:
    return get_task_or_404(session, task_id)


@app.post("/tasks", status_code=201)
def create_task(task_in: TaskIn, user: CurrentUser, session: SessionDep) -> TaskOut:
    task = Task.model_validate(task_in, update={"owner_id": user.id})
    session.add(task)
    session.commit()
    session.refresh(task)
    return task


@app.put("/tasks/{task_id}")
def update_task(
    task_id: int, task_in: TaskIn, user: CurrentUser, session: SessionDep
) -> TaskOut:
    task = get_task_or_404(session, task_id)
    check_can_edit(task, user)
    task.sqlmodel_update(task_in.model_dump())
    session.add(task)
    session.commit()
    session.refresh(task)
    return task


@app.patch("/tasks/{task_id}")
def patch_task(
    task_id: int, task_up: TaskUpdate, user: CurrentUser, session: SessionDep
) -> TaskOut:
    task = get_task_or_404(session, task_id)
    check_can_edit(task, user)
    task.sqlmodel_update(task_up.model_dump(exclude_none=True))
    session.add(task)
    session.commit()
    session.refresh(task)
    return task


@app.delete("/tasks/{task_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_task(task_id: int, session: SessionDep):
    task = get_task_or_404(session, task_id)
    session.delete(task)
    session.commit()
