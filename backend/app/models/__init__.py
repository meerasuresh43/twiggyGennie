"""Export all ORM models so Base.metadata registers every table."""

from app.models.cart import Cart, CartItem
from app.models.catalog import Dish, Restaurant
from app.models.order import ORDER_STATUSES, Order, OrderItem, OrderPreview, OrderStatusHistory
from app.models.user import User, UserProfile

__all__ = [
    "ORDER_STATUSES",
    "Cart",
    "CartItem",
    "Dish",
    "Order",
    "OrderItem",
    "OrderPreview",
    "OrderStatusHistory",
    "Restaurant",
    "User",
    "UserProfile",
]
