from typing import Callable

from agno.exceptions import ModelProviderError
from agno.utils.log import log_error, log_warning


def backoff_delay(attempt: int, delay_between_retries: float, exponential_backoff: bool = False) -> float:
    if exponential_backoff:
        return delay_between_retries * (2**attempt)
    return delay_between_retries


def next_retry_delay(
    error: ModelProviderError,
    attempt: int,
    retries: int,
    delay: float,
    is_retryable: Callable[[ModelProviderError], bool] = ModelProviderError.is_retryable,
    context: str = "",
) -> float:
    """Seconds to wait before retrying a failed model call.

    Raises the classified error when it is not retryable or no attempts remain. The retry policy for
    chat and decision models lives here; the callers own the loop and the sleep.
    """
    classified = ModelProviderError.classify(error)
    if not is_retryable(classified):
        log_error(f"Non-retryable model provider error: {error}")
    elif attempt >= retries:
        if retries > 0:
            log_error(f"Model provider error after {retries + 1} attempts: {error}")
    else:
        log_warning(
            f"Model provider error{context} (attempt {attempt + 1}/{retries + 1}): {classified}. Retrying in {delay}s..."
        )
        return delay
    if classified is error:
        raise error
    raise classified from error
