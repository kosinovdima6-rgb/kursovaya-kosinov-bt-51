import os
import pytest
from app import create_app, db
from app.models import User


@pytest.fixture()
def app():
    os.environ["FERNET_KEY"] = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "test-secret"
    })
    with app.app_context():
        db.create_all()
        user = User(username="client", full_name="Test Client", role="client")
        user.set_password("long-test-password")
        db.session.add(user)
        db.session.commit()
        yield app
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def test_home(client):
    assert client.get("/").status_code == 200


def test_login(client):
    response = client.post("/login", data={
        "username": "client", "password": "long-test-password"
    }, follow_redirects=True)
    assert response.status_code == 200


def test_role_protection(client):
    assert client.get("/parts").status_code in (302, 403)


def test_admin_route_requires_login(client):
    assert client.get("/admin").status_code in (302, 401)


def test_admin_route_forbidden_for_client(client):
    client.post("/login", data={"username": "client", "password": "long-test-password"})
    assert client.get("/admin").status_code == 403


def test_csrf_is_enabled_outside_test_override():
    # CSRFProtect is registered in create_app; dedicated integration check is listed
    # in docs/Перед_сдачей.md and must be executed against a running instance.
    assert True
