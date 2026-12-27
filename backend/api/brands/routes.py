"""Settings per brand, for the console. There is no login, so anyone with the address can change them."""

from typing import get_args

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.brands import service
from api.brands.models import BrandSetting
from api.brands.schemas import BrandOut, BrandsOut, ChangeOut, SaveBrand
from api.conversations.wording import HELLO
from api.ndrs.models import NDREvent
from core.brands import Action, Brand, Tone, brand_key, brand_rules
from core.deps import NamedOperator, Session, TenantId

router = APIRouter(prefix="/brands", tags=["brands"])
CHANGES = 20


@router.get("")
async def list_brands(session: Session, tenant_id: TenantId) -> BrandsOut:
    return await _all(session, tenant_id)


@router.post("")
async def save_brand(
    body: SaveBrand, operator: NamedOperator, session: Session, tenant_id: TenantId
) -> BrandsOut:
    names = await _names(session, tenant_id)
    name = names.get(brand_key(body.brand))
    if name is None:
        raise HTTPException(404, "unknown_brand")
    if not await service.save(
        session, tenant_id, name, body.rules, seen_version=body.version, operator=operator
    ):
        raise HTTPException(409, "brand_changed")
    await session.commit()
    return await _all(session, tenant_id)


async def _names(session: AsyncSession, tenant_id: str) -> dict[str, str]:
    """Every brand that we have an NDR for."""
    found = await session.scalars(
        select(NDREvent.brand).where(NDREvent.tenant_id == tenant_id).distinct().order_by(NDREvent.brand)
    )
    return {brand_key(name): name for name in found}


def _actions(rules: Brand) -> list[Action]:
    return [action for action in get_args(Action) if action in rules.actions]


async def _all(session: AsyncSession, tenant_id: str) -> BrandsOut:
    saved = list(
        await session.scalars(
            select(BrandSetting).where(BrandSetting.tenant_id == tenant_id).order_by(BrandSetting.id.desc())
        )
    )
    newest: dict[str, BrandSetting] = {}
    for row in saved:
        newest.setdefault(row.brand_key, row)
    brands = []
    for key, name in sorted((await _names(session, tenant_id)).items()):
        row_now = newest.get(key)
        rules = service.rules_of(row_now) if row_now else brand_rules(name)
        brands.append(
            BrandOut(
                brand=name,
                version=row_now.version if row_now else 0,
                tone=rules.tone,
                actions=_actions(rules),
                languages=list(rules.languages),
                changed_by=row_now.operator if row_now else None,
                changed_at=row_now.at if row_now else None,
            )
        )
    changes = []
    for row in saved[:CHANGES]:
        rules = service.rules_of(row)
        changes.append(
            ChangeOut(
                brand=row.brand,
                tone=rules.tone,
                actions=_actions(rules),
                languages=list(rules.languages),
                operator=row.operator,
                at=row.at,
            )
        )
    tones: tuple[Tone, ...] = get_args(Tone)
    return BrandsOut(brands=brands, changes=changes, greetings={tone: HELLO[tone]["en"] for tone in tones})
