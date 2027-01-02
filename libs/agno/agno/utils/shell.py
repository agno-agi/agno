import codecs
import locale
from typing import List

from agno.utils.log import log_debug, log_info, log_warning


def _encoding_can_never_fail(encoding: str) -> bool:
    """Return True when every byte decodes under `encoding` (e.g. latin-1).

    A total single-byte codec can never raise, so falling back to it would
    silently reinterpret stray bytes as characters instead of keeping the
    U+FFFD replacement text. Such encodings are skipped as a fallback.
    """
    try:
        # Positional errors arg: C codecs (e.g. ascii_decode) take no keywords.
        codecs.lookup(encoding).decode(bytes(range(256)), "strict")
    except (UnicodeDecodeError, LookupError, TypeError):
        return False
    return True


def _encoding_is_multibyte(encoding: str) -> bool:
    """Return True when `encoding` reads some characters from byte pairs.

    A multi-byte encoding (cp936, shift_jis, ...) buffers a lone lead byte
    instead of decoding it, while a single-byte encoding (cp1252) decodes
    or rejects every byte on its own. Strict success under a multi-byte
    encoding is therefore strong evidence the child really emitted it,
    where a single-byte encoding accepts almost any byte string.
    """
    try:
        decoder = codecs.getincrementaldecoder(encoding)()
        return decoder.decode(bytes([0x81])) == ""
    except (UnicodeDecodeError, LookupError, TypeError):
        return False


def decode_subprocess_output(data: bytes) -> str:
    """Decode subprocess output to text without ever raising.

    Tries UTF-8 first (what most tools print). If that fails, decodes as
    UTF-8 with replacement characters: when the result still contains valid
    non-ASCII characters, the output is mostly UTF-8 with a few bad bytes,
    so those characters are kept instead of rereading the whole stream as
    the locale encoding (which would mangle them). The locale encoding
    (e.g. cp1252 on Windows, where a child may emit locale-encoded bytes)
    is used when nothing decoded cleanly as UTF-8, and also when the UTF-8
    reading lost more characters to replacement than it recovered and a
    multi-byte locale encoding reads the bytes without loss: cp936 bytes
    for two characters can straddle a valid UTF-8 pair, and that one
    surviving character must not block the lossless locale reading. A
    never-fails encoding such as latin-1 is skipped as a fallback, so
    stray bytes keep their U+FFFD replacement instead of becoming latin-1
    characters.

    Line endings are normalized to "\\n" (universal-newline conversion),
    matching the previous `text=True` behaviour of the replaced
    `subprocess.run` calls.

    :param data: Raw bytes captured from a subprocess stream.
    :return: Decoded text.
    """
    if not data:
        return ""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("utf-8", errors="replace")
        valid_non_ascii = sum(1 for ch in text if ord(ch) > 127 and ch != "\ufffd")
        encoding = locale.getpreferredencoding(False)
        # Prefer the locale reading when UTF-8 recovered nothing, or when it
        # replaced more characters than it recovered and the locale is a
        # multi-byte encoding whose strict success is meaningful evidence.
        if valid_non_ascii == 0 or (text.count("\ufffd") > valid_non_ascii and _encoding_is_multibyte(encoding)):
            if not _encoding_can_never_fail(encoding):
                try:
                    text = data.decode(encoding)
                except (UnicodeDecodeError, LookupError):
                    pass
    return text.replace("\r\n", "\n").replace("\r", "\n")


def run_shell_command(args: List[str], tail: int = 100) -> str:
    log_info(f"Running shell command: {args}")

    import subprocess

    try:
        result = subprocess.run(args, capture_output=True)
        log_debug(f"Result: {result}")
        log_debug(f"Return code: {result.returncode}")
        if result.returncode != 0:
            return f"Error: {decode_subprocess_output(result.stderr)}"

        # return only the last n lines of the output; tail=0 returns nothing
        # ([-0:] would return the whole output).
        stdout = decode_subprocess_output(result.stdout)
        return "\n".join(stdout.split("\n")[-tail:]) if tail > 0 else ""
    except Exception as e:
        log_warning(f"Failed to run shell command: {str(e)}")
        return f"Error: {e}"
