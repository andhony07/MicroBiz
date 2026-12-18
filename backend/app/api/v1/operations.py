"""Stage 4 API endpoints: expense categories, daily cash closings, and suppliers/bills/payments."""

from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.models.auth import User
from app.models.store import Store
from app.schemas.operations import (
    DailyCashClosingCreate,
    DailyCashClosingOut,
    DailyCashClosingReopenRequest,
    DailyCashPreviewOut,
    ExpenseCategoryCreate,
    ExpenseCategoryOut,
    ExpenseCategoryUpdate,
    SupplierBillCreate,
    SupplierBillOut,
    SupplierCreate,
    SupplierOut,
    SupplierPaymentCreate,
    SupplierPaymentOut,
    SupplierPaymentReverseRequest,
    SupplierUpdate,
)
from app.services.operations_service import (
    create_expense_category,
    create_or_reclose_daily_cash_closing,
    create_supplier,
    create_supplier_bill,
    delete_expense_category,
    list_daily_cash_closings,
    list_expense_categories,
    list_supplier_bills,
    list_supplier_payments,
    list_suppliers,
    preview_daily_cash_closing,
    record_supplier_payment,
    reopen_daily_cash_closing,
    reverse_supplier_payment,
    update_expense_category,
    update_supplier,
)

categories_router = APIRouter(prefix="/expense-categories", tags=["Expense Categories"])
cash_closings_router = APIRouter(prefix="/cash-closings", tags=["Daily Cash Closing"])
suppliers_router = APIRouter(prefix="/suppliers", tags=["Suppliers & Dues"])


# --- Expense Categories ---
@categories_router.get("", response_model=list[ExpenseCategoryOut])
def get_categories(
    include_inactive: bool = Query(default=False),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[ExpenseCategoryOut]:
    return list_expense_categories(db, store_id=store.id, include_inactive=include_inactive)


@categories_router.post("", response_model=ExpenseCategoryOut, status_code=status.HTTP_201_CREATED)
def add_category(
    payload: ExpenseCategoryCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ExpenseCategoryOut:
    return create_expense_category(db, store=store, user_id=current_user.id, data=payload)


@categories_router.patch("/{category_id}", response_model=ExpenseCategoryOut)
def patch_category(
    category_id: UUID,
    payload: ExpenseCategoryUpdate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ExpenseCategoryOut:
    return update_expense_category(
        db, store=store, category_id=category_id, user_id=current_user.id, data=payload
    )


@categories_router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_category(
    category_id: UUID,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> None:
    delete_expense_category(db, store=store, category_id=category_id, user_id=current_user.id)


# --- Daily Cash Closing ---
@cash_closings_router.get("/preview", response_model=DailyCashPreviewOut)
def get_cash_closing_preview(
    business_date: date = Query(...),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> DailyCashPreviewOut:
    return preview_daily_cash_closing(db, store_id=store.id, business_date=business_date)


@cash_closings_router.get("", response_model=list[DailyCashClosingOut])
def get_cash_closings(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[DailyCashClosingOut]:
    closings = list_daily_cash_closings(db, store_id=store.id)
    return [DailyCashClosingOut.model_validate(c) for c in closings]


@cash_closings_router.post("", response_model=DailyCashClosingOut, status_code=status.HTTP_201_CREATED)
def close_cash_day(
    payload: DailyCashClosingCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> DailyCashClosingOut:
    closing = create_or_reclose_daily_cash_closing(
        db, store=store, user_id=current_user.id, data=payload
    )
    return DailyCashClosingOut.model_validate(closing)


@cash_closings_router.post("/{closing_id}/reopen", response_model=DailyCashClosingOut)
def reopen_cash_day(
    closing_id: UUID,
    payload: DailyCashClosingReopenRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> DailyCashClosingOut:
    closing = reopen_daily_cash_closing(
        db,
        store=store,
        closing_id=closing_id,
        user_id=current_user.id,
        reason=payload.reason,
    )
    return DailyCashClosingOut.model_validate(closing)


# --- Suppliers, Bills & Payments ---
@suppliers_router.get("", response_model=list[SupplierOut])
def get_suppliers(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[SupplierOut]:
    return list_suppliers(db, store_id=store.id)


@suppliers_router.post("", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def add_supplier(
    payload: SupplierCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> SupplierOut:
    return create_supplier(db, store=store, user_id=current_user.id, data=payload)


@suppliers_router.patch("/{supplier_id}", response_model=SupplierOut)
def patch_supplier(
    supplier_id: UUID,
    payload: SupplierUpdate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> SupplierOut:
    return update_supplier(
        db, store=store, supplier_id=supplier_id, user_id=current_user.id, data=payload
    )


@suppliers_router.get("/bills", response_model=list[SupplierBillOut])
def get_bills(
    supplier_id: Optional[UUID] = Query(default=None),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[SupplierBillOut]:
    return list_supplier_bills(db, store_id=store.id, supplier_id=supplier_id)


@suppliers_router.post("/bills", response_model=SupplierBillOut, status_code=status.HTTP_201_CREATED)
def add_bill(
    payload: SupplierBillCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> SupplierBillOut:
    return create_supplier_bill(db, store=store, user_id=current_user.id, data=payload)


@suppliers_router.get("/payments", response_model=list[SupplierPaymentOut])
def get_payments(
    supplier_id: Optional[UUID] = Query(default=None),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[SupplierPaymentOut]:
    return list_supplier_payments(db, store_id=store.id, supplier_id=supplier_id)


@suppliers_router.post("/payments", response_model=SupplierPaymentOut, status_code=status.HTTP_201_CREATED)
def add_payment(
    payload: SupplierPaymentCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> SupplierPaymentOut:
    return record_supplier_payment(db, store=store, user_id=current_user.id, data=payload)


@suppliers_router.post("/payments/{payment_id}/reverse", response_model=SupplierPaymentOut)
def reverse_payment(
    payment_id: UUID,
    payload: SupplierPaymentReverseRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> SupplierPaymentOut:
    return reverse_supplier_payment(
        db,
        store=store,
        payment_id=payment_id,
        user_id=current_user.id,
        reason=payload.reason,
    )
