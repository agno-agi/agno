"""The checkpoint transfer protocol each provider implements, and the default exclusions."""

from typing import Any, Mapping, Protocol, Sequence, runtime_checkable

from agno.sandbox.base import SandboxHandle
from agno.sandbox.checkpoint import CheckpointRef, CheckpointStore

# Left out of every checkpoint: each harness's own sign-in, and the files a storing git credential helper
# writes when an image or an agent sets one up.
DEFAULT_NATIVE_EXCLUSIONS = (
    "native/codex/auth.json",
    "native/.claude/.credentials.json",
    "native/.git-credentials",
    "native/.config/git/credentials",
)


@runtime_checkable
class CheckpointTransfer(Protocol):
    """Moves checkpoints between a sandbox's roots and a store; only the transport is per provider.

    Capture returns a reference to the uploaded archive. Restore fills an empty, unused
    generation and returns the manifest state. The archive format, exclusions and store
    are shared through ``checkpoint``. To accept credential-scoped runs, acapture must declare
    the secrets keyword and check the archive before uploading it to the store.
    """

    store: CheckpointStore

    async def acapture(
        self,
        handle: SandboxHandle,
        *,
        state: Mapping[str, Any],
        exclude: Sequence[str] = DEFAULT_NATIVE_EXCLUSIONS,
        secrets: Sequence[str] = (),
    ) -> CheckpointRef: ...

    def capture(
        self,
        handle: SandboxHandle,
        *,
        state: Mapping[str, Any],
        exclude: Sequence[str] = DEFAULT_NATIVE_EXCLUSIONS,
        secrets: Sequence[str] = (),
    ) -> CheckpointRef: ...

    async def arestore(self, handle: SandboxHandle, reference: CheckpointRef) -> Mapping[str, Any]: ...

    def restore(self, handle: SandboxHandle, reference: CheckpointRef) -> Mapping[str, Any]: ...
