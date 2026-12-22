import uuid

from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """Data access layer for public.users."""

    @staticmethod
    def get_by_id(db: Session, user_id: uuid.UUID) -> User | None:
        """Fetch a user profile by primary key UUID."""
        return db.get(User, user_id)
