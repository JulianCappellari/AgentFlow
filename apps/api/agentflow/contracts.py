from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints


Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ModelTag = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+$", max_length=100)]
Path = Annotated[str, StringConstraints(pattern=r"^(?:[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)?$", max_length=160)]
NodeType = Literal["trigger", "llm", "transform", "condition", "http", "approval", "output"]
Status = Literal["queued", "running", "waiting_approval", "succeeded", "failed", "cancelled", "unknown"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Position(Contract):
    x: float = Field(ge=-10000, le=10000)
    y: float = Field(ge=-10000, le=10000)


class Node(Contract):
    id: Identifier
    type: NodeType
    label: Label
    position: Position
    config: dict[str, JsonValue] = Field(default_factory=dict)


class Edge(Contract):
    id: Identifier
    source: Identifier
    target: Identifier
    branch: Literal["true", "false"] | None = None


class Graph(Contract):
    nodes: list[Node] = Field(default_factory=list, max_length=30)
    edges: list[Edge] = Field(default_factory=list, max_length=120)


class EmptyConfig(Contract):
    pass


class LLMConfig(Contract):
    model: ModelTag
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    max_tokens: int = Field(default=192, ge=16, le=512, strict=True)
    timeout: int = Field(default=60, ge=5, le=120, strict=True)
    schema_: dict[str, JsonValue] = Field(alias="schema")


class TransformConfig(Contract):
    operation: Literal["select", "template"] = "template"
    path: Path = ""
    template: JsonValue = None


class ConditionConfig(Contract):
    path: Path = ""
    operator: Literal["equals", "not_equals", "contains", "exists"] = "equals"
    value: JsonValue = None


class ApprovalConfig(Contract):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)] = "Revisar el resultado."
    expires_minutes: int = Field(default=60, ge=1, le=1440, strict=True)


class HttpConfig(Contract):
    connector: Identifier
    credential_id: UUID | None = None


class OutputConfig(Contract):
    path: Path = ""


CONFIGS = {
    "trigger": EmptyConfig, "llm": LLMConfig, "transform": TransformConfig, "condition": ConditionConfig,
    "approval": ApprovalConfig, "http": HttpConfig, "output": OutputConfig,
}


class CreateWorkflow(Contract):
    name: Label
    description: Annotated[str, StringConstraints(max_length=300)] = ""
    template: Literal["blank", "support_demo", "support_ai"] = "blank"


class SaveDraft(Contract):
    revision: int = Field(ge=0, strict=True)
    name: Label
    description: Annotated[str, StringConstraints(max_length=300)] = ""
    graph: Graph


class Publish(Contract):
    revision: int = Field(ge=0, strict=True)


class RunInput(Contract):
    input: JsonValue
    idempotency_key: Identifier


class ReplayInput(Contract):
    idempotency_key: Identifier


class Decision(Contract):
    decision: Literal["approved", "rejected"]
    payload_hash: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class Reconciliation(Contract):
    outcome: Literal["delivered", "not_delivered"]


class Login(Contract):
    key: Annotated[str, StringConstraints(min_length=1, max_length=512)]


class CredentialInput(Contract):
    name: Label
    connector: Identifier
    token: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._~+/=-]{1,2048}$")]
