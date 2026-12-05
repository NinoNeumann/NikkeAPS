"""Isolated Qt browser for a selected local Spine asset."""

import json
from uuid import uuid4

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QUrl
from PySide6.QtGui import QColor
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob, QWebEngineUrlScheme, QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication


SCHEME = "nikke-spine"
PAGE = """<!doctype html><meta charset="utf-8">
<link rel="stylesheet" href="player.css">
<style>
html, body, #preview { margin: 0; width: 100%; height: 100%; overflow: hidden; }
.spine-player { background: transparent !important; }
#gear-backdrops { position: absolute; inset: 0; z-index: 5; pointer-events: none; overflow: hidden; }
#gear-backdrops > div { position: absolute; border-radius: 11px; backdrop-filter: blur(11px) saturate(1.12); }
</style>
<div id="preview"></div>
<div id="gear-backdrops" aria-hidden="true"></div>
<script src="player.js"></script>
<script>
const selected = CONFIG;
const backdrops = document.getElementById("gear-backdrops");
window.setGearBackdrops = rectangles => {
    backdrops.replaceChildren(...rectangles.map(([left, top, width, height]) => {
        const element = document.createElement("div");
        Object.assign(element.style, {left: `${left}px`, top: `${top}px`,
                                     width: `${width}px`, height: `${height}px`});
        return element;
    }));
};
window.setGearBackdrops(selected.gearBackdrops);
window.previewStatus = "loading";
const config = {
    binaryUrl: "model.skel",
    atlasUrl: "model.atlas",
    premultipliedAlpha: selected.pma,
    alpha: true,
    backgroundColor: "#00000000",
    showControls: false,
    showLoading: false,
    viewport: {padLeft: "6%", padRight: "6%", padTop: "6%", padBottom: "6%"},
    success(player) {
        window.activePlayer = player;
        const names = player.skeleton.data.animations.map(animation => animation.name);
        if (!config.animation) {
            const idle = ["idle", "idle_loop", "cover_idle", "aim_idle"]
                .map(name => names.find(actual => actual.toLowerCase() === name)).find(Boolean);
            config.animation = idle || names[0] || "";
        }
        window.previewStatus = "ready";
    },
    error(player, message) { window.previewStatus = String(message || "error"); }
};
if (selected.animation) config.animation = selected.animation;
try {
    new spine.SpinePlayer("preview", config);
} catch (error) {
    window.previewStatus = String(error);
    document.getElementById("preview").textContent = "Spine 预览加载失败";
}
</script>
"""


def register_spine_scheme():
    """Must be called before QApplication is created."""
    scheme = QWebEngineUrlScheme(SCHEME.encode("ascii"))
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme
                    | QWebEngineUrlScheme.Flag.CorsEnabled
                    | QWebEngineUrlScheme.Flag.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(scheme)


class LocalPreviewRequests(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, request):
        url = request.requestUrl()
        request.block(url.scheme() not in (SCHEME, "data", "blob", "about"))


class AssetRequests(QWebEngineUrlSchemeHandler):
    def __init__(self, profile):
        super().__init__(profile)
        self.files = {}

    def requestStarted(self, job):
        target = self.files.get(job.requestUrl().path()) if job.requestUrl().host() == "local" else None
        if target is None:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        mime, source = target
        try:
            data = source if isinstance(source, bytes) else source.read_bytes()
        except OSError:
            job.fail(QWebEngineUrlRequestJob.Error.RequestFailed)
            return
        buffer = QBuffer(job)
        buffer.setData(QByteArray(data))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(QByteArray(mime), buffer)


class SpinePreview(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Spine 动态立绘")
        self.profile = QWebEngineProfile(QApplication.instance())
        self.handler = AssetRequests(self.profile)
        self.profile.installUrlSchemeHandler(SCHEME.encode("ascii"), self.handler)
        self.interceptor = LocalPreviewRequests(self.profile)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.setPage(QWebEnginePage(self.profile, self))
        self.page().setBackgroundColor(QColor(0, 0, 0, 0))
        self.loaded = None
        self.gear_backdrops = ()
        self.loadFinished.connect(self.apply_backdrops)

    def set_gear_backdrops(self, rectangles):
        if rectangles != self.gear_backdrops:
            self.gear_backdrops = rectangles
            self.apply_backdrops()

    def apply_backdrops(self):
        if self.loaded:
            self.page().runJavaScript(f"window.setGearBackdrops?.({json.dumps(self.gear_backdrops)})")

    def display_asset(self, asset, runtime, animation):
        key = (asset.folder, runtime, animation)
        if self.loaded == key:
            return
        prefix = f"/{uuid4().hex}/"
        settings = json.dumps({
            "pma": asset.premultiplied_alpha,
            "animation": animation,
            "gearBackdrops": self.gear_backdrops,
        }).replace("<", "\\u003c")
        page = PAGE.replace("CONFIG", settings, 1).encode("utf-8")
        script, style = runtime
        files = {
            prefix + "index.html": (b"text/html; charset=utf-8", page),
            prefix + "player.js": (b"text/javascript", script),
            prefix + "player.css": (b"text/css", style),
            prefix + "model.skel": (b"application/octet-stream", asset.skeleton),
            prefix + "model.atlas": (b"text/plain", asset.atlas),
        }
        files.update({prefix + name: (b"image/png", path) for name, path in asset.pages.items()})
        self.handler.files = files
        self.loaded = key
        self.setUrl(QUrl(f"{SCHEME}://local{prefix}index.html"))

    def stop_preview(self):
        if self.loaded is not None:
            self.loaded = None
            self.handler.files = {}
            self.setUrl(QUrl("about:blank"))
