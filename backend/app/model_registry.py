"""Imports every module's models so ``Base.metadata`` knows all tables.

Used by Alembic (alembic/env.py) to compare models with the database. Add a line here
whenever a new module gets a models.py.
"""

from app.core import audit as audit_models
from app.core import heartbeat as heartbeat_models
from app.core import outbox as outbox_models
from app.core.models import Base
from app.modules.accounts import models as accounts_models
from app.modules.activities import models as activities_models
from app.modules.agents import models as agents_models
from app.modules.approvals import models as approvals_models
from app.modules.assistant import models as assistant_models
from app.modules.assistant import staff_models as staff_assistant_models
from app.modules.branding import models as branding_models
from app.modules.buyer_memory import models as buyer_memory_models
from app.modules.call_notes import models as call_notes_models
from app.modules.calls import models as calls_models
from app.modules.catalog import models as catalog_models
from app.modules.communications import models as communications_models
from app.modules.contacts import models as contacts_models
from app.modules.contracts import models as contracts_models
from app.modules.custom_agents import models as custom_agents_models
from app.modules.deal_desk import models as deal_desk_models
from app.modules.deal_risk import models as deal_risk_models
from app.modules.documents import models as documents_models
from app.modules.identity import models as identity_models
from app.modules.invoices import models as invoices_models
from app.modules.knowledge import models as knowledge_models
from app.modules.leads import models as leads_models
from app.modules.marketing import message_models as marketing_message_models
from app.modules.marketing import models as marketing_models
from app.modules.notifications import models as notifications_models
from app.modules.orders import models as orders_models
from app.modules.payment_links import models as payment_links_models
from app.modules.photo_enhancer import models as photo_enhancer_models
from app.modules.proposal_decks import models as proposal_decks_models
from app.modules.public_chat import models as public_chat_models
from app.modules.qualifier import models as qualifier_models
from app.modules.quotes import models as quotes_models
from app.modules.research_batches import models as research_batches_models
from app.modules.sales import models as sales_models
from app.modules.saved_filters import models as saved_filters_models
from app.modules.support import models as support_models
from app.modules.units import models as units_models
from app.modules.video_brief import models as video_brief_models
from app.modules.webcheck import models as webcheck_models
from app.modules.workflows import models as workflows_models

__all__ = [
    "Base",
    "accounts_models",
    "agents_models",
    "activities_models",
    "assistant_models",
    "audit_models",
    "heartbeat_models",
    "catalog_models",
    "approvals_models",
    "buyer_memory_models",
    "branding_models",
    "calls_models",
    "communications_models",
    "contacts_models",
    "contracts_models",
    "documents_models",
    "identity_models",
    "invoices_models",
    "knowledge_models",
    "leads_models",
    "notifications_models",
    "orders_models",
    "payment_links_models",
    "photo_enhancer_models",
    "outbox_models",
    "public_chat_models",
    "qualifier_models",
    "quotes_models",
    "sales_models",
    "staff_assistant_models",
    "support_models",
    "units_models",
    "webcheck_models",
    "deal_desk_models",
    "deal_risk_models",
    "custom_agents_models",
    "call_notes_models",
    "marketing_models",
    "marketing_message_models",
    "saved_filters_models",
    "research_batches_models",
    "proposal_decks_models",
    "video_brief_models",
    "workflows_models",
]

metadata = Base.metadata
