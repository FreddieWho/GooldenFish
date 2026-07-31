"""XACP Database Models.

Importing this package registers all ORM models on the shared Base.metadata.
"""

from app.models.user import User
from app.models.account import XianyuAccount, AccountCredential
from app.models.adapter import AdapterInstance
from app.models.event import RawPlatformEvent
from app.models.conversation import Conversation, Message
from app.models.item import Item, ItemOperation
from app.models.order import Order, OrderStateHistory, OrderOperation
from app.models.fulfillment import TestFulfillment
from app.models.policy import AutomationPolicy, AIDecision
from app.models.circuit import CircuitBreaker
from app.models.incident import Incident
from app.models.audit import AuditLog
from app.models.outbox import OutboxAction

# --- Agent Operations Plane (spec §11.18 - §11.28) ---
from app.models.agent import AgentRun, AgentStep
from app.models.tool import ToolRegistry, ToolInvocation
from app.models.approval import ApprovalRequest
from app.models.evidence import EvidenceBundle
from app.models.evaluation import EvaluationSuite, EvaluationRun
from app.models.shadow import ShadowAction
from app.models.autonomy import AutonomyGrant
from app.models.deployment import DeploymentCandidate
from app.models.reconciliation import ReconciliationException
from app.models.alert import AlertRecord
from app.models.fault import FaultInjection

__all__ = [
    "User",
    "XianyuAccount",
    "AccountCredential",
    "AdapterInstance",
    "RawPlatformEvent",
    "Conversation",
    "Message",
    "Item",
    "ItemOperation",
    "Order",
    "OrderStateHistory",
    "OrderOperation",
    "TestFulfillment",
    "AutomationPolicy",
    "AIDecision",
    "CircuitBreaker",
    "Incident",
    "AuditLog",
    "OutboxAction",
    "AgentRun",
    "AgentStep",
    "ToolRegistry",
    "ToolInvocation",
    "ApprovalRequest",
    "EvidenceBundle",
    "EvaluationSuite",
    "EvaluationRun",
    "ShadowAction",
    "AutonomyGrant",
    "DeploymentCandidate",
    "ReconciliationException",
    "AlertRecord",
    "FaultInjection",
]
