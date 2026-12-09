from contextlib import asynccontextmanager
import os
import secrets
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import select
from strawberry.fastapi import GraphQLRouter

from database import Base, SessionLocal, engine
from graphql_schema import schema
from models import Order, Product, User, UserRole, Register

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "development-only-change-this-secret")
ALGORITHM = "HS256"
pwd_context = CryptContext(schemes=["bcrypt"])
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")
limiter = Limiter(key_func=get_remote_address)


def hash_password(password: str):
    return pwd_context.hash(password)


def verify_password(plain, hashed):
    return pwd_context.verify(plain, hashed)

@asynccontextmanager
async def lifespan(app: FastAPI):
    create_data()
    yield


app = FastAPI(title="Kt3", description="Связи между таблицами", version="1.0.0", lifespan=lifespan)
app.include_router(GraphQLRouter(schema), prefix="/graphql")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("CORS_ORIGIN", "http://localhost:5173")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def create_data():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == "Anna@gmail.com")) is not None:
            return
        book = Product(name="Книга", price=850)
        headphones = Product(name="Наушники", price=2400)
        mug = Product(name="Кружка", price=500)
        orders = [Order(total_price=3250, products=[book, headphones]), Order(total_price=1350, products=[book, mug])]
        user = User(name="Анна", age=24, email="Anna@gmail.com", hashed_password=hash_password(secrets.token_urlsafe()), role=UserRole.USER.value, orders=orders)
        db.add(user)
        db.commit()


@app.post("/auth/register", status_code=201, tags=["auth"])
def register(data: Register):
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == data.email)):
            raise HTTPException(status_code=409, detail="Email уже зарегистрирован")
        user = User(name=data.email.split("@")[0], age=0, email=data.email, hashed_password=hash_password(data.password), role=UserRole.USER.value)
        db.add(user)
        try:
            db.commit()
            db.refresh(user)
        except Exception:
            db.rollback()
            raise HTTPException(status_code=409, detail="Email уже зарегистрирован")
        return {"id": user.id, "email": user.email, "role": user.role}


@app.post("/auth/login", tags=["auth"])
@limiter.limit("5/minute")
def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == form_data.username))
        if not user or not verify_password(form_data.password, user.hashed_password):
            raise HTTPException(status_code=401, detail="Неверный email или пароль", headers={"WWW-Authenticate": "Bearer"})
        payload = {"sub": str(user.id)}
        access_token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
        return {"access_token": access_token, "token_type": "bearer"}


def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    credentials_error = HTTPException(status_code=401, detail="Недействительный токен", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise credentials_error
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="Пользователь не найден", headers={"WWW-Authenticate": "Bearer"})
        db.expunge(user)
        return user


def require_role(*allowed_roles: UserRole):
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in [role.value for role in allowed_roles]:
            raise HTTPException(status_code=403, detail="Недостаточно прав")
        return current_user
    return role_checker


@app.get("/profile", tags=["auth"])
def read_profile(current_user: User = Depends(get_current_user)):
    return {"id": current_user.id, "email": current_user.email, "role": current_user.role}


@app.get("/admin", tags=["admin"])
def admin_endpoint(current_user: User = Depends(require_role(UserRole.ADMIN))):
    return {"message": "Доступ разрешён", "email": current_user.email}


@app.get('/users/{user_id}', summary='Получить пользователя и его заказы', tags=['user'])
def get_user(user_id: int):
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail='Пользователь не найден')
        return {'id': user.id, 'name': user.name, 'orders': [{'id': order.id, 'total_price': order.total_price} for order in user.orders]}


@app.get('/orders/{order_id}', summary='Получить заказ, пользователя и товары', tags=['order'])
def get_order(order_id: int):
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(status_code=404, detail='Заказ не найден')
        return {'id': order.id, 'total_price': order.total_price, 'user': {'id': order.user.id, 'name': order.user.name}, 'products': [{'id': p.id, 'name': p.name, 'price': p.price} for p in order.products]}


@app.get('/products/{product_id}', summary='Получить товар и его заказы', tags=['product'])
def get_product(product_id: int):
    with SessionLocal() as db:
        product = db.get(Product, product_id)
        if product is None:
            raise HTTPException(status_code=404, detail='Товар не найден')
        return {'id': product.id, 'name': product.name, 'price': product.price, 'orders': [{'id': order.id, 'total_price': order.total_price} for order in product.orders]}
