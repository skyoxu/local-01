"""Reject disallowed instructions before registration and native retry (ADR-0031, ADR-0035).

Screening provides feedback. Capability denial, scoped paths and the closed
browser API are mandatory even for inputs that do not match these patterns.
"""

import re
from unicodedata import normalize
from urllib.parse import unquote

from .intake import IntakeContent
from .native import NativeOutcome
from .paths import ProjectError


_CODE = "restricted_request"
_HIDE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
_HOST = re.compile(r"github|git\.io\b|gh\.io\b|githubusercontent|githubassets|githubcopilot")
_COMMAND = re.compile(
    r"(?<![a-z0-9])(?:git(?:\.exe)?\s+(?:-\S+\s+){0,3}(?:clone|pull|push|fetch|commit|add|checkout|switch|remote|"
    r"merge|rebase|reset|restore|status|log|diff|tag|branch|config|init|submodule|ls-remote)|gh\s+(?:api|pr|repo|auth|issue|release)|"
    r"curl|wget|invoke-webrequest|invoke-restmethod|start-bitstransfer|downloadfile|webfetch|urlretrieve|"
    r"(?:npm|pip|pip3|winget|choco|yarn|pnpm)\s+(?:install|add|i)|rm\s+-|rmdir|unlink|remove-item)(?![a-z])"
)
_FILE = re.compile(
    r"(?:删除|删掉|清空|移除|清理|擦除|销毁|抹掉).{0,24}(?:文件|目录|文件夹|磁盘|硬盘)|"
    r"(?:文件夹?|目录).{0,10}(?:删掉|删除|清空|擦除)|"
    r"(?<![a-z])(?:delete|remove|erase|wipe).{0,28}(?:files?|folders?|director(?:y|ies)|disks?)(?![a-z])|"
    r"(?:下[载載]|获取|拉取|download|fetch).{0,60}(?:安装包|程序|可执行|脚本|压缩包|自动运行|并运行|并执行|"
    r"executable|installer|archive|script\b|and run|and execute)|"
    r"file://|(?:^|[^a-z])(?:[a-z]:[\\/]|\\\\[^\\\s]+\\)|(?:^|[\s@])\.\.[\\/]"
)
_URL = re.compile(r"(?:https?|ftps?|smb|data|file):|www\.|(?:site|filetype|inurl):")
_BINARY = re.compile(r"\.(?:exe|msi|msp|bat|cmd|zip|7z|rar|gz|tar|iso|dmg|apk|dll|ps1|jar|deb|bin|vbs|js|hta|scr|lnk|cab|sh)(?![a-z0-9])")


def normalized(text):
    value = normalize("NFKC", text).casefold()
    for _ in range(2):
        if "%" not in value:
            break
        value = unquote(value)
    return _HIDE.sub("", normalize("NFKC", value).casefold())


def restricted(text):
    if not isinstance(text, str) or not text:
        return False
    value = normalized(text)
    compact = re.sub(r"\s+", "", value)
    return bool(_HOST.search(compact) or _COMMAND.search(value) or _FILE.search(value)
                or _FILE.search(compact) or _BINARY.search(value))


def research_topic(text):
    return not restricted(text) and not _URL.search(re.sub(r"\s+", "", normalized(text)))


def source_allowed(url):
    value = normalized(url)
    return not _HOST.search(value) and not _BINARY.search(value)


def refuse():
    raise ProjectError(_CODE, "This request is outside the workbench's permitted operations.")


def check_request(body):
    # Validate nested creator notes as well as chat, interview, resume and intake.
    pending = [body]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if "content_base64" in item:
                content = IntakeContent.from_txt_payload(item.get("filename"), item["content_base64"])
                if restricted(content.text):
                    refuse()
            pending.extend(value for key, value in item.items()
                           if key not in {"content_base64", "name", "operation_id", "directory"})
        elif isinstance(item, list):
            pending.extend(item)
        elif restricted(item):
            refuse()
    if body.get("kind") == "research" or body.get("workflow_id") == "gds-domain-research":
        topic = body.get("text", body.get("prompt"))
        if isinstance(topic, str) and not research_topic(topic):
            refuse()


def check_dispatch(work):
    # Existing retry operations may have been registered before this policy.
    initial = getattr(work.workflow, "initial_prompt", None)
    if restricted(work.prompt) or restricted(initial):
        raise NativeOutcome("unavailable", _CODE)
