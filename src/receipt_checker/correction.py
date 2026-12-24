"""The one retry message. It is built from failed checks only, never from labels."""

from .checks import CheckResult

_TEMPLATE = """Some numbers in your answer do not add up:
{failures}

Look at the photo again and re-read these numbers. One or more may be misread, or a line may be missing or repeated. Do not change a number just to make the sums work: if the receipt really prints these values, keep them. Return the complete answer again in the same format."""


def retry_message(results: list[CheckResult]) -> str | None:
    """Return the message for a retry, or None when no check failed."""
    failures = [f"- {result.message}" for result in results if not result.passed]
    return _TEMPLATE.format(failures="\n".join(failures)) if failures else None
