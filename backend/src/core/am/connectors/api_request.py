from pydantic import BaseModel
from pydantic_mongo.fields import PydanticObjectId


class AgentRule(BaseModel):
    subtext: str
    agent_laui: str


class ConnectorConnectRequest(BaseModel):
    operator_laui: PydanticObjectId
    content: dict
    team_laui: PydanticObjectId
    name: str | None = None
    frequency: str | None = None
    tags: list[str] | None = None  # user tags stamped on every card this connector syncs
    # After-sync agent routing: cards whose text contains a rule's subtext are handed to
    # that rule's agent (first match wins). Attached to the sync task as a post_action.
    agent_rules: list[AgentRule] | None = None
    agent_rule_mode: str = "per_email"  # "per_email" (thread per card) | "batched" (per rule)
    individual: bool = False
