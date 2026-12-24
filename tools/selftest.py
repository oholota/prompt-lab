#!/usr/bin/env python3
"""Environment self-test: says WHICH layer fails, not just that something fails.

    python tools/selftest.py            # in the course container or on your laptop
    python tools/selftest.py --no-git   # skip the GitHub check (inside the container)

Layers, in the order a request travels:
  1 config     .env exists, endpoint and key are filled in (the key is never printed)
  2 dns        the Azure OpenAI host name resolves
  3 network    a TCP connection opens, directly or through HTTPS_PROXY
  4 tls        the certificate chain is trusted (corporate TLS inspection needs the
               corporate root certificate, see the setup guide)
  5 auth       one tiny call with your key and deployment
  6 model      the model version that answered is the one pinned in prompts/
  7 git        git is configured and the GitHub remote answers

Standard library only, so it runs before anything is installed. Send the whole
output to the trainer if something fails.
"""
import json
import os
import platform
import socket
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
PINNED = "2025-04-14"
results = []


def report(layer, ok, detail, hint=""):
    mark = {True: "PASS", False: "FAIL", None: "SKIP"}[ok]
    results.append((layer, ok))
    print(f"[{mark}] {layer:8} {detail}")
    if hint and ok is False:
        print(f"         -> {hint}")


def read_env():
    env = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT",
              "AZURE_OPENAI_API_VERSION"):
        env.setdefault(k, os.environ.get(k, ""))
    for k in ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY"):   # a proxy set in .env counts too
        if env.get(k) and not os.environ.get(k):
            os.environ[k] = env[k]
    return env, path.exists()


def ssl_context():
    """The same trust store the openai SDK uses: SSL_CERT_FILE, else the OS store."""
    if os.environ.get("SSL_CERT_FILE"):
        return ssl.create_default_context(cafile=os.environ["SSL_CERT_FILE"]), "SSL_CERT_FILE"
    try:
        import truststore  # installed with the openai SDK
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT), "OS trust store"
    except ImportError:
        return ssl.create_default_context(), "Python default"


def proxy_for(host):
    proxies = urllib.request.getproxies()
    if urllib.request.proxy_bypass(host):
        return None
    return proxies.get("https")


def main():
    print(f"Python {platform.python_version()} on {platform.system()} {platform.release()}"
          + (" (container)" if Path("/.dockerenv").exists() else ""))
    env, has_file = read_env()
    endpoint, key = env["AZURE_OPENAI_ENDPOINT"], env["AZURE_OPENAI_API_KEY"]
    deployment = env["AZURE_OPENAI_DEPLOYMENT"] or "gpt-4.1-mini"
    version = env["AZURE_OPENAI_API_VERSION"] or "2024-10-21"

    # 1 config
    if not endpoint or not key:
        report("config", False, f".env {'found' if has_file else 'NOT found'}, endpoint "
               f"{'set' if endpoint else 'missing'}, key {'set' if key else 'missing'}",
               "copy .env.example to .env in the repository root and fill in both values")
        return
    host = urlparse(endpoint).hostname or ""
    report("config", True, f"endpoint {host}, deployment {deployment}, key ...{key[-2:]}")

    # 2 dns
    proxy = proxy_for(host)
    try:
        ip = socket.getaddrinfo(host, 443)[0][4][0]
        report("dns", True, f"{host} -> {ip}")
    except OSError as e:
        if proxy:
            report("dns", None, f"{host} does not resolve locally ({e}); the proxy will resolve it")
        else:
            report("dns", False, f"{host} does not resolve: {e}",
                   "check the endpoint spelling; inside the corporate network you may need HTTPS_PROXY")
            return

    # 3 network
    target = urlparse(proxy) if proxy else None
    try:
        th, tp = (target.hostname, target.port or 8080) if target else (host, 443)
        socket.create_connection((th, tp), timeout=8).close()
        report("network", True, f"TCP to {th}:{tp}" + (" (proxy from HTTPS_PROXY)" if proxy else " (direct)"))
    except OSError as e:
        report("network", False, f"cannot open TCP to {'proxy ' if proxy else ''}{th}:{tp}: {e}",
               "set HTTPS_PROXY (see the setup guide) or ask IT whether the host is allowed")
        return

    # 4 tls (checked by the real request below when a proxy is in the way)
    ctx, store = ssl_context()
    if not proxy:
        try:
            with socket.create_connection((host, 443), timeout=8) as s, \
                    ctx.wrap_socket(s, server_hostname=host) as tls:
                issuer = dict(x[0] for x in tls.getpeercert().get("issuer", ()))
                report("tls", True, f"{tls.version()}, issuer '{issuer.get('organizationName', '?')}', "
                       f"trust store: {store}")
        except ssl.SSLCertVerificationError as e:
            report("tls", False, f"certificate not trusted ({e.verify_message}), trust store: {store}",
                   "TLS inspection: add the corporate root certificate (setup guide, 'Corporate network')")
            return
        except OSError as e:
            report("tls", False, f"TLS handshake failed: {e}")
            return

    # 5 auth + 6 model
    url = (f"{endpoint.rstrip('/')}/openai/deployments/{deployment}/chat/completions"
           f"?api-version={version}")
    body = json.dumps({"messages": [{"role": "user", "content": "Reply with the word ok."}],
                       "max_tokens": 3, "temperature": 0}).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"api-key": key, "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx))
    try:
        with opener.open(req, timeout=30) as r:
            data = json.loads(r.read())
        if proxy:
            report("tls", True, f"through the proxy, trust store: {store}")
        report("auth", True, f"deployment {deployment} answered "
               f"({data['usage']['total_tokens']} tokens)")
        seen = data.get("model", "")
        report("model", PINNED in seen, f"answered by {seen}, pinned {PINNED}",
               "the deployment runs another model version - tell the trainer")
    except urllib.error.HTTPError as e:
        hints = {401: "the key is wrong or was rotated - check AZURE_OPENAI_API_KEY",
                 403: "the key is valid but access is denied (network rules on the resource?)",
                 404: f"deployment '{deployment}' or api-version '{version}' not found - check .env"}
        if e.code == 429:
            report("auth", True, "HTTP 429: the key works, the shared rate limit is busy right now")
            report("model", None, "not checked (rate limited) - run the self-test again later")
        else:
            report("auth", False, f"HTTP {e.code}", hints.get(e.code, str(e.reason)))
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            report("tls", False, f"certificate not trusted through the proxy, trust store: {store}",
                   "add the corporate root certificate (setup guide, 'Corporate network')")
        else:
            report("auth", False, f"request failed: {e.reason}")


def git_check():
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=30)
    try:
        name = git("config", "user.name").stdout.strip()
        mail = git("config", "user.email").stdout.strip()
    except FileNotFoundError:
        report("git", None, "git is not installed here - run this check on your laptop")
        return
    if not name or not mail:
        report("git", False, "user.name or user.email not set",
               'git config --global user.name "First Last"; git config --global user.email you@company.com')
        return
    remote = git("remote", "get-url", "origin").stdout.strip()
    if not remote:
        report("git", False, "no 'origin' remote", "clone your fork from GitHub, not a zip")
        return
    r = git("ls-remote", "--heads", "origin")
    if r.returncode == 0:
        report("git", True, f"{name} <{mail}>, origin answers ({urlparse(remote).hostname or remote.split('@')[-1].split(':')[0]})")
    else:
        report("git", False, f"origin does not answer: {r.stderr.strip()[:150]}",
               "check your GitHub sign-in, SSH key or personal access token")


if __name__ == "__main__":
    main()
    if "--no-git" in sys.argv:
        report("git", None, "skipped (--no-git)")
    else:
        git_check()
    failed = [layer for layer, ok in results if ok is False]
    print("\nRESULT:", "all checks passed" if not failed else f"failed at {failed[0]}")
    sys.exit(1 if failed else 0)
