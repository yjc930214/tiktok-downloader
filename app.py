import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import yt_dlp
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = BASE_DIR / "downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)

# In-memory job tracking: job_id -> {status, total, done, current, errors, videos}
JOBS = {}
JOBS_LOCK = threading.Lock()

USERNAME_RE = re.compile(r"^https?://(?:www\.)?tiktok\.com/@(?P<user>[A-Za-z0-9_.\-]+)", re.IGNORECASE)


def normalize_user_url(url: str) -> str:
    """Accept either a full URL or a bare @username and return a clean user URL."""
    url = url.strip()
    if not url:
        raise ValueError("URL 不能为空")
    if url.startswith("@"):
        url = "https://www.tiktok.com/" + url
    if not url.startswith("http"):
        url = "https://www.tiktok.com/@" + url
    m = USERNAME_RE.match(url)
    if not m:
        raise ValueError("无法解析 TikTok 用户地址，请输入形如 https://www.tiktok.com/@username 的链接")
    user = m.group("user")
    return f"https://www.tiktok.com/@{user}", user


def list_user_videos(user_url: str):
    """Use yt-dlp with extract_flat to list a TikTok user's videos without downloading."""
    ydl_opts = {
        "extract_flat": True,
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "playlistend": 1000,
    }
    results = []
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(user_url, download=False)
        if info is None:
            return results
        entries = info.get("entries") or []
        for e in entries:
            if not e:
                continue
            video_id = e.get("id")
            if not video_id:
                continue
            title = e.get("title") or e.get("description") or video_id
            thumb = None
            for t in (e.get("thumbnails") or []):
                if t.get("id") == "cover" and t.get("url"):
                    thumb = t["url"]
                    break
            if not thumb and e.get("thumbnails"):
                thumb = e["thumbnails"][-1].get("url")
            if not thumb:
                thumb = e.get("thumbnail")
            results.append({
                "id": video_id,
                "url": e.get("url") or e.get("webpage_url") or f"https://www.tiktok.com/@/video/{video_id}",
                "title": title,
                "duration": e.get("duration"),
                "view_count": e.get("view_count"),
                "like_count": e.get("like_count"),
                "thumbnail": thumb,
                "uploader": e.get("uploader") or e.get("channel"),
            })
    return results


def download_worker(job_id, user, videos):
    """Background worker that downloads the selected videos via yt-dlp."""
    out_dir = DOWNLOAD_DIR / user
    out_dir.mkdir(parents=True, exist_ok=True)
    total = len(videos)
    with JOBS_LOCK:
        JOBS[job_id]["total"] = total
        JOBS[job_id]["done"] = 0
        JOBS[job_id]["status"] = "running"
        JOBS[job_id]["current"] = ""
        JOBS[job_id]["errors"] = []
        JOBS[job_id]["completed_files"] = []

    for idx, v in enumerate(videos, start=1):
        with JOBS_LOCK:
            JOBS[job_id]["current"] = v.get("title", v["id"])
        ydl_opts = {
            "outtmpl": str(out_dir / f"%(id)s.%(ext)s"),
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "retries": 3,
            "fragment_retries": 3,
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([v["url"]])
            with JOBS_LOCK:
                JOBS[job_id]["done"] += 1
                JOBS[job_id]["completed_files"].append(v["id"])
        except Exception as exc:  # noqa: BLE001
            with JOBS_LOCK:
                JOBS[job_id]["errors"].append({"id": v["id"], "title": v.get("title", v["id"]), "error": str(exc)})
                JOBS[job_id]["done"] += 1

    with JOBS_LOCK:
        JOBS[job_id]["status"] = "done"
        JOBS[job_id]["current"] = ""


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/videos", methods=["POST"])
def api_videos():
    data = request.get_json(silent=True) or {}
    url = data.get("url", "")
    try:
        user_url, user = normalize_user_url(url)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    try:
        videos = list_user_videos(user_url)
    except yt_dlp.utils.DownloadError as exc:
        return jsonify({"ok": False, "error": f"获取视频失败: {exc}"}), 500
    except Exception as exc:  # noqa: BLE001
        return jsonify({"ok": False, "error": f"发生错误: {exc}"}), 500
    return jsonify({"ok": True, "user": user, "user_url": user_url, "count": len(videos), "videos": videos})


@app.route("/api/download", methods=["POST"])
def api_download():
    data = request.get_json(silent=True) or {}
    url = data.get("url", "")
    selected = data.get("videos", [])
    try:
        user_url, user = normalize_user_url(url)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not selected:
        return jsonify({"ok": False, "error": "请至少选择一个视频"}), 400
    job_id = uuid.uuid4().hex
    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "pending",
            "user": user,
            "total": len(selected),
            "done": 0,
            "current": "",
            "errors": [],
            "completed_files": [],
            "started_at": time.time(),
        }
    t = threading.Thread(target=download_worker, args=(job_id, user, selected), daemon=True)
    t.start()
    return jsonify({"ok": True, "job_id": job_id, "total": len(selected)})


@app.route("/api/jobs/<job_id>")
def api_job_status(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if not job:
            return jsonify({"ok": False, "error": "任务不存在"}), 404
        return jsonify({"ok": True, "job": dict(job)})


@app.route("/api/jobs/<job_id>/stream")
def api_job_stream(job_id):
    def generate():
        last_done = -1
        last_status = None
        while True:
            with JOBS_LOCK:
                job = JOBS.get(job_id)
            if not job:
                yield f"event: error\ndata: {json.dumps({'error': '任务不存在'})}\n\n"
                break
            payload = {
                "status": job["status"],
                "done": job["done"],
                "total": job["total"],
                "current": job["current"],
                "errors": job["errors"],
            }
            if job["done"] != last_done or job["status"] != last_status:
                yield f"data: {json.dumps(payload)}\n\n"
                last_done = job["done"]
                last_status = job["status"]
            if job["status"] == "done":
                yield f"event: finished\ndata: {json.dumps({'user': job['user'], 'done': job['done'], 'total': job['total'], 'errors': job['errors']})}\n\n"
                break
            time.sleep(0.5)
    return Response(stream_with_context(generate()), mimetype="text/event-stream")


@app.route("/api/downloads/<user>")
def api_list_downloads(user):
    d = DOWNLOAD_DIR / user
    if not d.exists():
        return jsonify({"ok": True, "files": []})
    files = []
    for p in sorted(d.iterdir()):
        if p.is_file():
            files.append({"name": p.name, "size": p.stat().st_size})
    return jsonify({"ok": True, "files": files})


if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(host="127.0.0.1", port=5173, debug=debug, use_reloader=False)
