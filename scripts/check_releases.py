#!/usr/bin/env python3
"""Check Xb-Fishing/qq-farm-evolution releases and push new ones to Bark."""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

UPSTREAM = "Xb-Fishing/qq-farm-evolution"
STATE_PATH = Path("state.json")
BODY_MAX = 400
KEEP_TAGS = 100


def api_get(url):
    headers = {
        "User-Agent": "qq-farm-evolution-bark",
        "Accept": "application/vnd.github+json",
    }
    token = os.environ.get("GH_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def parse_bark_url(raw):
    raw = (raw or "").strip()
    if not raw:
        raise RuntimeError("BARK_URL secret is empty")
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise RuntimeError("BARK_URL is not a valid URL")
    key = parsed.path.strip("/").split("/")[0]
    if not key:
        raise RuntimeError("BARK_URL has no device key")
    push_url = f"{parsed.scheme}://{parsed.netloc}/push"
    return key, push_url


def bark_push(key, push_url, title, body, url=None):
    payload = {
        "device_key": key,
        "title": title[:120],
        "body": body[: BODY_MAX + 200],
        "group": "farm-update",
    }
    if url:
        payload["url"] = url
    req = urllib.request.Request(
        push_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read().decode("utf-8") or "{}")
    if result.get("code") != 200:
        raise RuntimeError(f"Bark push failed: {result}")


def trim(text, limit):
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def load_state():
    if not STATE_PATH.exists():
        return {"notified": []}
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"notified": []}
    if not isinstance(state, dict) or not isinstance(state.get("notified"), list):
        return {"notified": []}
    state["notified"] = [str(t) for t in state["notified"] if isinstance(t, str)]
    return state


def save_state(state):
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main():
    dry_run = "--dry-run" in sys.argv
    raw_bark = os.environ.get("BARK_URL", "")
    key, push_url = parse_bark_url(raw_bark) if not dry_run else ("", "")

    releases = api_get(
        f"https://api.github.com/repos/{UPSTREAM}/releases?per_page=20"
    )
    valid = [r for r in releases if not r.get("draft") and r.get("tag_name")]

    state = load_state()
    notified = state["notified"]
    seen = set(notified)
    fresh = [r for r in valid if r["tag_name"] not in seen]
    first_run = len(notified) == 0

    sent = 0
    if first_run:
        if valid:
            latest = valid[0]
            title = "农场更新通知已开启"
            body = (
                f"当前最新版本 {latest['tag_name']}"
                + (f"（{trim(latest.get('name') or '', 80)}）" if latest.get("name") else "")
                + "，之后有新版本会推送到这里。"
            )
            print(f"[first-run] {title}: {latest['tag_name']}")
            if not dry_run:
                bark_push(key, push_url, title, body, latest.get("html_url"))
            sent += 1
        for r in valid:
            if r["tag_name"] not in seen:
                seen.add(r["tag_name"])
                notified.append(r["tag_name"])
    else:
        for rel in sorted(fresh, key=lambda x: x.get("published_at") or ""):
            tag = rel["tag_name"]
            name = rel.get("name") or tag
            body_lines = [name]
            note = trim(rel.get("body") or "", BODY_MAX)
            if note:
                body_lines.append(note)
            title = f"农场更新 {tag}"
            print(f"[new] {title}")
            if not dry_run:
                bark_push(key, push_url, title, "\n".join(body_lines), rel.get("html_url"))
            sent += 1
            seen.add(tag)
            notified.append(tag)

    state["notified"] = notified[-KEEP_TAGS:]
    if not dry_run:
        save_state(state)
    print(f"done: fresh={len(fresh)} sent={sent} first_run={first_run} tracked={len(state['notified'])}")


if __name__ == "__main__":
    main()
