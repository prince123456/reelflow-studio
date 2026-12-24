#!/usr/bin/env python3
"""Get a YouTube refresh token. Standard library only.

Create an OAuth client of type "Desktop app" in Google Cloud Console, then run:
    python scripts/get_youtube_refresh_token.py
"""
import getpass
import json
import secrets
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

result: dict = {}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        result.update(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Done. You can close this tab and return to the terminal.")

    def log_message(self, *args):
        pass


def main():
    client_id = input("OAuth client ID: ").strip()
    client_secret = getpass.getpass("OAuth client secret: ").strip()
    server = HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    state = secrets.token_urlsafe(16)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": "https://www.googleapis.com/auth/youtube.upload",
        "access_type": "offline", "prompt": "consent", "state": state})
    print(f"Open this URL if the browser does not start:\n{url}\n")
    webbrowser.open(url)
    while "code" not in result and "error" not in result:
        server.handle_request()
    if result.get("state") != state or "code" not in result:
        raise SystemExit(f"Authorisation failed: {result.get('error', 'state mismatch')}")
    data = urllib.parse.urlencode({
        "code": result["code"], "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect, "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", data) as response:
        print("\nRefresh token:\n" + json.load(response)["refresh_token"])


if __name__ == "__main__":
    main()
