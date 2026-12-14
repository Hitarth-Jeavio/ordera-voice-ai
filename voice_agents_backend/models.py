"""SQLAlchemy 2 mappings reflected from the same SQLite schema used by FastAPI."""
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, relationship, sessionmaker

import database

load_dotenv()
database.initialize()
engine = create_engine("sqlite://", creator=database.connect)
SessionLocal = sessionmaker(engine)


class Base(DeclarativeBase):
    pass


Base.metadata.reflect(bind=engine)
tables = Base.metadata.tables


class Restaurant(Base):
    __table__ = tables["restaurants"]
    dining_tables = relationship("RestaurantTable", back_populates="restaurant")
    menu_items = relationship("MenuItem", back_populates="restaurant")
    orders = relationship("Order", back_populates="restaurant")
    reservations = relationship("Reservation", back_populates="restaurant")
    sessions = relationship("VoiceSession", back_populates="restaurant")


class User(Base):
    __table__ = tables["users"]
    orders = relationship("Order", back_populates="user")
    reservations = relationship("Reservation", back_populates="user")
    sessions = relationship("VoiceSession", back_populates="user")


class RestaurantTable(Base):
    __table__ = tables["restaurant_tables"]
    restaurant = relationship("Restaurant", back_populates="dining_tables")
    orders = relationship("Order", viewonly=True)
    reservations = relationship("Reservation", viewonly=True)


class MenuItem(Base):
    __table__ = tables["menu_items"]
    restaurant = relationship("Restaurant", back_populates="menu_items")
    order_items = relationship("OrderItem", viewonly=True)


class Order(Base):
    __table__ = tables["orders"]
    user = relationship("User", back_populates="orders")
    restaurant = relationship("Restaurant", back_populates="orders")
    # Composite joins share restaurant_id. Only the restaurant relationship writes it.
    table = relationship("RestaurantTable", viewonly=True)
    reservation = relationship("Reservation", viewonly=True)
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")


class OrderItem(Base):
    __table__ = tables["order_items"]
    order = relationship("Order", back_populates="items")
    menu_item = relationship("MenuItem", viewonly=True)


class Reservation(Base):
    __table__ = tables["reservations"]
    user = relationship("User", back_populates="reservations")
    restaurant = relationship("Restaurant", back_populates="reservations")
    table = relationship("RestaurantTable", viewonly=True)


class VoiceSession(Base):
    __table__ = tables["sessions"]
    user = relationship("User", back_populates="sessions")
    restaurant = relationship("Restaurant", back_populates="sessions")
    messages = relationship("Message", back_populates="session", cascade="all, delete-orphan")


class Message(Base):
    __table__ = tables["messages"]
    session = relationship("VoiceSession", back_populates="messages")
