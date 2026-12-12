"""Explicit, time-limited access to one verified Local 01 desktop (ADR-0035)."""

from hashlib import sha256

from .browser import ASSETS
from .intake import MAX_INTAKE_BODY
from .invited import BrowserGateway, PORT
from .opencode_research_login import CHAT_ROUTE, ROUTE, WORKSPACE_ROUTE
from .service import _BROWSER_ROUTES


LOCAL_LOGIN = frozenset(("POST", path) for path in (CHAT_ROUTE, ROUTE, WORKSPACE_ROUTE))


class DesktopGateway(BrowserGateway):
    """Pin the local service. A restart or change requires an explicit new share."""

    assets = ASSETS
    routes = frozenset(_BROWSER_ROUTES - LOCAL_LOGIN)
    max_body = MAX_INTAKE_BODY

    def __init__(self, access, workspace, available):
        super().__init__(access)
        if len(access.emails) != 1:
            raise ValueError("Exactly one owner is required.")
        self.workspace = workspace
        self.available = available
        self.instance = workspace.find_instance()
        if not self.instance or self.instance.port == PORT:
            raise ValueError("Open the desktop workbench first.")

    def __call__(self, env, respond):
        if env.get("HTTP_X_LOCAL01_GRANT") == "exact-email":
            user = self.access.identify(env) if self.available() else None
            headers = [("Cache-Control", "no-store")]
            if (user and len(user) == 3 and user[2] != "owner" and env["REQUEST_METHOD"] == "GET"
                    and env["PATH_INFO"] == "/" and not env.get("QUERY_STRING")
                    and self.workspace.find_instance() == self.instance):
                headers.append(("X-Local01-Approved-Hash", sha256(user[1].encode()).hexdigest()))
                respond("204 No Content", headers)
            else:
                respond("403 Forbidden", headers)
            return [b""]
        return super().__call__(env, respond)

    def check_target(self):
        if not self.available() or self.workspace.find_instance() != self.instance:
            raise ValueError("Desktop instance changed or share expired.")

    def accepts(self, fields):
        return isinstance(fields, dict)

    def render(self, path, data):
        if path == "/":
            if data.count(b"</head>") != 1 or b"/workspace.js" not in data:
                raise ValueError("Unknown workbench layout.")
            return data.replace(b"</head>", b'<script src="/local01-access.js"></script></head>')
        if path == "/workspace.js":
            data = data.replace("本机服务已连接".encode(), "已连接正式工作台 · 远程访问".encode())
            data = data.replace(b'button.hidden = status === "connected" || status === "pending";',
                                b'button.hidden = true;')
            data = data.replace(b'if (status !== "pending") note.hidden = true;',
                                'note.hidden = status === "connected"; note.textContent = "请在主机上登录 ChatGPT。";'.encode())
        if path == "/gds.js":
            data = data.replace('button.textContent = "登录 ChatGPT";'.encode(),
                                'button.textContent = "请在主机上登录 ChatGPT"; button.disabled = true;'.encode())
        return data
