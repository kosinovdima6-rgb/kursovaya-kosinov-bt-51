from datetime import datetime
from flask_login import UserMixin
from sqlalchemy import Index
from . import db, bcrypt
from cryptography.fernet import Fernet
import os


def cipher():
    key = os.getenv("FERNET_KEY")
    if not key:
        raise RuntimeError("FERNET_KEY is not configured. Generate one and put it in .env.")
    return Fernet(key.encode())


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(128), nullable=False)
    # Four primary roles from the assignment: client, employee, admin.
    # Guest is anonymous and therefore is not stored as a user.
    role = db.Column(db.String(20), nullable=False, default="client", index=True)
    # Service master is an employee with additional operational permissions.
    is_service_master = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    full_name = db.Column(db.String(120), nullable=False)
    phone_encrypted = db.Column(db.LargeBinary)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def set_password(self, password):
        self.password_hash = bcrypt.generate_password_hash(password).decode("utf-8")

    def check_password(self, password):
        return bcrypt.check_password_hash(self.password_hash, password)

    def set_phone(self, value):
        self.phone_encrypted = cipher().encrypt(value.encode("utf-8")) if value else None

    def get_phone(self):
        return cipher().decrypt(self.phone_encrypted).decode("utf-8") if self.phone_encrypted else ""

    def get_id(self):
        return str(self.id)


class Vehicle(db.Model):
    __tablename__ = "vehicles"
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    make = db.Column(db.String(60), nullable=False)
    model = db.Column(db.String(60), nullable=False)
    year = db.Column(db.Integer)
    vin_encrypted = db.Column(db.LargeBinary, nullable=False)
    owner = db.relationship("User", backref="vehicles")

    def set_vin(self, value):
        self.vin_encrypted = cipher().encrypt(value.upper().encode("utf-8"))

    def get_vin(self):
        return cipher().decrypt(self.vin_encrypted).decode("utf-8")


class ServiceRequest(db.Model):
    __tablename__ = "service_requests"
    id = db.Column(db.Integer, primary_key=True)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicles.id"), nullable=False, index=True)
    client_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    mechanic_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    requested_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    status = db.Column(db.String(24), default="new", nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    work_report = db.Column(db.Text)
    mileage = db.Column(db.Integer)
    vehicle = db.relationship("Vehicle")
    client = db.relationship("User", foreign_keys=[client_id])
    mechanic = db.relationship("User", foreign_keys=[mechanic_id])


class Part(db.Model):
    __tablename__ = "parts"
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    unit_price = db.Column(db.Numeric(10, 2), nullable=False, default=0)


class PartMovement(db.Model):
    __tablename__ = "part_movements"
    id = db.Column(db.Integer, primary_key=True)
    part_id = db.Column(db.Integer, db.ForeignKey("parts.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    delta = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    part = db.relationship("Part")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    event = db.Column(db.String(80), nullable=False, index=True)
    details = db.Column(db.String(500))
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    user = db.relationship("User")


class UserSession(db.Model):
    __tablename__ = "user_sessions"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    session_token_hash = db.Column(db.String(64), unique=True, nullable=False)
    ip_address = db.Column(db.String(45))
    user_agent = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_seen_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    revoked_at = db.Column(db.DateTime)
    user = db.relationship("User")


Index("ix_service_requests_status_requested", ServiceRequest.status, ServiceRequest.requested_at)
