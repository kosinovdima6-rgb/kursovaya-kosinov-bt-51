"""Create PostgreSQL schema before starting the Flask web server."""
import os
from app import create_app, db

if __name__ == "__main__":
    if not os.getenv("DATABASE_URL", "").startswith(("postgresql://", "postgresql+psycopg2://")):
        raise SystemExit("DATABASE_URL must point to PostgreSQL.")
    app = create_app()
    with app.app_context():
        db.create_all()
        print("PostgreSQL schema initialized.")
