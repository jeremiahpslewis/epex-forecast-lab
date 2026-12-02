"""Remove credentials from text before it is logged.

The ENTSO-E API takes its key as the query parameter securityToken, and the entsoe-py / requests exceptions quote the
request URL, so a failed request would otherwise write the key into the log.
"""
import re

_SECRET = re.compile(r"(securityToken|token|api[_-]?key|apikey)=[^&\s\"'<>]+", re.IGNORECASE)


def redact(text: object) -> str:
    """the text with every securityToken=... (and token=, api_key=) value replaced by ***"""
    return _SECRET.sub(lambda m: f"{m.group(1)}=***", str(text))


def describe_exception(e: BaseException) -> str:
    """exception class and redacted message, for log lines"""
    return f"{type(e).__name__}: {redact(e)}"
