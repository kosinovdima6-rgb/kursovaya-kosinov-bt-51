"""Idempotent demo data seed. Creates 5,000 service requests if absent."""
import os
import random
from datetime import datetime, timedelta
from decimal import Decimal
from sqlalchemy import select
from app import create_app, db
from app.models import User, Vehicle, ServiceRequest, Part

app = create_app()

with app.app_context():
    if not db.engine.dialect.name == "postgresql":
        raise SystemExit("Seed script must run against PostgreSQL.")

    accounts = [
        ("admin", "admin", "Администратор", "ChangeMe_Admin_2026!", False),
        ("master", "employee", "Мастер сервиса", "ChangeMe_Master_2026!", True),
        ("mechanic", "employee", "Сотрудник СТО", "ChangeMe_Mechanic_2026!", False),
        ("client", "client", "Тестовый клиент", "ChangeMe_Client_2026!", False),
    ]
    for username, role, name, password, is_master in accounts:
        user = db.session.scalar(select(User).where(User.username == username))
        if not user:
            user = User(username=username, role=role, full_name=name,
                        is_service_master=is_master)
            user.set_password(password)
            db.session.add(user)
    db.session.commit()

    client = db.session.scalar(select(User).where(User.username == "client"))
    mechanic = db.session.scalar(select(User).where(User.username == "mechanic"))
    makes = ["Lada", "Toyota", "Kia", "Hyundai", "Volkswagen", "Renault", "Skoda"]
    statuses = ["new", "accepted", "in_progress", "done", "cancelled"]
    descriptions = [
        "Плановое техническое обслуживание", "Диагностика двигателя",
        "Проверка тормозной системы", "Замена масла и фильтров",
        "Проверка подвески", "Диагностика электрооборудования"
    ]

    existing = ServiceRequest.query.count()
    if existing < 5000:
        to_make = 5000 - existing
        batch = []
        for i in range(to_make):
            vehicle = Vehicle(
                owner_id=client.id,
                make=random.choice(makes),
                model=f"Demo-{existing+i+1}",
                year=random.randint(2005, 2025),
                vin_encrypted=b""
            )
            # Demo VINs are encrypted with the configured Fernet key.
            vehicle.set_vin(f"DEMO{existing+i+1:014d}"[:17])
            db.session.add(vehicle)
            db.session.flush()
            req = ServiceRequest(
                vehicle_id=vehicle.id,
                client_id=client.id,
                mechanic_id=mechanic.id if i % 3 else None,
                requested_at=datetime.utcnow() - timedelta(days=random.randint(0, 730)),
                status=statuses[i % len(statuses)],
                description=random.choice(descriptions),
                mileage=random.randint(1000, 250000)
            )
            batch.append(req)
            if len(batch) >= 250:
                db.session.add_all(batch)
                db.session.commit()
                batch.clear()
        if batch:
            db.session.add_all(batch)
            db.session.commit()

    stock = [
        ("CONS-001", "Щётки стеклоочистителя универсальные", 12, 650),
        ("CONS-002", "Фильтр салонный", 15, 480),
        ("CONS-003", "Фильтр воздушный", 12, 720),
        ("CONS-004", "Фильтр масляный", 20, 390),
        ("CONS-005", "Лампа H7", 20, 260),
        ("CONS-006", "Лампа H4", 16, 240),
        ("CONS-007", "Предохранители автомобильные набор", 10, 350),
        ("CONS-008", "Очиститель тормозов", 12, 420),
        ("CONS-009", "Моторное масло 5W-30, 1 л", 18, 850),
        ("CONS-010", "Антифриз, 1 л", 10, 390),
        ("CONS-011", "Свеча зажигания", 24, 310),
        ("CONS-012", "Перчатки нитриловые, упаковка", 8, 590),
        ("CONS-013", "Хомуты пластиковые, набор", 10, 180),
        ("CONS-014", "Тряпки микрофибра, набор", 8, 300),
        ("CONS-015", "Жидкость стеклоомывателя, 5 л", 10, 450),
    ]
    existing_skus = {row[0] for row in db.session.query(Part.sku).all()}
    for sku, name, quantity, price in stock:
        if sku not in existing_skus:
            part = Part(sku=sku, name=name, quantity=quantity,
                        unit_price=Decimal(str(price)))
            db.session.add(part)
            db.session.flush()
            db.session.add(PartMovement(
                part_id=part.id, user_id=mechanic.id,
                delta=quantity, reason="Стартовый каталог расходников"
            ))
    db.session.commit()

    print("Seed complete.")
    print("service_requests:", ServiceRequest.query.count())
    print("vehicles:", Vehicle.query.count())
    print("Demo credentials are documented in README; change them after first login.")
