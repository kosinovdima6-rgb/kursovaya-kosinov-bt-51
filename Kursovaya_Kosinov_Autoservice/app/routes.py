from functools import wraps
from datetime import datetime
import hashlib
import secrets
import re
from decimal import Decimal, InvalidOperation
from datetime import date

from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, session
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy import select, or_
from . import db
from .models import User, Vehicle, ServiceRequest, Part, PartMovement, AuditLog, UserSession

bp = Blueprint("main", __name__)

CURRENT_YEAR = date.today().year
PHONE_RE = re.compile(r"^[0-9]{10,15}$")
NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё]+(?: [A-Za-zА-Яа-яЁё]+){1,2}$")
USERNAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё0-9_.-]{3,80}$")
TEXT_RE = re.compile(r"^[A-Za-zА-Яа-яЁё0-9 .,'’()_+/-]+$")


def valid_full_name(value):
    return bool(NAME_RE.fullmatch((value or "").strip()))


def valid_phone(value):
    value = (value or "").strip()
    if not value:
        return False
    return bool(PHONE_RE.fullmatch(value))


def valid_username(value):
    return bool(USERNAME_RE.fullmatch((value or "").strip()))


def valid_vehicle_text(value):
    value = (value or "").strip()
    return bool(value) and len(value) <= 60 and bool(TEXT_RE.fullmatch(value))


def valid_vin(value):
    value = (value or "").strip().upper()
    return 5 <= len(value) <= 17 and bool(re.fullmatch(r"[A-HJ-NPR-Z0-9]+", value))


def starter_stock():
    """Create a small starter consumables catalog only for an empty stock."""
    items = [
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
    added = []
    for sku, name, qty, price in items:
        if sku not in existing_skus:
            part = Part(sku=sku, name=name, quantity=qty, unit_price=Decimal(str(price)))
            db.session.add(part)
            db.session.flush()
            added.append(part)
    # Record opening balances only for newly added catalog positions.
    for part in added:
        db.session.add(PartMovement(part_id=part.id, user_id=current_user.id,
                                    delta=part.quantity, reason="Стартовый каталог расходников"))
    if added:
        db.session.commit()



@bp.before_app_request
def validate_tracked_session():
    # Invalidate signed-cookie sessions when the DB session has been revoked
    # (for example after an administrator resets a user's password).
    if current_user.is_authenticated:
        token = session.get("session_tracking_token")
        if not token or not current_user.is_active:
            logout_user()
            session.clear()
            return
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        tracked = UserSession.query.filter_by(
            user_id=current_user.id,
            session_token_hash=token_hash,
            revoked_at=None
        ).first()
        if not tracked:
            logout_user()
            session.clear()
            return
        tracked.last_seen_at = datetime.utcnow()
        db.session.commit()

STATUS_LABELS = {
    "new": "Новая", "accepted": "Принята", "in_progress": "В работе",
    "done": "Выполнена", "cancelled": "Отменена"
}
STATUS_ORDER = ["new", "accepted", "in_progress", "done", "cancelled"]
ROLE_LABELS = {"client": "Клиент", "employee": "Сотрудник", "admin": "Администратор"}


def audit(event, details=""):
    try:
        db.session.add(AuditLog(
            user_id=current_user.id if current_user.is_authenticated else None,
            event=event, details=(details or "")[:500],
            ip_address=request.headers.get("X-Forwarded-For", request.remote_addr)
        ))
    except Exception:
        db.session.rollback()


def roles(*allowed):
    def deco(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            if not current_user.is_active or current_user.role not in allowed:
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return deco


def service_master_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role != "employee" or not current_user.is_service_master:
            abort(403)
        return fn(*args, **kwargs)
    return wrapped


@bp.app_context_processor
def inject_helpers():
    return {"status_labels": STATUS_LABELS, "role_labels": ROLE_LABELS}


@bp.route("/")
def index():
    return render_template("index.html")


@bp.route("/shop")
def shop():
    return render_template("shop.html")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        full_name = request.form.get("full_name", "").strip()
        phone = request.form.get("phone", "").strip()
        if (not valid_username(username) or len(password) < 10 or
                not valid_full_name(full_name) or not valid_phone(phone)):
            flash("Проверьте логин, ФИО (2–3 слова, только буквы), телефон и пароль (от 10 символов).", "warning")
            return redirect(url_for("main.register"))
        if User.query.filter_by(username=username).first():
            flash("Такой логин уже занят.", "warning")
            return redirect(url_for("main.register"))
        user = User(username=username, full_name=full_name, role="client")
        user.set_password(password)
        user.set_phone(phone)
        db.session.add(user)
        db.session.flush()
        audit("user.register", f"Создан аккаунт клиента id={user.id}")
        db.session.commit()
        login_user(user)
        return redirect(url_for("main.dashboard"))
    return render_template("register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = db.session.scalar(select(User).where(
            User.username == request.form.get("username", "").strip()
        ))
        if user and user.is_active and user.check_password(request.form.get("password", "")):
            login_user(user, remember=False, fresh=True)
            session.permanent = True
            token = secrets.token_urlsafe(32)
            session["session_tracking_token"] = token
            db.session.add(UserSession(
                user_id=user.id,
                session_token_hash=hashlib.sha256(token.encode()).hexdigest(),
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent", "")[:300]
            ))
            audit("auth.login.success", "Успешный вход")
            db.session.commit()
            if user.role == "admin":
                return redirect(url_for("main.admin"))
            return redirect(url_for("main.dashboard"))
        audit("auth.login.failed", "Неуспешная попытка входа")
        db.session.commit()
        flash("Неверный логин или пароль.", "danger")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    token = session.get("session_tracking_token")
    if token:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        active = UserSession.query.filter_by(
            user_id=current_user.id, session_token_hash=token_hash, revoked_at=None
        ).first()
        if active:
            active.revoked_at = datetime.utcnow()
    audit("auth.logout", "Выход из системы")
    db.session.commit()
    logout_user()
    session.clear()
    return redirect(url_for("main.index"))


@bp.route("/dashboard")
@login_required
def dashboard():
    if current_user.role == "admin":
        return redirect(url_for("main.admin"))
    query = ServiceRequest.query
    if current_user.role == "client":
        query = query.filter_by(client_id=current_user.id)
    elif current_user.role == "employee" and not current_user.is_service_master:
        query = query.filter_by(mechanic_id=current_user.id)
    requests_list = query.order_by(ServiceRequest.requested_at.desc()).limit(100).all()
    stats = {
        "all": query.count(),
        "new": query.filter_by(status="new").count(),
        "in_progress": query.filter_by(status="in_progress").count(),
        "done": query.filter_by(status="done").count(),
        "vehicles": Vehicle.query.filter_by(owner_id=current_user.id).count()
                    if current_user.role == "client" else Vehicle.query.count(),
        "parts": Part.query.count() if current_user.role == "employee" else 0
    }
    mechanics = User.query.filter_by(role="employee", is_service_master=False).order_by(
        User.full_name
    ).all() if current_user.role == "employee" and current_user.is_service_master else []
    return render_template("dashboard.html", requests=requests_list, stats=stats,
                           mechanics=mechanics, status_order=STATUS_ORDER)


@bp.route("/vehicles", methods=["GET", "POST"])
@login_required
def vehicles():
    if request.method == "POST":
        if current_user.role != "client":
            abort(403)
        try:
            year_raw = request.form.get("year", "").strip()
            year = int(year_raw)
        except ValueError:
            abort(400)
        make = request.form.get("make", "").strip()
        model = request.form.get("model", "").strip()
        vin = request.form.get("vin", "").strip()
        if (not valid_vehicle_text(make) or not valid_vehicle_text(model) or
                not valid_vin(vin) or (year is not None and not 1940 <= year <= CURRENT_YEAR)):
            flash(f"Проверьте марку, модель, VIN и год (1940–{CURRENT_YEAR}).", "warning")
            return redirect(url_for("main.vehicles"))
        vehicle = Vehicle(owner_id=current_user.id, make=make, model=model,
                          year=year, vin_encrypted=b"")
        vehicle.set_vin(vin)
        db.session.add(vehicle)
        db.session.flush()
        audit("vehicle.create", f"Создан автомобиль id={vehicle.id}")
        db.session.commit()
        flash("Автомобиль добавлен.", "success")
        return redirect(url_for("main.vehicles"))
    items = Vehicle.query.filter_by(owner_id=current_user.id).all() if current_user.role == "client" else Vehicle.query.order_by(Vehicle.id.desc()).all()
    return render_template("vehicles.html", vehicles=items, current_year=CURRENT_YEAR)


@bp.route("/vehicles/<int:vid>/delete", methods=["POST"])
@login_required
def delete_vehicle(vid):
    vehicle = Vehicle.query.get_or_404(vid)
    if current_user.role == "client":
        if vehicle.owner_id != current_user.id:
            abort(403)
    elif current_user.role != "admin":
        abort(403)

    # Do not remove a vehicle while service history is linked to it.
    if ServiceRequest.query.filter_by(vehicle_id=vehicle.id).first():
        flash("Нельзя удалить автомобиль: с ним связаны заявки и история обслуживания.", "warning")
        return redirect(url_for("main.vehicles"))

    audit("vehicle.delete", f"Удалён автомобиль id={vehicle.id}")
    db.session.delete(vehicle)
    db.session.commit()
    flash("Автомобиль удалён.", "success")
    return redirect(url_for("main.vehicles"))


@bp.route("/requests/new", methods=["GET", "POST"])
@roles("client")
def new_request():
    vehicles_list = Vehicle.query.filter_by(owner_id=current_user.id).all()
    if request.method == "POST":
        try:
            vehicle_id = int(request.form["vehicle_id"])
            mileage = int(request.form.get("mileage") or 0) or None
        except (ValueError, KeyError):
            abort(400)
        if mileage is not None and not 0 <= mileage <= 2_000_000:
            abort(400)
        vehicle = db.session.get(Vehicle, vehicle_id)
        if not vehicle or vehicle.owner_id != current_user.id:
            abort(403)
        description = request.form.get("description", "").strip()
        if not description or len(description) > 2000:
            flash("Описание должно содержать от 1 до 2000 символов.", "warning")
            return redirect(url_for("main.new_request"))
        item = ServiceRequest(vehicle_id=vehicle.id, client_id=current_user.id,
                              description=description, mileage=mileage)
        db.session.add(item)
        db.session.flush()
        audit("request.create", f"Создана заявка id={item.id}")
        db.session.commit()
        flash("Заявка создана.", "success")
        return redirect(url_for("main.dashboard"))
    return render_template("request_new.html", vehicles=vehicles_list)


@bp.route("/requests/<int:rid>/status", methods=["POST"])
@roles("employee")
def update_status(rid):
    item = ServiceRequest.query.get_or_404(rid)
    if not current_user.is_service_master and item.mechanic_id != current_user.id:
        abort(403)
    status = request.form.get("status")
    if status not in STATUS_ORDER:
        abort(400)
    item.status = status
    report = request.form.get("work_report", "").strip()
    if len(report) > 3000:
        flash("Отчёт не должен превышать 3000 символов.", "warning")
        return redirect(url_for("main.dashboard"))
    if report:
        item.work_report = report
    audit("request.status.update", f"Заявка {rid}: статус {status}")
    db.session.commit()
    flash("Заявка обновлена.", "success")
    return redirect(url_for("main.dashboard"))


@bp.route("/requests/<int:rid>/assign", methods=["POST"])
@service_master_required
def assign_mechanic(rid):
    item = ServiceRequest.query.get_or_404(rid)
    mechanic_id = request.form.get("mechanic_id", type=int)
    if mechanic_id:
        mechanic = User.query.get_or_404(mechanic_id)
        if mechanic.role != "employee" or mechanic.is_service_master:
            abort(400)
        item.mechanic_id = mechanic.id
        if item.status == "new":
            item.status = "accepted"
        audit("request.assign", f"Заявка {rid} назначена сотруднику {mechanic.id}")
        flash(f"Заявка №{rid} назначена сотруднику {mechanic.full_name}.", "success")
    else:
        item.mechanic_id = None
        audit("request.unassign", f"С заявки {rid} снято назначение")
        flash("Назначение снято.", "info")
    db.session.commit()
    return redirect(url_for("main.dashboard"))


@bp.route("/history/<int:vid>")
@login_required
def history(vid):
    vehicle = Vehicle.query.get_or_404(vid)
    if current_user.role == "client" and vehicle.owner_id != current_user.id:
        abort(403)
    if current_user.role == "employee" and not current_user.is_service_master:
        if not ServiceRequest.query.filter_by(vehicle_id=vid, mechanic_id=current_user.id).first():
            abort(403)
    if current_user.role == "admin":
        abort(403)
    records = ServiceRequest.query.filter_by(vehicle_id=vehicle.id).order_by(
        ServiceRequest.requested_at.desc()
    ).all()
    return render_template("history.html", vehicle=vehicle, records=records)


@bp.route("/parts", methods=["GET", "POST"])
@roles("employee")
def parts():
    if not current_user.is_service_master:
        abort(403)
    if request.method == "POST":
        try:
            quantity = int(request.form["quantity"])
        except (ValueError, KeyError):
            abort(400)
        if quantity < 0:
            abort(400)
        sku = request.form.get("sku", "").strip().upper()
        name = request.form.get("name", "").strip()
        try:
            price = Decimal(request.form.get("unit_price", ""))
        except (InvalidOperation, TypeError):
            abort(400)
        if (not re.fullmatch(r"[A-ZА-ЯЁ0-9-]{2,40}", sku) or
                not name or len(name) > 120 or quantity < 0 or
                not price.is_finite() or price < 0 or price > Decimal("99999999.99") or
                Part.query.filter_by(sku=sku).first()):
            flash("Проверьте артикул, название, количество и цену. Артикул должен быть уникальным.", "warning")
            return redirect(url_for("main.parts"))
        part = Part(sku=sku, name=name, quantity=quantity, unit_price=price)
        db.session.add(part)
        db.session.flush()
        db.session.add(PartMovement(part_id=part.id, user_id=current_user.id,
                                    delta=quantity, reason="Начальный остаток"))
        audit("part.create", f"Создана складская позиция {part.sku}")
        db.session.commit()
        flash("Позиция добавлена на склад.", "success")
        return redirect(url_for("main.parts"))
    starter_stock()
    return render_template("parts.html", parts=Part.query.order_by(Part.name).all())


@bp.route("/parts/<int:pid>/movement", methods=["POST"])
@roles("employee")
def movement(pid):
    if not current_user.is_service_master:
        abort(403)
    part = Part.query.get_or_404(pid)
    try:
        delta = int(request.form["delta"])
    except (ValueError, KeyError):
        abort(400)
    if delta == 0 or abs(delta) > 1_000_000:
        abort(400)
    if part.quantity + delta < 0:
        flash("Нельзя списать больше, чем есть на складе.", "danger")
        return redirect(url_for("main.parts"))
    reason = request.form.get("reason", "").strip() or "Без комментария"
    if len(reason) > 200:
        abort(400)
    part.quantity += delta
    db.session.add(PartMovement(
        part_id=part.id, user_id=current_user.id, delta=delta,
        reason=reason
    ))
    audit("part.movement", f"Склад {part.sku}: изменение {delta}")
    db.session.commit()
    flash("Остаток склада обновлён.", "success")
    return redirect(url_for("main.parts"))


@bp.route("/admin/appointments")
@roles("admin")
def admin_appointments_compat():
    """Compatibility route for older admin menu links."""
    flash("Раздел записей находится в общем обзоре администратора.", "info")
    return redirect(url_for("main.admin"))


@bp.route("/admin")
@roles("admin")
def admin():
    stats = {
        "users": User.query.count(),
        "clients": User.query.filter_by(role="client").count(),
        "employees": User.query.filter_by(role="employee").count(),
        "masters": User.query.filter_by(role="employee", is_service_master=True).count(),
        "requests": ServiceRequest.query.count(),
        "new": ServiceRequest.query.filter_by(status="new").count(),
        "progress": ServiceRequest.query.filter_by(status="in_progress").count(),
        "done": ServiceRequest.query.filter_by(status="done").count(),
        "vehicles": Vehicle.query.count(),
        "parts": Part.query.count()
    }
    recent_users = User.query.order_by(User.created_at.desc()).limit(8).all()
    recent_logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(10).all()
    return render_template("admin.html", stats=stats, recent_users=recent_users,
                           recent_logs=recent_logs)


@bp.route("/admin/users")
@roles("admin")
def users():
    users_list = User.query.order_by(User.id.desc()).all()
    return render_template("users.html", users=users_list)


@bp.route("/admin/users/create", methods=["POST"])
@roles("admin")
def create_user():
    username = request.form.get("username", "").strip()
    full_name = request.form.get("full_name", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "")
    is_master = request.form.get("is_service_master") == "1"
    phone = request.form.get("phone", "").strip()
    if (not valid_username(username) or len(password) < 10 or
            not valid_full_name(full_name) or not valid_phone(phone) or role not in ROLE_LABELS):
        flash("Проверьте логин, ФИО (2–3 слова), телефон, роль и пароль (минимум 10 символов).", "warning")
        return redirect(url_for("main.users"))
    if is_master and role != "employee":
        abort(400)
    if User.query.filter_by(username=username).first():
        flash("Такой логин уже существует.", "danger")
        return redirect(url_for("main.users"))
    user = User(username=username, full_name=full_name, role=role, is_service_master=is_master)
    user.set_password(password)
    user.set_phone(phone)
    db.session.add(user)
    db.session.flush()
    audit("admin.user.create", f"Создан пользователь id={user.id}, роль={role}, мастер={is_master}")
    db.session.commit()
    flash("Пользователь создан.", "success")
    return redirect(url_for("main.users"))


@bp.route("/admin/users/<int:uid>/edit", methods=["POST"])
@roles("admin")
def edit_user(uid):
    user = User.query.get_or_404(uid)
    username = request.form.get("username", "").strip()
    full_name = request.form.get("full_name", "").strip()
    role = request.form.get("role", "")
    is_master = request.form.get("is_service_master") == "1"
    phone = request.form.get("phone", "").strip()
    if (not valid_username(username) or not valid_full_name(full_name) or
            not valid_phone(phone) or role not in ROLE_LABELS or
            (is_master and role != "employee")):
        flash("Проверьте логин, ФИО (2–3 слова), телефон и роль.", "warning")
        return redirect(url_for("main.users"))
    if user.id == current_user.id and role != "admin":
        flash("Нельзя снять роль администратора у собственной учётной записи.", "danger")
        return redirect(url_for("main.users"))
    if user.role == "admin" and role != "admin" and User.query.filter_by(role="admin").count() <= 1:
        flash("Нельзя изменить роль последнего администратора.", "danger")
        return redirect(url_for("main.users"))
    duplicate = User.query.filter(User.username == username, User.id != uid).first()
    if duplicate:
        flash("Логин уже занят.", "danger")
        return redirect(url_for("main.users"))
    user.username = username
    user.full_name = full_name
    user.role = role
    user.is_service_master = is_master
    user.set_phone(phone)
    audit("admin.user.update", f"Изменён пользователь id={uid}")
    db.session.commit()
    flash("Данные пользователя обновлены.", "success")
    return redirect(url_for("main.users"))


@bp.route("/admin/users/<int:uid>/password", methods=["POST"])
@roles("admin")
def reset_user_password(uid):
    user = User.query.get_or_404(uid)
    password = request.form.get("password", "")
    if len(password) < 10:
        flash("Пароль должен содержать минимум 10 символов.", "warning")
        return redirect(url_for("main.users"))
    user.set_password(password)
    # Revoke all tracked sessions for this account after credential reset.
    UserSession.query.filter_by(user_id=uid, revoked_at=None).update(
        {"revoked_at": datetime.utcnow()}, synchronize_session=False
    )
    audit("admin.user.password_reset", f"Сброшен пароль пользователя id={uid}")
    db.session.commit()
    flash("Пароль изменён; активные сессии пользователя отозваны.", "success")
    return redirect(url_for("main.users"))


@bp.route("/admin/users/<int:uid>/toggle", methods=["POST"])
@roles("admin")
def toggle_user(uid):
    user = User.query.get_or_404(uid)
    if user.id == current_user.id:
        flash("Нельзя заблокировать собственную учётную запись.", "danger")
        return redirect(url_for("main.users"))
    if user.role == "admin" and user.is_active and User.query.filter_by(role="admin", is_active=True).count() <= 1:
        flash("Нельзя заблокировать последнего активного администратора.", "danger")
        return redirect(url_for("main.users"))
    user.is_active = not user.is_active
    if not user.is_active:
        UserSession.query.filter_by(user_id=uid, revoked_at=None).update(
            {"revoked_at": datetime.utcnow()}, synchronize_session=False
        )
    audit("admin.user.toggle", f"Пользователь id={uid}; active={user.is_active}")
    db.session.commit()
    flash("Статус доступа обновлён.", "success")
    return redirect(url_for("main.users"))


@bp.route("/admin/users/<int:uid>/delete", methods=["POST"])
@roles("admin")
def delete_user(uid):
    user = User.query.get_or_404(uid)
    if user.id == current_user.id:
        flash("Нельзя удалить собственный аккаунт.", "danger")
        return redirect(url_for("main.users"))
    if user.role == "admin" and User.query.filter_by(role="admin").count() <= 1:
        flash("Нельзя удалить последнего администратора.", "danger")
        return redirect(url_for("main.users"))
    linked = (
        Vehicle.query.filter_by(owner_id=uid).first()
        or ServiceRequest.query.filter(or_(ServiceRequest.client_id == uid,
                                           ServiceRequest.mechanic_id == uid)).first()
        or PartMovement.query.filter_by(user_id=uid).first()
        or AuditLog.query.filter_by(user_id=uid).first()
        or UserSession.query.filter_by(user_id=uid).first()
    )
    if linked:
        flash("Удаление запрещено: с аккаунтом связана история. Заблокируйте пользователя вместо удаления.", "warning")
        return redirect(url_for("main.users"))
    audit("admin.user.delete", f"Удалён пользователь id={uid}")
    db.session.delete(user)
    db.session.commit()
    flash("Пользователь удалён.", "success")
    return redirect(url_for("main.users"))


@bp.app_errorhandler(403)
def forbidden(error):
    audit("security.access_denied", request.path)
    db.session.commit()
    return render_template("error.html", code=403, message="Недостаточно прав для этого действия."), 403


@bp.app_errorhandler(404)
def missing(error):
    return render_template("error.html", code=404, message="Объект не найден."), 404

@bp.route("/requests/<int:rid>/delete", methods=["POST"])
@roles("admin", "employee")
def delete_request(rid):
    item = ServiceRequest.query.get_or_404(rid)
    if current_user.role == "employee" and not current_user.is_service_master:
        abort(403)

    audit("request.delete", f"Удалена заявка id={item.id}")
    db.session.delete(item)
    db.session.commit()
    flash("Заявка удалена.", "success")
    if current_user.role == "admin":
        return redirect(url_for("main.admin"))
    return redirect(url_for("main.dashboard"))
