"""Store profile and receiving bank/UPI account endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.models.auth import User
from app.models.store import Store
from app.schemas.store import (
    ReceivingAccountCreate,
    ReceivingAccountOut,
    ReceivingAccountUpdate,
    StoreCreate,
    StoreOut,
    StoreUpdate,
)
from app.services.store_service import (
    create_or_get_store,
    create_receiving_account,
    list_receiving_accounts,
    save_store_logo,
    update_receiving_account,
    update_store,
)

router = APIRouter(prefix="/stores", tags=["Store & Receiving Accounts"])


@router.get("/current", response_model=StoreOut)
def get_current_store(store: Store = Depends(get_owner_store)) -> StoreOut:
    """Get the active owner's store profile."""
    return StoreOut.model_validate(store)


@router.post("/current", response_model=StoreOut, status_code=status.HTTP_201_CREATED)
def setup_store(
    payload: StoreCreate,
    current_user: User = Depends(require_role("owner")),
    db: Session = Depends(get_db),
) -> StoreOut:
    """Create initial store profile if not yet configured."""
    store = create_or_get_store(db, owner_id=current_user.id, data=payload)
    return StoreOut.model_validate(store)


@router.patch("/current", response_model=StoreOut)
def patch_store(
    payload: StoreUpdate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> StoreOut:
    """Update store profile settings (including demonstration mode toggle)."""
    updated = update_store(db, store=store, user_id=current_user.id, data=payload)
    return StoreOut.model_validate(updated)


@router.post("/current/logo", response_model=StoreOut)
async def upload_logo(
    file: UploadFile = File(...),
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> StoreOut:
    """Upload store logo for branded QR exports."""
    content = await file.read()
    updated = save_store_logo(
        db,
        store=store,
        user_id=current_user.id,
        filename=file.filename or "logo.png",
        content=content,
    )
    return StoreOut.model_validate(updated)


@router.get("/current/accounts", response_model=list[ReceivingAccountOut])
def get_accounts(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[ReceivingAccountOut]:
    """List configured receiving UPI/bank accounts."""
    accounts = list_receiving_accounts(db, store_id=store.id)
    return [ReceivingAccountOut.model_validate(a) for a in accounts]


@router.post(
    "/current/accounts",
    response_model=ReceivingAccountOut,
    status_code=status.HTTP_201_CREATED,
)
def add_account(
    payload: ReceivingAccountCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ReceivingAccountOut:
    """Add a receiving UPI/bank account (configured and verified by owner)."""
    account = create_receiving_account(db, store=store, user_id=current_user.id, data=payload)
    return ReceivingAccountOut.model_validate(account)


@router.patch("/current/accounts/{account_id}", response_model=ReceivingAccountOut)
def edit_account(
    account_id: UUID,
    payload: ReceivingAccountUpdate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ReceivingAccountOut:
    """Update receiving account details or verification status."""
    account = update_receiving_account(
        db, store=store, account_id=account_id, user_id=current_user.id, data=payload
    )
    return ReceivingAccountOut.model_validate(account)
