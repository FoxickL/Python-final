from typing import Optional

import strawberry

from database import SessionLocal
from models import Product


@strawberry.type
class ProductType:
    id: int
    name: str
    price: float


@strawberry.type
class Query:
    @strawberry.field
    def product(self, id: int) -> Optional[ProductType]:
        with SessionLocal() as db:
            product = db.get(Product, id)
            if product is None:
                return None

            return ProductType(
                id=product.id,
                name=product.name,
                price=product.price,
            )


schema = strawberry.Schema(query=Query)
