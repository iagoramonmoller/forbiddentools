"""Conferência de atualizações pelas releases do GitHub (sem Tkinter, só biblioteca padrão).

- Usa a LISTA de releases (``/releases``) e não o endpoint ``/releases/latest``, que ignora pré-releases: enquanto o projeto
  está em BETA todas as versões são pré-releases. Rascunhos são ignorados; vence a maior versão (SemVer).
- Nunca atualiza sozinho: ``check`` só informa; ``download`` baixa o instalador (só de github.com/<repositório>/releases/download/,
  conferindo o SHA-256 publicado pelo GitHub) e ``launch_installer`` abre o assistente de instalação.
- A API do GitHub sem login limita a 60 consultas/hora por IP (IPs compartilhados estouram fácil): se ela recusar, usa o feed
  ``releases.atom`` (página web, sem esse limite). Nesse caminho o instalador é deduzido do nome padrão e o SHA-256 vem do
  arquivo ``<instalador>.sha256`` publicado na mesma release.
- Qualquer falha de rede/formato vira um resultado ``error`` (nunca uma exceção): o app funciona normalmente sem internet.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import html
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.version import SUITE_VERSION

REPO = "iagoramonmoller/forbiddentools"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
RELEASES_FEED = f"{RELEASES_PAGE}.atom"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
INSTALLER_RE = re.compile(r"^ForbiddenTools-Setup-.+\.exe$", re.IGNORECASE)
CHECK_INTERVAL_S = 24 * 3600      # verificação automática no início: no máximo uma por dia
TIMEOUT_S = 8
NOTES_MAX = 4000
_USER_AGENT = "ForbiddenTools-UpdateCheck"
_VER_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")

Version = Tuple[int, int, int, Tuple]


def parse_version(text: str) -> Optional[Version]:
    """``0.9.1`` / ``v0.9.1-beta.2`` -> chave ordenável (SemVer: a versão sem sufixo é maior que a pré-versão). None se inválida."""
    m = _VER_RE.match((text or "").strip())
    if not m:
        return None
    pre = m.group(4)
    if pre is None:
        pre_key: Tuple = (1,)
    else:
        pre_key = (0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")))
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), pre_key)


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return a is not None and b is not None and a > b


def _asset(name: str, url: str, size: int = 0, sha256: str = "") -> Dict[str, Any]:
    return {"name": name, "url": url, "size": size, "sha256": sha256, "sha_url": url + ".sha256"}


def _pick_asset(assets: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for a in assets or []:
        name, url = str(a.get("name", "")), str(a.get("browser_download_url", ""))
        if not (INSTALLER_RE.match(name) and url.startswith(DOWNLOAD_PREFIX)):
            continue
        digest = str(a.get("digest") or "")
        sha = digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else ""
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            sha = ""
        return _asset(name, url, int(a.get("size") or 0), sha)
    return None


def latest_from_releases(releases: Any) -> Optional[Dict[str, Any]]:
    """A release publicada de maior versão (ignora rascunhos e tags que não sejam SemVer)."""
    best: Optional[Tuple[Version, Dict[str, Any]]] = None
    for r in releases if isinstance(releases, list) else []:
        if not isinstance(r, dict) or r.get("draft"):
            continue
        key = parse_version(str(r.get("tag_name", "")))
        if key is not None and (best is None or key > best[0]):
            best = (key, r)
    return best[1] if best else None


def _fetch_json(url: str, timeout: int) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:   # noqa: S310 (URL fixa https)
        return json.loads(resp.read().decode("utf-8"))


def _fetch_text(url: str, timeout: int) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:   # noqa: S310 (URL fixa https)
        return resp.read(1 << 20).decode("utf-8", "replace")


def releases_from_feed(xml_text: str) -> List[Dict[str, Any]]:
    """Releases do feed Atom no mesmo formato mínimo da API (``tag_name``, ``body``, ``html_url``, ``assets``). O feed não traz
    o aviso de pré-release nem a lista de arquivos: o instalador é deduzido do nome padrão."""
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out: List[Dict[str, Any]] = []
    for entry in ET.fromstring(xml_text).findall("a:entry", ns):
        link = entry.find("a:link[@rel='alternate']", ns)
        href = link.get("href", "") if link is not None else ""
        if not href.startswith(RELEASES_PAGE + "/tag/"):
            continue
        tag = urllib.parse.unquote(href[len(RELEASES_PAGE + "/tag/"):])
        key = parse_version(tag)
        if key is None:
            continue
        content = entry.findtext("a:content", default="", namespaces=ns)
        body = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(p|li|h\d|div)>|<br ?/?>", "\n", content))).strip()
        name = f"ForbiddenTools-Setup-{tag.lstrip('vV')}.exe"
        out.append({"tag_name": tag, "prerelease": False, "draft": False, "body": body, "html_url": href,
                    "assets": [{"name": name, "size": 0, "browser_download_url": f"{DOWNLOAD_PREFIX}{urllib.parse.quote(tag)}/{name}"}]})
    return out


def check(current: str = SUITE_VERSION, timeout: int = TIMEOUT_S,
          fetch: Callable[[str, int], Any] = _fetch_json, fetch_text: Callable[[str, int], str] = _fetch_text) -> Dict[str, Any]:
    """Consulta o GitHub. ``status``: ``available`` | ``current`` | ``error`` (com ``error``: ``offline`` | ``rate_limit`` | ``invalid``)."""
    base = {"status": "error", "current": current, "latest": "", "tag": "", "prerelease": False, "notes": "",
            "page_url": RELEASES_PAGE, "asset": None, "error": ""}
    try:
        try:
            rel = latest_from_releases(fetch(RELEASES_API, timeout))
        except urllib.error.HTTPError as exc:
            if exc.code not in (403, 429) and exc.code < 500:
                raise
            rel = latest_from_releases(releases_from_feed(fetch_text(RELEASES_FEED, timeout)))   # limite da API: usa o feed
    except urllib.error.HTTPError as exc:
        return {**base, "error": "rate_limit" if exc.code in (403, 429) else "offline"}
    except (urllib.error.URLError, OSError, TimeoutError):
        return {**base, "error": "offline"}
    except (ValueError, ET.ParseError):
        return {**base, "error": "invalid"}
    if rel is None:
        return {**base, "status": "current"}
    tag = str(rel.get("tag_name", ""))
    out = {**base, "status": "current", "latest": tag.lstrip("vV"), "tag": tag, "prerelease": bool(rel.get("prerelease")),
           "notes": str(rel.get("body") or "")[:NOTES_MAX],
           "page_url": str(rel.get("html_url") or "") if str(rel.get("html_url") or "").startswith(RELEASES_PAGE) else RELEASES_PAGE,
           "asset": _pick_asset(rel.get("assets") or [])}
    if is_newer(tag, current):
        out["status"] = "available"
    return out


def update_dir() -> str:
    return os.path.join(tempfile.gettempdir(), "ForbiddenTools-update")


def download(asset: Dict[str, Any], progress: Optional[Callable[[int, int], None]] = None,
             dest_dir: Optional[str] = None, timeout: int = 30) -> str:
    """Baixa o instalador e confere o SHA-256. Devolve o caminho do arquivo; ``ValueError`` se o asset/hash não confere
    (``bad_asset`` | ``hash_mismatch``), ``OSError`` em falha de rede ou disco."""
    name, url, want = str(asset.get("name", "")), str(asset.get("url", "")), str(asset.get("sha256", "")).lower()
    if not (INSTALLER_RE.match(name) and url.startswith(DOWNLOAD_PREFIX) and os.path.basename(name) == name):
        raise ValueError("bad_asset")
    if not want:   # a API não trouxe o hash: usa o <instalador>.sha256 da mesma release
        try:
            m = re.match(r"^([0-9a-fA-F]{64})\b", _fetch_text(url + ".sha256", timeout))
        except urllib.error.HTTPError:
            raise ValueError("bad_asset") from None
        if not m:
            raise ValueError("bad_asset")
        want = m.group(1).lower()
    folder = dest_dir or update_dir()
    os.makedirs(folder, exist_ok=True)
    path, part = os.path.join(folder, name), os.path.join(folder, name + ".part")
    h = hashlib.sha256()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(part, "wb") as fh:   # noqa: S310
            total = int(resp.headers.get("Content-Length") or asset.get("size") or 0)
            done = 0
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                fh.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if h.hexdigest() != want:
            raise ValueError("hash_mismatch")
        os.replace(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return path


def launch_installer(path: str) -> None:
    """Abre o assistente de instalação (fora do processo do app, que deve se fechar em seguida)."""
    if not (INSTALLER_RE.match(os.path.basename(path)) and os.path.isfile(path)):
        raise ValueError("bad_asset")
    if sys.platform != "win32":
        raise OSError("windows_only")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([path], close_fds=True, creationflags=flags)   # noqa: S603
