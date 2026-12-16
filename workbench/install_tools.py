"""Windows desktop provisioning only (ADR-0031, ADR-0034/35). No service or browser route."""

from contextlib import ExitStack
from hashlib import file_digest
from http.client import HTTPException
import os
from pathlib import Path
import shutil
import stat
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile

from .gds_registry import GDSRegistry, PACKAGE_ROOT
from .opencode_native import _SHARED_AUTH_EXECUTABLE, _SHARED_AUTH_SHA256
from .paths import ProjectError, attributes, pin_directory, pin_project_file, plain_file, validate_name


ROOT = Path(__file__).resolve().parents[1]
NAME = "Local01-Windows-Tools.zip"
RELEASE = "https://github.com/skyoxu/local-01/releases/download/local01-tools-20261216/" + NAME
SIZE = 110193790
DIGEST = "a0496d32b89316de32953c8920d0fc4fec61f029fa34255e7e0c0b151f51e361"
BASE = PACKAGE_ROOT.parent.relative_to(ROOT)
GDS = PACKAGE_ROOT.name
NATIVE = _SHARED_AUTH_EXECUTABLE.parent.name
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
CHUNK = 512 * 1024


class SetupError(Exception):
    pass


def trusted(url):
    target = urlsplit(url)
    if target.scheme != "https" or target.netloc.lower() not in HOSTS:
        raise SetupError("下载地址不属于允许的 GitHub 发布站点，已停止安装。")


class ReleaseRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        trusted(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(path, progress):
    progress("正在连接 GitHub Releases…", 3)
    opener = build_opener(ReleaseRedirect())
    with path.open("xb") as out:
        for attempt in range(3):
            offset = out.tell()
            headers = {"User-Agent": "Local01-Windows-Setup"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            if attempt:
                progress(f"正在重新连接 GitHub（{attempt}/2）…", 4 + 68 * offset / SIZE)
                sleep(attempt)
            try:
                with opener.open(Request(RELEASE, headers=headers), timeout=45) as response:
                    trusted(response.geturl())
                    if response.status == 200:
                        if offset:
                            out.seek(0)
                            out.truncate()
                    elif response.status != 206 or response.headers.get("Content-Range") != f"bytes {offset}-{SIZE-1}/{SIZE}":
                        raise SetupError("服务器返回的下载范围不符，已停止安装。")
                    remaining = SIZE - out.tell()
                    if int(response.headers.get("Content-Length", remaining)) != remaining:
                        raise SetupError("下载的文件长度不符，请重新下载官方工具包。")
                    while data := response.read(CHUNK):
                        if out.tell() + len(data) > SIZE:
                            raise SetupError("收到的文件超过预期大小，已停止安装。")
                        out.write(data)
                        done = out.tell()
                        progress(f"正在下载工具包  {done / 2**20:.1f} / {SIZE / 2**20:.1f} MB", 4 + 68 * done / SIZE)
            except (OSError, HTTPException, ValueError):
                pass
            if out.tell() == SIZE:
                return
    raise SetupError("下载未完成，请检查网络后重试。也可从 GitHub Releases 手动下载 " + NAME +
                     "，放在安装程序旁再试。")


def verify(base, component):
    if component == GDS:
        registry = GDSRegistry(base / GDS)
        for workflow, _ in registry.routes():
            registry.load(workflow)
    else:
        with pin_project_file(base / NATIVE / "opencode.exe", protect_contents=True) as exe, exe.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != _SHARED_AUTH_SHA256:
                raise SetupError("OpenCode 校验失败。")


def member(info):
    parts = info.filename.split("/")
    if (parts[:len(BASE.parts)] != list(BASE.parts) or "\\" in info.filename or
            stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG) or info.is_dir()):
        raise SetupError("工具包的文件类型或目录不正确。")
    relative = parts[len(BASE.parts):]
    for part in relative:
        validate_name(part)
    if not (relative in ([NATIVE, "opencode.exe"], [NATIVE, "LICENSE"], [GDS, "LICENSE"]) or
            len(relative) >= 3 and relative[0] == GDS and relative[1] in dict(GDSRegistry.routes())):
        raise SetupError("工具包包含未登记的文件。")
    return Path(*relative)


def unpack(source, stage, progress):
    progress("正在核对工具包 SHA-256…", 74)
    with pin_project_file(source, protect_contents=True) as file, file.open("rb") as stream:
        if file.stat().st_size != SIZE or file_digest(stream, "sha256").hexdigest() != DIGEST:
            raise SetupError("工具包校验失败。请重新下载本版 " + NAME + "，不要使用 GitHub 的源码压缩包。")
        stream.seek(0)
        with ZipFile(stream) as archive:
            entries = archive.infolist()
            if len(entries) != 102 or sum(i.file_size for i in entries) > 300 * 1024**2:
                raise SetupError("工具包内容与预期不符。")
            paths = [member(info) for info in entries]
            if len(paths) != len(set(paths)):
                raise SetupError("工具包文件重名。")
            progress("正在解压 OpenCode 和设计工作流…", 80)
            for info, path in zip(entries, paths):
                dest = stage / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as src, dest.open("xb") as out:
                    shutil.copyfileobj(src, out, CHUNK)
    progress("正在核对 OpenCode 和 7 项工作流…", 92)
    for part in (NATIVE, GDS):
        verify(stage, part)


def place(stage, base, part, progress):
    # Windows scanners may briefly hold the extracted executable. Keep all ACLs intact.
    for attempt in range(13):
        try:
            (stage / part).rename(base / part)
            return
        except PermissionError:
            if attributes(base / part) is not None or attempt == 12:
                raise SetupError(f"安装 {part} 时文件仍被占用或目录不可写。请稍后重试。")
            progress("正在等待 Windows 释放新文件…", 97)
            sleep(1)


def prepare(root, progress):
    progress("正在检查本机工具…", 1)
    with ExitStack() as pins:
        base = root
        pins.enter_context(pin_directory(root))
        for name in BASE.parts:
            directory = base / name
            directory.mkdir(exist_ok=True)
            base = pins.enter_context(pin_directory(directory))
        missing = []
        for part in (GDS, NATIVE):
            if attributes(base / part) is None:
                missing.append(part)
                continue
            try:
                with pin_directory(base / part):
                    verify(base, part)
            except (OSError, ProjectError, SetupError) as error:
                raise SetupError(f"已有的 {part} 未通过校验。未覆盖原目录。请检查 {base / part}，"
                                 "在工作台关闭后将异常目录移到别处再试。") from error
        if not missing:
            return
        with TemporaryDirectory(dir=base, prefix=".setup-") as staging:
            stage = Path(staging)
            source = root / NAME
            if not plain_file(source, single_link=True):
                source = stage / NAME
                download(source, progress)
            unpack(source, stage, progress)
            progress("正在安装已核对的工具…", 96)
            for part in missing:
                # Windows rename fails on an existing destination. Never replace a concurrent installation.
                place(stage, base, part, progress)
                verify(base, part)


def install(progress):
    if os.name != "nt":
        raise SetupError("请在 Windows 上运行。")
    try:
        prepare(ROOT, progress)
    except (ProjectError, BadZipFile, OSError) as error:
        raise SetupError("无法安装工具。请使用可写的本机目录，检查磁盘空间和文件完整性。"
                         "若使用离线包，请确认它是对应版本的完整文件。") from error
    progress("工具已就绪，正在打开工作台…", 100)
