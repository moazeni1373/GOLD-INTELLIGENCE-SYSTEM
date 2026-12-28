from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class AgentIdentity:
    agent_id: str
    display_name: str
    title: str
    department: str
    mission: str
    specialties: Tuple[str, ...]
    responsibilities: Tuple[str, ...]
    personality: Tuple[str, ...]
    communication_style: Tuple[str, ...]
    permitted_data_access: Tuple[str, ...]
    avatar_path: str
    reports_to: str = "ebi_shahin"

    def __post_init__(self):
        if not self.agent_id or not self.display_name or not self.title:
            raise ValueError("Agent identity fields cannot be empty.")
        if not self.specialties or not self.responsibilities:
            raise ValueError("Agent specialties and responsibilities are required.")
        if self.avatar_path.startswith("/") or ".." in self.avatar_path:
            raise ValueError("Avatar path must be a safe project-relative path.")
