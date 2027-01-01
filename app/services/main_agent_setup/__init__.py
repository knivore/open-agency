"""Main-agent setup package.

The package root is the stable import surface for scripts and startup code;
the concrete implementation lives in `service.py` so setup internals can stay
grouped without leaking the file layout to callers.
"""

from .service import (
    DEFAULT_MAIN_AGENT_NAME,
    MainAgentModelProfileRequiredError,
    MainAgentSetupConfig,
    MainAgentSetupError,
    MainAgentSetupInvalidError,
    MainAgentSetupRequiredError,
    MainAgentSetupService,
)

__all__ = [
    "DEFAULT_MAIN_AGENT_NAME",
    "MainAgentModelProfileRequiredError",
    "MainAgentSetupConfig",
    "MainAgentSetupError",
    "MainAgentSetupInvalidError",
    "MainAgentSetupRequiredError",
    "MainAgentSetupService",
]
