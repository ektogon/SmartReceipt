"""Duplicate receipt detection.

Exact duplicates are identified by the SHA-256 hash of the uploaded image.
Probable duplicates use store, date, total and product overlap. Nothing is
deleted automatically: the caller only receives candidates and decides.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session

from database.models import Receipt
from database.repository import ReceiptRepository
from utils.text import jaccard, normalize_product_name, similarity, token_set


@dataclass(slots=True)
class DuplicateCandidate:
    receipt: Receipt
    kind: str  # "exact" | "probable"
    score: float
    reasons: list[str] = field(default_factory=list)

    @property
    def receipt_id(self) -> int:
        return self.receipt.id


def _store_matches(left: str | None, right: str | None) -> tuple[bool, bool]:
    if not left or not right:
        return False, False
    a, b = normalize_product_name(left), normalize_product_name(right)
    if a == b:
        return True, True
    return similarity(a, b) >= 0.8, False


def find_duplicates(
    session: Session,
    *,
    image_hash: str | None,
    store_name: str | None,
    purchase_date: date | None,
    total_amount: int | None,
    item_names: list[str] | None = None,
    exclude_id: int | None = None,
) -> list[DuplicateCandidate]:
    repository = ReceiptRepository(session)
    candidates: dict[int, DuplicateCandidate] = {}

    if image_hash:
        for receipt in repository.find_by_hash(image_hash):
            if exclude_id is not None and receipt.id == exclude_id:
                continue
            candidates[receipt.id] = DuplicateCandidate(
                receipt=receipt,
                kind="exact",
                score=1.0,
                reasons=["Совпадает SHA-256 изображения"],
            )

    names = [name for name in (item_names or []) if name and name.strip()]
    item_tokens = token_set(" ".join(names))
    for receipt in repository.find_duplicate_candidates(
        store_name=store_name,
        purchase_date=purchase_date,
        total_amount=total_amount,
        exclude_id=exclude_id,
    ):
        if receipt.id in candidates:
            continue

        score = 0.0
        reasons: list[str] = []

        store_equal, store_similar = _store_matches(store_name, receipt.store_name)
        if store_equal:
            score += 0.25
            reasons.append("Совпадает магазин")
        elif store_similar:
            score += 0.12
            reasons.append("Похожее название магазина")

        if purchase_date and receipt.purchase_date == purchase_date:
            score += 0.30
            reasons.append("Совпадает дата")

        if total_amount is not None and receipt.total_amount == total_amount:
            score += 0.25
            reasons.append("Совпадает итоговая сумма")

        if item_tokens and receipt.items:
            candidate_tokens = token_set(" ".join(item.product_name for item in receipt.items))
            overlap = jaccard(item_tokens, candidate_tokens)
            if overlap >= 0.4:
                score += 0.20 * overlap
                reasons.append(f"Пересечение товаров: {overlap:.0%}")

        if score >= 0.55 and len(reasons) >= 2:
            candidates[receipt.id] = DuplicateCandidate(
                receipt=receipt,
                kind="probable",
                score=round(min(score, 1.0), 3),
                reasons=reasons,
            )

    return sorted(candidates.values(), key=lambda candidate: candidate.score, reverse=True)


def has_exact_duplicate(session: Session, image_hash: str | None, exclude_id: int | None = None) -> bool:
    if not image_hash:
        return False
    for receipt in ReceiptRepository(session).find_by_hash(image_hash):
        if exclude_id is None or receipt.id != exclude_id:
            return True
    return False
