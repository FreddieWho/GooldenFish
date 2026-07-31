"""Account & session management service (spec §9.1, §12.1)."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import gen_ulid
from app.core.constants import AccountStatus, ActorType, CircuitScope
from app.core.result import NotFoundError, ForbiddenError
from app.core.security import encrypt_credential, mask_credential
from app.core.state_machine import ACCOUNT_STATE_MACHINE
from app.models.account import XianyuAccount, AccountCredential
from app.schemas.account import AccountCreate, AccountUpdate
from app.services.base import BaseService
from app.services.circuit_service import CircuitService


class AccountService(BaseService):
    """Manage Xianyu accounts: lifecycle, credentials, circuit control."""

    def __init__(self, db: AsyncSession, circuit: Optional[CircuitService] = None):
        super().__init__(db)
        self.circuit = circuit or CircuitService(db)

    # --- CRUD ---
    async def create(self, data: AccountCreate, actor_id: Optional[str] = None) -> XianyuAccount:
        acct = XianyuAccount(
            id=gen_ulid(),
            name=data.name,
            platform_user_id=data.platform_user_id,
            adapter_type=data.adapter_type,
            adapter_account_ref=data.adapter_account_ref,
            status=AccountStatus.DISABLED.value,
            automation_enabled=bool(data.automation_enabled),
            write_enabled=False,
            browser_profile_path=data.browser_profile_path,
        )
        self.db.add(acct)
        await self.db.flush()
        await self.audit(
            action="ACCOUNT_CREATE",
            actor_id=actor_id,
            resource_type="xianyu_accounts",
            resource_id=acct.id,
            input_data=data.model_dump(),
            result="SUCCESS",
        )
        return acct

    async def get(self, account_id: str) -> Optional[XianyuAccount]:
        stmt = select(XianyuAccount).where(XianyuAccount.id == account_id)
        res = await self.db.execute(stmt)
        return res.scalar_one_or_none()

    async def list(self, status: Optional[str] = None) -> list[XianyuAccount]:
        stmt = select(XianyuAccount)
        if status:
            stmt = stmt.where(XianyuAccount.status == status)
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def update(self, account_id: str, data: AccountUpdate, actor_id: Optional[str] = None) -> XianyuAccount:
        acct = await self.get(account_id)
        if acct is None:
            raise NotFoundError("account", account_id)
        changes = data.model_dump(exclude_unset=True)
        for field, value in changes.items():
            setattr(acct, field, value)
        await self.db.flush()
        await self.audit(
            action="ACCOUNT_UPDATE",
            actor_id=actor_id,
            resource_type="xianyu_accounts",
            resource_id=account_id,
            input_data=changes,
            result="SUCCESS",
        )
        return acct

    # --- State machine ---
    async def change_status(
        self, account_id: str, new_status: str, actor_id: Optional[str] = None, reason: Optional[str] = None
    ) -> XianyuAccount:
        acct = await self.get(account_id)
        if acct is None:
            raise NotFoundError("account", account_id)
        ACCOUNT_STATE_MACHINE.validate(acct.status, new_status)
        old = acct.status
        acct.status = new_status
        await self.db.flush()
        await self.audit(
            action="ACCOUNT_STATUS_CHANGE",
            actor_id=actor_id,
            resource_type="xianyu_accounts",
            resource_id=account_id,
            input_data={"from": old, "to": new_status, "reason": reason},
            result="SUCCESS",
        )
        return acct

    async def start(self, account_id: str, actor_id: Optional[str] = None) -> XianyuAccount:
        return await self.change_status(account_id, AccountStatus.STARTING.value, actor_id, "start")

    async def pause(self, account_id: str, actor_id: Optional[str] = None) -> XianyuAccount:
        return await self.change_status(account_id, AccountStatus.PAUSED.value, actor_id, "pause")

    # --- Write enable (blocked in AUTH_REQUIRED / RISK_BLOCKED) ---
    async def set_write_enabled(
        self, account_id: str, enabled: bool, actor_id: Optional[str] = None
    ) -> XianyuAccount:
        acct = await self.get(account_id)
        if acct is None:
            raise NotFoundError("account", account_id)
        if enabled and acct.status in (
            AccountStatus.AUTH_REQUIRED.value,
            AccountStatus.RISK_BLOCKED.value,
        ):
            raise ForbiddenError(f"Cannot enable writes while account is in state {acct.status}")
        acct.write_enabled = enabled
        await self.db.flush()
        await self.audit(
            action="ACCOUNT_SET_WRITE",
            actor_id=actor_id,
            resource_type="xianyu_accounts",
            resource_id=account_id,
            input_data={"write_enabled": enabled},
            result="SUCCESS",
        )
        return acct

    # --- Credentials (encrypted) ---
    async def import_cookie(
        self, account_id: str, cookie_value: str, actor_id: Optional[str] = None, expires_at: Optional[datetime] = None
    ) -> AccountCredential:
        acct = await self.get(account_id)
        if acct is None:
            raise NotFoundError("account", account_id)
        cred = AccountCredential(
            id=gen_ulid(),
            account_id=account_id,
            credential_type="COOKIE",
            encrypted_value=encrypt_credential(cookie_value),
            expires_at=expires_at,
            version=1,
        )
        self.db.add(cred)
        await self.db.flush()
        await self.audit(
            action="ACCOUNT_IMPORT_COOKIE",
            actor_id=actor_id,
            resource_type="xianyu_accounts",
            resource_id=account_id,
            input_data={"credential_type": "COOKIE", "masked": mask_credential(cookie_value)},
            result="SUCCESS",
        )
        return cred

    # --- Circuit breaker control (spec §9.10) ---
    async def open_circuit(
        self,
        account_id: str,
        capability: Optional[str] = None,
        reason: Optional[str] = None,
        actor_id: Optional[str] = None,
        evidence: Optional[dict] = None,
    ) -> object:
        return await self.circuit.open(
            CircuitScope.ACCOUNT.value, account_id, capability, reason, actor_id, evidence
        )

    async def close_circuit(
        self, account_id: str, capability: Optional[str] = None, actor_id: Optional[str] = None
    ) -> object:
        return await self.circuit.close(CircuitScope.ACCOUNT.value, account_id, capability, actor_id)

    async def circuit_is_open(self, account_id: str, capability: Optional[str] = None) -> bool:
        return await self.circuit.is_open(CircuitScope.ACCOUNT.value, account_id, capability)
