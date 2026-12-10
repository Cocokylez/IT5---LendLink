from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from app.extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"

    ROLE_BORROWER = "borrower"
    ROLE_OWNER = "owner"
    ROLE_ADMIN = "admin"

    VALID_ROLES = {
        ROLE_BORROWER,
        ROLE_OWNER,
        ROLE_ADMIN,
    }

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(
        db.String(255),
        unique=True,
        nullable=False,
        index=True,
    )
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.String(30),
        nullable=False,
        default=ROLE_BORROWER,
    )
    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True,
    )
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        db.CheckConstraint(
            "role IN ('borrower', 'owner', 'admin')",
            name="ck_users_valid_role",
        ),
    )

    borrower_profile = db.relationship(
        "BorrowerProfile",
        back_populates="user",
        uselist=False,
    )

    owned_lenders = db.relationship(
        "Lender",
        back_populates="owner",
        foreign_keys="Lender.owner_user_id",
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def has_role(self, role):
        return self.role == role

    def get_id(self):
        return str(self.id)