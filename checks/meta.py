"""Pinned versions. The checker never silently drifts to a newer spec."""

CHECKER_NAME = "AgentShopping Checks"
CHECKER_VERSION = "0.1.0"

SPEC_NAME = "AgentReady"
SPEC_VERSION = "v2.0.1"
SPEC_COMMIT = "db79f1079afe1057380b1ab1cbb8409cdb158f3b"
SPEC_CANONICAL = "https://agentready.org"

# Exit codes per the agreed CI contract.
EXIT_ALL_PASS = 0
EXIT_CONFIRMED_FAILURE = 1
EXIT_INCOMPLETE = 2

DEFAULT_TIMEOUT_SECONDS = 15
