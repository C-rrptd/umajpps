"""mitmproxy addon to redirect Umamusume JP API & CDN traffic to localhost:8000."""

from mitmproxy import http

TARGET_HOSTS = {
    "api.games.umamusume.jp",
    "prd-storage-game-umamusume.akamaized.net",
}


def request(flow: http.HTTPFlow) -> None:
    if flow.request.pretty_host in TARGET_HOSTS:
        flow.request.scheme = "http"
        flow.request.host = "127.0.0.1"
        flow.request.port = 8000
