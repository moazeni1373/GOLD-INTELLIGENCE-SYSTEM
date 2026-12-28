from dataclasses import dataclass
from datetime import datetime, timezone
from threading import RLock
from time import perf_counter
from typing import Callable, Dict, Optional
from uuid import uuid4

from gis.agents.contracts import AgentAnalysisOutput, AgentMessage, OutputStatus
from gis.agents.identity import AgentIdentity
from gis.agents.registry import get_agent
from gis.services.data_access import DataAccessService
from gis.services.data_access.contracts import (
    CandleData,
    EvidenceData,
    PriceObservationData,
)


class ScopedAgentDataAccess:
    """Data access facade permanently scoped to one agent identity."""

    __slots__ = ("__agent_id", "__service")

    def __init__(
        self,
        agent_id: str,
        service: DataAccessService,
    ) -> None:
        get_agent(agent_id)
        self.__agent_id = agent_id
        self.__service = service

    def get_candles(
        self,
        instrument_symbol: str,
        timeframe: str,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        as_of: datetime | None = None,
        price_type: str = "LAST",
        limit: int = 500,
    ) -> tuple[CandleData, ...]:
        return self.__service.get_candles(
            agent_id=self.__agent_id,
            instrument_symbol=instrument_symbol,
            timeframe=timeframe,
            start_time=start_time,
            end_time=end_time,
            as_of=as_of,
            price_type=price_type,
            limit=limit,
        )

    def get_algospecial_staging_candles(
        self,
        instrument_symbol: str = "XAUUSD",
        timeframe: str = "M1",
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 1000,
    ):
        """Read quarantined historical data under the agent's access policy."""
        return self.__service.get_algospecial_staging_candles(
            agent_id=self.__agent_id,
            instrument_symbol=instrument_symbol,
            timeframe=timeframe,
            start_time=start_time,
            end_time=end_time,
            limit=limit,
        )

    def get_price_observations(
        self,
        *,
        instrument_symbol: str | None = None,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        as_of: datetime | None = None,
        limit: int = 100,
    ) -> tuple[PriceObservationData, ...]:
        return self.__service.get_price_observations(
            agent_id=self.__agent_id,
            instrument_symbol=instrument_symbol,
            start_time=start_time,
            end_time=end_time,
            as_of=as_of,
            limit=limit,
        )

    def get_evidence(
        self,
        *,
        as_of: datetime | None = None,
        limit: int = 100,
    ) -> tuple[EvidenceData, ...]:
        return self.__service.get_evidence(
            agent_id=self.__agent_id,
            as_of=as_of,
            limit=limit,
        )


@dataclass(frozen=True)
class AgentContext:
    identity: AgentIdentity
    message: AgentMessage
    run_id: str
    requested_at: datetime
    data_access: ScopedAgentDataAccess


AgentHandler = Callable[[AgentContext], AgentAnalysisOutput]


@dataclass(frozen=True)
class AgentExecutionResult:
    run_id: str
    agent_id: str
    status: OutputStatus
    output: Optional[AgentAnalysisOutput]
    error: Optional[str]
    started_at: datetime
    completed_at: datetime
    duration_ms: float


class AgentRuntime:
    """Thread-safe handler registry and synchronous execution runtime."""

    def __init__(
        self,
        data_access_service: DataAccessService | None = None,
    ) -> None:
        self._handlers: Dict[str, AgentHandler] = {}
        self._lock = RLock()
        self._data_access_service = (
            data_access_service or DataAccessService()
        )

    def register_handler(self, agent_id: str, handler: AgentHandler) -> None:
        get_agent(agent_id)

        if not callable(handler):
            raise TypeError("Agent handler must be callable.")

        with self._lock:
            if agent_id in self._handlers:
                raise ValueError(
                    f"A handler is already registered for: {agent_id}"
                )
            self._handlers[agent_id] = handler

    def _get_handler(self, agent_id: str) -> Optional[AgentHandler]:
        with self._lock:
            return self._handlers.get(agent_id)

    def execute(
        self,
        agent_id: str,
        message: AgentMessage,
    ) -> AgentExecutionResult:
        identity = get_agent(agent_id)

        if message.recipient_id is not None and message.recipient_id != agent_id:
            raise ValueError(
                f"Message recipient '{message.recipient_id}' does not match "
                f"target agent '{agent_id}'."
            )

        run_id = str(uuid4())
        started_at = datetime.now(timezone.utc)
        timer_start = perf_counter()

        def build_result(
            status: OutputStatus,
            output: Optional[AgentAnalysisOutput] = None,
            error: Optional[str] = None,
        ) -> AgentExecutionResult:
            completed_at = datetime.now(timezone.utc)
            return AgentExecutionResult(
                run_id=run_id,
                agent_id=agent_id,
                status=status,
                output=output,
                error=error,
                started_at=started_at,
                completed_at=completed_at,
                duration_ms=(perf_counter() - timer_start) * 1000,
            )

        handler = self._get_handler(agent_id)

        if handler is None:
            return build_result(
                status=OutputStatus.FAILED,
                error=f"No handler registered for agent: {agent_id}",
            )

        context = AgentContext(
            identity=identity,
            message=message,
            run_id=run_id,
            requested_at=started_at,
            data_access=ScopedAgentDataAccess(
                agent_id=agent_id,
                service=self._data_access_service,
            ),
        )

        try:
            output = handler(context)

            if not isinstance(output, AgentAnalysisOutput):
                raise TypeError(
                    "Agent handler must return an AgentAnalysisOutput instance."
                )

            if output.run_id != run_id or output.agent_id != agent_id:
                raise ValueError(
                    "Agent output run_id and agent_id must match "
                    "the current execution."
                )

            return build_result(status=output.status, output=output)

        except Exception as exc:
            return build_result(
                status=OutputStatus.FAILED,
                error=f"{type(exc).__name__}: {exc}",
            )
