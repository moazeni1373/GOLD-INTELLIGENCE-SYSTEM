from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional, Tuple
from uuid import uuid4

from gis.agents.contracts import AgentMessage, MessageType, OutputStatus
from gis.agents.registry import get_agent
from gis.agents.runtime import AgentExecutionResult, AgentRuntime


@dataclass(frozen=True)
class TeamDiscussionResult:
    conversation_id: str
    deliveries: Tuple[AgentExecutionResult, ...]

    @property
    def successful_count(self) -> int:
        return sum(
            result.status != OutputStatus.FAILED
            for result in self.deliveries
        )

    @property
    def failed_count(self) -> int:
        return sum(
            result.status == OutputStatus.FAILED
            for result in self.deliveries
        )


class AgentDispatcher:
    """Routes direct messages and team discussions to registered agents."""

    def __init__(self, runtime: AgentRuntime) -> None:
        self._runtime = runtime

    @staticmethod
    def _validate_sender(sender_id: str) -> None:
        if sender_id == "user":
            return
        get_agent(sender_id)

    @staticmethod
    def _build_message(
        sender_id: str,
        recipient_id: str,
        content: str,
        message_type: MessageType,
        conversation_id: str,
        correlation_id: str,
    ) -> AgentMessage:
        return AgentMessage(
            message_id=str(uuid4()),
            conversation_id=conversation_id,
            sender_id=sender_id,
            recipient_id=recipient_id,
            message_type=message_type,
            content=content,
            created_at=datetime.now(timezone.utc),
            correlation_id=correlation_id,
        )

    def dispatch_direct(
        self,
        sender_id: str,
        recipient_id: str,
        content: str,
        conversation_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> AgentExecutionResult:
        self._validate_sender(sender_id)
        get_agent(recipient_id)

        if not content or not content.strip():
            raise ValueError("Message content cannot be empty.")

        conversation_id = conversation_id or str(uuid4())
        correlation_id = correlation_id or str(uuid4())

        message_type = (
            MessageType.USER_REQUEST
            if sender_id == "user"
            else MessageType.AGENT_REQUEST
        )

        message = self._build_message(
            sender_id=sender_id,
            recipient_id=recipient_id,
            content=content,
            message_type=message_type,
            conversation_id=conversation_id,
            correlation_id=correlation_id,
        )

        return self._runtime.execute(recipient_id, message)

    def broadcast(
        self,
        sender_id: str,
        recipient_ids: Iterable[str],
        content: str,
        conversation_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> TeamDiscussionResult:
        self._validate_sender(sender_id)
        recipients = tuple(recipient_ids)

        if not recipients:
            raise ValueError("At least one recipient is required.")

        if len(recipients) != len(set(recipients)):
            raise ValueError("Duplicate recipients are not allowed.")

        if sender_id in recipients:
            raise ValueError("Sender cannot be included as a recipient.")

        if not content or not content.strip():
            raise ValueError("Message content cannot be empty.")

        for recipient_id in recipients:
            get_agent(recipient_id)

        conversation_id = conversation_id or str(uuid4())
        correlation_id = correlation_id or str(uuid4())
        deliveries = []

        for recipient_id in recipients:
            message = self._build_message(
                sender_id=sender_id,
                recipient_id=recipient_id,
                content=content,
                message_type=MessageType.TEAM_DISCUSSION,
                conversation_id=conversation_id,
                correlation_id=correlation_id,
            )
            deliveries.append(
                self._runtime.execute(recipient_id, message)
            )

        return TeamDiscussionResult(
            conversation_id=conversation_id,
            deliveries=tuple(deliveries),
        )
