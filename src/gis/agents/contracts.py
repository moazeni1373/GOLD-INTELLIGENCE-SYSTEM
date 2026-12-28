from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional, Tuple


class MessageType(str, Enum):
    USER_REQUEST = "USER_REQUEST"
    AGENT_REQUEST = "AGENT_REQUEST"
    AGENT_RESPONSE = "AGENT_RESPONSE"
    TEAM_DISCUSSION = "TEAM_DISCUSSION"
    CIO_DECISION = "CIO_DECISION"


class OutputStatus(str, Enum):
    COMPLETED = "COMPLETED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


@dataclass(frozen=True)
class AgentMessage:
    message_id: str
    conversation_id: str
    sender_id: str
    recipient_id: Optional[str]
    message_type: MessageType
    content: str
    created_at: datetime
    correlation_id: Optional[str] = None

    def __post_init__(self):
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("AgentMessage.created_at must be timezone-aware.")
        if not self.message_id or not self.conversation_id or not self.sender_id:
            raise ValueError("Message identifiers and sender_id are required.")
        if not self.content.strip():
            raise ValueError("Message content cannot be empty.")


@dataclass(frozen=True)
class EvidenceReference:
    evidence_id: str
    source_id: str
    observed_at: Optional[datetime]
    description: str

    def __post_init__(self):
        if self.observed_at is not None:
            if self.observed_at.tzinfo is None or self.observed_at.utcoffset() is None:
                raise ValueError("Evidence timestamps must be timezone-aware.")


@dataclass(frozen=True)
class AgentAnalysisOutput:
    run_id: str
    agent_id: str
    status: OutputStatus
    summary: str
    findings: Tuple[str, ...]
    evidence: Tuple[EvidenceReference, ...]
    limitations: Tuple[str, ...]
    confidence: Optional[float]
    created_at: datetime

    def __post_init__(self):
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Output timestamp must be timezone-aware.")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Confidence must be between 0.0 and 1.0.")
