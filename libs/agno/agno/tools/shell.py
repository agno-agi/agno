from pathlib import Path
from typing import List, Optional, Union

from agno.tools import Toolkit
from agno.utils.log import log_debug, log_info, log_warning
from agno.utils.shell import decode_subprocess_output


class ShellTools(Toolkit):
    def __init__(
        self,
        base_dir: Optional[Union[Path, str]] = None,
        enable_run_shell_command: bool = True,
        all: bool = False,
        **kwargs,
    ):
        """Initialize ShellTools.

        .. warning::
            ``run_shell_command`` runs an arbitrary command on the host OS with no
            sandboxing — an RCE sink if the agent is prompt-injected. To require
            human approval before any command executes, gate the tool through the
            toolkit's confirmation mechanism::

                ShellTools(requires_confirmation_tools=["run_shell_command"])
        """
        self.base_dir: Optional[Path] = None
        if base_dir is not None:
            self.base_dir = Path(base_dir) if isinstance(base_dir, str) else base_dir

        tools = []
        if all or enable_run_shell_command:
            tools.append(self.run_shell_command)

        super().__init__(name="shell_tools", tools=tools, **kwargs)

    def run_shell_command(self, args: List[str], tail: int = 100) -> str:
        """Runs a shell command and returns the output or error.

        .. warning::
            The command is executed directly on the host OS. Gate this tool with
            ``requires_confirmation_tools=["run_shell_command"]`` to require human
            approval and avoid arbitrary code execution.

        Args:
            args (List[str]): The command to run as a list of strings.
            tail (int): The number of lines to return from the output.

        Returns:
            str: The output of the command.
        """
        import subprocess

        try:
            log_info(f"Running shell command: {args}")
            result = subprocess.run(
                args,
                capture_output=True,
                cwd=str(self.base_dir) if self.base_dir else None,
            )
            log_debug(f"Result: {result}")
            log_debug(f"Return code: {result.returncode}")
            stdout = decode_subprocess_output(result.stdout)
            stderr = decode_subprocess_output(result.stderr)
            if result.returncode != 0:
                return f"Error: {stderr}"
            # tail=0 asks for no lines; [-0:] would return the whole output.
            return "\n".join(stdout.split("\n")[-tail:]) if tail > 0 else ""
        except Exception as e:
            log_warning(f"Failed to run shell command: {str(e)}")
            return f"Error: {e}"
