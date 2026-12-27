"""The settings of a brand: what was saved in the console, or else core/brands.toml."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from api.brands.models import BrandSetting
from core.brands import Brand, brand_key, brand_rules


async def latest(session: AsyncSession, tenant_id: str, name: str) -> BrandSetting | None:
    found: BrandSetting | None = await session.scalar(
        select(BrandSetting)
        .where(BrandSetting.tenant_id == tenant_id, BrandSetting.brand_key == brand_key(name))
        .order_by(BrandSetting.version.desc())
        .limit(1)
    )
    return found


def rules_of(saved: BrandSetting) -> Brand:
    return Brand.model_validate({"tone": saved.tone, "actions": saved.actions, "languages": saved.languages})


async def load_rules(session: AsyncSession, tenant_id: str, name: str) -> Brand:
    """Read each time, so a change counts from the next message on.

    The client's test hooks use tenants of their own, so changes in the console never reach them.
    """
    saved = await latest(session, tenant_id, name)
    return rules_of(saved) if saved else brand_rules(name)


async def save(
    session: AsyncSession, tenant_id: str, name: str, rules: Brand, *, seen_version: int, operator: str
) -> bool:
    """False when someone else saved after `seen_version` was read."""
    now = await latest(session, tenant_id, name)
    if (now.version if now else 0) != seen_version:
        return False
    if now and rules_of(now) == rules:
        return True  # nothing changed
    added = await session.scalar(
        insert(BrandSetting)
        .values(
            tenant_id=tenant_id,
            brand_key=brand_key(name),
            brand=name,
            version=seen_version + 1,
            tone=rules.tone,
            actions=sorted(rules.actions),
            languages=list(rules.languages),
            operator=operator,
        )
        .on_conflict_do_nothing(index_elements=["tenant_id", "brand_key", "version"])
        .returning(BrandSetting.id)
    )
    return added is not None
