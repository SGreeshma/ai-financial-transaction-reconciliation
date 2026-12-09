"""Request bodies. Unknown fields are rejected, so a client cannot smuggle e.g. units into a correction."""
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Strict):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


class ProposalAction(Strict):
    action: str
    reason: str | None = None
    proposed_transaction_type: str | None = None
    proposed_unit_price: str | None = None  # decimal as string; never a float
    proposed_units: str | None = None  # positive decimal string; sign follows the booking


class BulkAction(Strict):
    ids: list[int]
    action: str
    reason: str | None = None


class Decision(Strict):
    action: str
    comment: str | None = None


class OffsetRequest(Strict):
    group_key: str
    amount: str | None = None
    reason: str
    evidence: str
    transaction_ids: list[str]


class ChecklistUpdate(Strict):
    comment: str
    evidence: str | None = None
    complete: bool = False


class GenerateImport(Strict):
    batch_id: int | None = None
    account_id: int | None = None


class Scope(Strict):
    household_id: int | None = None
    person_id: int | None = None
    account_id: int | None = None
    security_id: int | None = None


class RunScope(Scope):
    batch_id: int | None = None
    source: str = "BOTH"


class Investigate(Strict):
    question: str | None = Field(default=None, max_length=500)


class AiQuery(Strict):
    batch_id: int
    question: str = Field(max_length=500)


class CostInput(Strict):
    monthly_transactions: int
    percent_to_ai: str
    input_tokens: int
    output_tokens: int
    guardrails: bool = True
    rows_per_batch: int = 100
    model_id: str = ""
    region: str = ""


