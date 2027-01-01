"""Local file transcription using FunASR with SenseVoiceSmall and FSMN-VAD."""

import asyncio
from pathlib import Path
from threading import Lock
from typing import Any, List, Optional

from agno.tools import Toolkit
from agno.utils.log import log_error, log_info

_AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac", ".mp4", ".webm"}


def _is_audio_file(name: str, resolved: Path) -> bool:
    return Path(name).suffix.lower() in _AUDIO_EXTENSIONS and resolved.suffix.lower() in _AUDIO_EXTENSIONS


class FunASRTools(Toolkit):
    """Transcribe local recordings on CPU or CUDA.

    Install compatible torch and torchaudio builds, then install funasr.
    The first transcription downloads the recognizer and VAD weights unless cached.
    The default recognizer supports Chinese, Cantonese, English, Japanese and Korean.
    """

    def __init__(
        self,
        base_dir: Optional[Path] = None,
        model: str = "iic/SenseVoiceSmall",
        device: str = "cpu",
        language: str = "auto",
        use_itn: bool = True,
        enable_read_files_in_base_dir: bool = True,
        restrict_to_base_dir: bool = True,
        **kwargs,
    ):
        self.base_dir: Path = (base_dir or Path.cwd()).resolve()
        self.restrict_to_base_dir = restrict_to_base_dir
        self.model_id: str = model
        self.device: str = device
        self.language: str = language
        self.use_itn: bool = use_itn
        self._model: Optional[Any] = None

        # The cached recognizer mutates its inference state during generate().
        self._inference_lock = Lock()

        tools: List[Any] = [self.transcribe]
        async_tools: List[Any] = [(self.atranscribe, "transcribe")]
        if enable_read_files_in_base_dir:
            tools.append(self.read_files)
            async_tools.append((self.aread_files, "read_files"))
        super().__init__(name="funasr", tools=tools, async_tools=async_tools, **kwargs)

    def _get_model(self) -> Any:
        if self._model is None:
            from funasr import AutoModel

            log_info(f"Loading FunASR model '{self.model_id}' on {self.device}")
            self._model = AutoModel(
                model=self.model_id,
                vad_model="fsmn-vad",
                vad_kwargs={"max_single_segment_time": 30000},
                device=self.device,
                disable_update=True,
            )
        return self._model

    def transcribe(self, file_name: str) -> str:
        """Transcribe a local audio file to text using FunASR.

        Args:
            file_name (str): The name of the audio file (within the base directory) to transcribe.

        Returns:
            str: The transcribed text, or an error message if transcription fails.
        """
        try:
            safe, file_path = self._check_path(file_name, self.base_dir, self.restrict_to_base_dir)
            if not safe:
                return "Error: Path is outside the allowed base directory"
            if not file_path.is_file():
                return "Error: File not found"

            if not _is_audio_file(file_name, file_path):
                return "Error: Unsupported audio file type"

            from funasr.utils.postprocess_utils import rich_transcription_postprocess

            with self._inference_lock:
                result = self._get_model().generate(
                    input=str(file_path),
                    cache={},
                    language=self.language,
                    use_itn=self.use_itn,
                )
            text = result[0].get("text", "") if result else ""
            return rich_transcription_postprocess(text).strip() if text else ""
        except ModuleNotFoundError as e:
            log_error(f"Missing transcription dependency: {e}")
            if e.name == "funasr":
                return "FunASR is not installed. Install torch and torchaudio, then run pip install funasr."
            return "Error: Could not transcribe the recording. Check the local logs."
        except Exception as e:
            log_error(f"Failed to transcribe {file_name}: {e}")
            return "Error: Could not transcribe the recording. Check the local logs."

    async def atranscribe(self, file_name: str) -> str:
        """Transcribe a local audio file without blocking the event loop.

        Args:
            file_name (str): Name of the recording within the base directory.
        """
        return await asyncio.to_thread(self.transcribe, file_name)

    def read_files(self) -> str:
        """List the audio files available in the base directory, one per line."""
        try:
            files = []
            for path in self.base_dir.iterdir():
                if path.suffix.lower() not in _AUDIO_EXTENSIONS:
                    continue
                safe, resolved = self._check_path(path.name, self.base_dir, self.restrict_to_base_dir)
                if safe and _is_audio_file(path.name, resolved) and resolved.is_file():
                    files.append(path.name)
            return "\n".join(sorted(files)) if files else "No audio files found"
        except OSError as e:
            log_error(f"Failed to list files in {self.base_dir}: {e}")
            return "Error: Could not list audio files."

    async def aread_files(self) -> str:
        """List audio files in the base directory without blocking the event loop."""
        return await asyncio.to_thread(self.read_files)
