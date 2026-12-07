"""Idempotent CLI seed script for initial owner, store, and clearly labelled demo data."""

from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.schemas.store import StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store
from app.services.transaction_service import seed_demo_transactions


def run_seed() -> None:
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        owner = ensure_owner_role_and_user(
            db,
            email=settings.seed_owner_email,
            password=settings.seed_owner_password,
            full_name=settings.seed_owner_name,
        )
        store = create_or_get_store(
            db,
            owner_id=owner.id,
            data=StoreCreate(
                name="Sri Lakshmi Kirana & General Store",
                business_type="Grocery Store",
                address="Main Market Road, Bengaluru",
                demo_mode_enabled=True,
            ),
        )
        created = seed_demo_transactions(db, store=store, user_id=owner.id, count=25)
        print(f"Seed complete: owner={owner.email}, store='{store.name}', demo_txns={created}")


if __name__ == "__main__":
    run_seed()
