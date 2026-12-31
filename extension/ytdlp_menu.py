#!/usr/bin/python3
"""Firefox native messaging host: downloads a video link with yt-dlp."""
import compileall, configparser, contextlib, html, json, math, os, re, secrets, shutil, signal, struct, subprocess, sys, tempfile
import threading, time, urllib.request, zipfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

WINDOWS = sys.platform == "win32"
HOME = Path.home()
if WINDOWS:
    LOCAL = Path(os.environ["LOCALAPPDATA"])
    LOG = LOCAL / "ytdlp-menu/last-download.log"
    LAST_FOLDER = LOCAL / "ytdlp-menu/last-folder"
    JOBS = LOCAL / "ytdlp-menu/jobs"
    STATS = LOCAL / "ytdlp-menu/statistics.json"
    TOOLS = [LOCAL / "Microsoft/WinGet/Links"]
    # Keeps console windows from flashing up.
    QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW}
else:
    LOG = HOME / ".local/state/ytdlp-menu.log"
    LAST_FOLDER = HOME / ".local/state/ytdlp-menu-folder"
    JOBS = HOME / ".local/state/ytdlp-menu-jobs"
    STATS = HOME / ".local/state/ytdlp-menu-statistics.json"
    TOOLS = [HOME / ".local/bin", HOME / ".deno/bin"]
    QUIET = {}
CACHE = HOME / ".cache/ytdlp-menu"
# On Linux, newer Firefox versions keep new profiles in the second place.
FIREFOX_DIRS = ([Path(os.environ["APPDATA"]) / "Mozilla/Firefox"] if WINDOWS
                else [HOME / ".mozilla/firefox", HOME / ".config/mozilla/firefox"])
# A user-installed yt-dlp / deno wins over the distribution's older one.
if WINDOWS:
    # Firefox may still have the PATH from before yt-dlp was installed.
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            TOOLS.append(os.path.expandvars(winreg.QueryValueEx(key, "Path")[0]))
    except OSError:
        pass
os.environ["PATH"] = os.pathsep.join([*map(str, TOOLS), os.environ.get("PATH", os.defpath)])


# To be raised with every released change to this file. The panel offers to update an installed copy with a lower number
# to the one that comes with the extension.
HELPER = 10
# Where new versions of this extension and helper are published.
REPO = "ChaboChiken/ytdlp-menu"
SITES = ("youtube.com", "youtu.be", "twitter.com", "x.com", "reddit.com", "v.redd.it", "instagram.com", "tiktok.com")
# How the statistics name the sites and the kinds of files.
SITE_NAMES = {"youtube": ("youtube.com", "youtu.be"), "twitter": ("twitter.com", "x.com"), "reddit": ("reddit.com", "v.redd.it"),
              "instagram": ("instagram.com",), "tiktok": ("tiktok.com",)}
KINDS = {"mp4": "video", "mp4-720": "video", "mp3": "audio", "gif": "gif", "webp": "webp"}
# The extension only ever names one of these; it never supplies yt-dlp arguments itself.
MODES = {
    "mp4": ["-t", "mp4"],
    "mp4-720": ["-t", "mp4", "-S", "res:720"],
    "mp3": ["-t", "mp3"],
    # Converted to a silent, small animation afterwards (see ANIMATIONS).
    "gif": ["-f", "bv*/b", "-S", "res:480"],
    "webp": ["-f", "bv*/b", "-S", "res:480"],
}
# Instead of "-t mp4", which prefers the widely playable h264 and so stops at 1080p on YouTube.
HIGHEST = ["--merge-output-format", "mp4", "--remux-video", "mp4", "-S", "res,fps,acodec:aac"]
MAX_ANIMATION = 60
# What yt-dlp says about a picture.
NO_VIDEO = "No video formats found"
# What it says about a picture or GIF that Reddit hosts itself: Reddit sends everything that accepts web pages from the
# file to a page around it.
REDDIT_PICTURE = re.compile(r"Unsupported URL: https://www\.reddit\.com/media\?url=https%3A%2F%2F\w+\.redd\.it%2F[\w-]+\.(\w+)")
SILENT = "This video has no sound, so there is no mp3 to save."
# The panel's settings and their defaults; "languages" is only used for subtitles.
SETTINGS = {"titleOnly": False, "highest": False, "bestAudio": False, "subtitles": False, "cover": False,
            "skipSponsors": False, "exactCuts": False, "largeAnimations": False, "cookies": True}
# SponsorBlock's names for the kinds of segments the panel offers.
SEGMENTS = ("sponsor", "selfpromo", "interaction", "intro", "outro", "preview", "hook", "music_offtopic")
WORK_PREFIX = ".ytdlp-menu-"
LABELS = {"mp3": "audio from ", "gif": "GIF of ", "webp": "animated WebP of "}


def fit(size):
    return f"scale='min({size},iw)':'min({size},ih)':force_original_aspect_ratio=decrease:flags=lanczos"


def gif(fps, size, colors):
    # GIFs only shrink when pixels repeat between frames, hence the noise removal, the
    # ordered dithering and the reduced palette. 12.5 and 10 fps are exact GIF frame delays.
    return ["-filter_complex",
            f"fps={fps},{fit(size)},hqdn3d=4:4:15:15,split[a][b];"
            f"[a]palettegen=max_colors={colors}:stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle"]


def webp(quality):
    return ["-vf", f"fps=20,{fit(480)}", "-c:v", "libwebp_anim", "-loop", "0", "-q:v", str(quality)]


# ffmpeg output arguments per animation mode, with the file size to expect at best compared to the first ones.
# Only the first are used, unless the file is over the limit.
ANIMATIONS = {
    "gif": [(1, gif(12.5, 480, 128)), (0.75, gif(10, 480, 96)), (0.44, gif(10, 400, 96)), (0.24, gif(10, 320, 64)),
            (0.09, gif(10, 240, 64))],
    # Below 85, soft dark areas turn blocky.
    "webp": [(1, webp(85)), (0.73, webp(75)), (0.61, webp(60))],
}
# Discord's, for uploads without Nitro.
SIZE_LIMIT = 20_000_000


class Cancelled(Exception):
    pass


class Failed(Exception):
    """Carries the text for the panel, and optionally more for the popup."""

    def __init__(self, text, popup_only=""):
        super().__init__(text)
        self.popup_only = popup_only


class Job:
    """A running download or update, which the panel can follow and cancel through files in JOBS.

    The file is rewritten at least every two seconds, so an old one means that the process has died.
    """

    def __init__(self, job_id, mode):
        self.path = JOBS / f"{job_id}.json"
        self.data = {"id": job_id, "mode": mode, "state": "running", "stage": "Starting", "started": time.time()}
        # Which one of a playlist is being downloaded.
        self.position = ""
        self.cancelled = False
        self.child = None
        self.lock = threading.Lock()
        JOBS.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.save()
        threading.Thread(target=self.watch, daemon=True).start()

    def save(self):
        with self.lock:
            draft = self.path.with_suffix(".new")
            draft.write_text(json.dumps(self.data))
            try:
                draft.replace(self.path)
            except PermissionError:  # Windows, while the panel is reading it; the next save will do.
                pass

    def update(self, **changes):
        if self.position:
            changes.pop("title", None)  # that of the playlist stays
            if "stage" in changes:
                changes["stage"] = f"{self.position} · {changes['stage']}"
        self.data = {**self.data, **changes}

    def end(self, state, text):
        self.update(state=state, stage=text, percent=None)
        self.save()

    def watch(self):
        saved, when = None, 0
        while self.data["state"] == "running":
            if self.path.with_suffix(".cancel").exists() and not self.cancelled:
                self.cancelled = True
                self.update(stage="Cancelling", percent=None)
                self.stop_child()
            if self.data is not saved or time.monotonic() - when > 2:
                saved, when = self.data, time.monotonic()
                self.save()
            time.sleep(0.3)

    def stop_child(self):
        child = self.child
        if not child or child.poll() is not None:
            return
        # Together with the programs it started, such as ffmpeg.
        if WINDOWS:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True, **QUIET)
            return
        for number in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(child.pid, number)
                child.wait(3)
                return
            except ProcessLookupError:
                return
            except subprocess.TimeoutExpired:
                pass

    def run(self, command, on_line=lambda line: False):
        """Like subprocess.run with captured text. Lines for which on_line returns true are left out."""
        if self.cancelled:
            raise Cancelled
        group = {} if WINDOWS else {"start_new_session": True}
        self.child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, encoding="utf-8", errors="replace", **group, **QUIET)
        if self.cancelled:  # in the moment before the child existed
            self.stop_child()
        texts = {}

        def collect(name, stream):
            texts[name] = "".join(line for line in stream if not on_line(line.rstrip("\n")))
        reader = threading.Thread(target=collect, args=("stderr", self.child.stderr))
        reader.start()
        collect("stdout", self.child.stdout)
        reader.join()
        code = self.child.wait()
        if self.cancelled:
            raise Cancelled
        return subprocess.CompletedProcess(command, code, texts["stdout"], texts["stderr"])


def current_jobs():
    """What the panel shows: running jobs and those that ended within the last minute."""
    jobs = []
    for path in JOBS.glob("*.json"):
        try:
            job, age = json.loads(path.read_text()), time.time() - path.stat().st_mtime
        except (OSError, ValueError):
            continue
        if age > (15 if job["state"] == "running" else 60):
            path.unlink(missing_ok=True)
            path.with_suffix(".cancel").unlink(missing_ok=True)
        else:
            jobs.append(job)
    return sorted(jobs, key=lambda job: job["started"])


def allowed(url, *sites):
    # Browsers never produce these; programs disagree on which site such an address means.
    if not isinstance(url, str) or re.search(r"[\\\s\x00-\x1f\x7f]", url):
        return False
    try:
        parts = urlsplit(url)
        parts.port  # raises if the port or host is malformed
    except (ValueError, TypeError, AttributeError):
        return False
    return parts.scheme in ("http", "https") and on_site(url, *(sites or SITES))


def clean_settings(given):
    """The known settings with values of the right type; anything else falls back to the default."""
    given = given if isinstance(given, dict) else {}
    settings = {name: given[name] if isinstance(given.get(name), bool) else default
                for name, default in SETTINGS.items()}
    languages = given.get("languages")
    settings["languages"] = [l for l in languages if isinstance(l, str) and re.fullmatch("[a-z]{2,3}", l)][:5] \
        if isinstance(languages, list) else []
    # {kind: "cut" or "mute"}; kinds left alone are not in it.
    segments = given.get("segments", {"sponsor": "cut"})
    settings["segments"] = {kind: segments[kind] for kind in SEGMENTS
                            if segments.get(kind) in ("cut", "mute")} if isinstance(segments, dict) else {}
    return settings


def clean_trim(given):
    """The part to keep as {start, end, duration} in seconds (end and duration may be None), or None for everything.

    Raises ValueError if it makes no sense.
    """
    if given is None:
        return None
    if not isinstance(given, dict):
        raise ValueError
    trim = {}
    for name in ("start", "end", "duration"):
        value = given.get(name)
        if value is not None and (type(value) not in (int, float) or not 0 <= value < 1e6):
            raise ValueError
        trim[name] = value if value is None else round(value, 3)
    trim["start"] = trim["start"] or 0
    if trim["end"] is not None and trim["end"] <= trim["start"]:
        raise ValueError
    return trim if trim["start"] or trim["end"] is not None else None


# The text travels in an environment variable, so it can never be run as code.
WINDOWS_POPUP = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$icon = New-Object System.Windows.Forms.NotifyIcon
$icon.Icon = [System.Drawing.SystemIcons]::Information
$icon.Visible = $true
$icon.ShowBalloonTip(8000, 'yt-dlp', $env:YTDLP_MENU_TEXT, 'None')
Start-Sleep -Seconds ([int]$env:YTDLP_MENU_SECONDS)
$icon.Dispose()
"""


def notify(text, seconds):
    env = None
    if WINDOWS:
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_POPUP]
        env = {**os.environ, "YTDLP_MENU_TEXT": text, "YTDLP_MENU_SECONDS": str(seconds)}
    elif shutil.which("kdialog"):
        command = ["kdialog", "--title", "yt-dlp", "--passivepopup", html.escape(text), str(seconds)]
    elif shutil.which("notify-send"):
        command = ["notify-send", "--app-name=yt-dlp", f"--expire-time={seconds * 1000}", "yt-dlp", html.escape(text)]
    else:
        return
    # Not waited for: showing the popup must not hold up the download.
    subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **QUIET)


def ask_folder(start, title="Save download in"):
    """Let the user pick a folder: None if cancelled, start if there is no dialog program."""
    if WINDOWS:
        try:
            import tkinter
            from tkinter import filedialog
        except ImportError:
            return start
        window = tkinter.Tk()
        window.withdraw()
        window.attributes("-topmost", True)
        chosen = filedialog.askdirectory(parent=window, title=title, initialdir=start)
        window.destroy()
        return os.path.normpath(chosen) if chosen else None
    if shutil.which("kdialog"):
        command = ["kdialog", "--title", title, "--getexistingdirectory", start]
    elif shutil.which("zenity"):
        command = ["zenity", "--file-selection", "--directory", f"--title={title}", f"--filename={start}/"]
    else:
        return start
    dialog = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    return dialog.stdout.strip("\n") or None if dialog.returncode == 0 else None


def on_site(url, *sites):
    host = urlsplit(url).hostname or ""
    return any(host == site or host.endswith("." + site) for site in sites)


def ytdlp_command(url):
    """Pick the yt-dlp to run.

    Reddit, Instagram and TikTok refuse clients that do not impersonate a browser, which only
    the standalone build can do. Everything else uses the zipapp, which starts faster, but only
    from an unpacked copy: packed, it recompiles itself on every run (1 s).

    The copy is named after the zipapp's timestamp and size, so "yt-dlp -U" leads to a fresh one.
    """
    if on_site(url, "reddit.com", "redd.it", "instagram.com", "tiktok.com") and shutil.which("yt-dlp-standalone"):
        return [shutil.which("yt-dlp-standalone")]
    exe = shutil.which("yt-dlp")
    if WINDOWS:
        return [exe]
    try:
        if not zipfile.is_zipfile(exe):
            return [exe]
        stat = os.stat(exe)
        copy = CACHE / f"{stat.st_mtime_ns}-{stat.st_size}"
        if not copy.is_dir():
            CACHE.mkdir(parents=True, exist_ok=True)
            old = list(CACHE.iterdir())
            new = tempfile.mkdtemp(dir=CACHE)
            with zipfile.ZipFile(exe) as archive:
                archive.extractall(new)
            compileall.compile_dir(new, quiet=2)
            os.rename(new, copy)
            for path in old:
                shutil.rmtree(path, ignore_errors=True)
        return [sys.executable, str(copy / "__main__.py")]
    except (OSError, zipfile.BadZipFile):
        return [exe]


def firefox_profile():
    """Profile of the Firefox that started this helper, else the default profile."""
    pid = os.getppid()
    while pid > 1:
        try:
            for fd in os.scandir(f"/proc/{pid}/fd"):
                target = Path(os.path.realpath(fd.path))
                if target.name in ("places.sqlite", "cookies.sqlite"):
                    return target.parent
            pid = int(re.search(r"^PPid:\s+(\d+)", Path(f"/proc/{pid}/status").read_text(), re.M)[1])
        except OSError:
            break
    for base in FIREFOX_DIRS:
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(base / "profiles.ini")
        for section in ini.values():
            if section.name.startswith("Install") and "Default" in section:
                return base / section["Default"]
    return None


def firefox_prefs(profile):
    """The browser.download.* settings changed from their defaults."""
    try:
        text = (Path(profile) / "prefs.js").read_text()
    except OSError:
        return {}
    prefs = {}
    for name, value in re.findall(r'^user_pref\("browser\.download\.(\w+)", (.*)\);$', text, re.M):
        try:
            prefs[name] = json.loads(value)
        except ValueError:
            pass
    return prefs


def user_folder(name, fallback):
    if WINDOWS:
        value = {"DOWNLOAD": "{374DE290-123F-4565-9164-39C4925E467B}", "DESKTOP": "Desktop"}[name]
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as key:
                return winreg.QueryValueEx(key, value)[0]
        except OSError:
            return str(HOME / fallback)
    out = subprocess.run(["xdg-user-dir", name], capture_output=True, text=True).stdout.strip()
    if out and Path(out) != HOME:
        return out
    # Not configured: xdg-user-dir then answers with the home folder itself.
    (HOME / fallback).mkdir(exist_ok=True)
    return str(HOME / fallback)


def firefox_folder(prefs):
    """Where Firefox saves downloads, or would suggest to."""
    folder = user_folder("DOWNLOAD", "Downloads")
    choice = prefs.get("folderList", 1)
    if choice == 0:
        folder = user_folder("DESKTOP", "Desktop")
    elif choice == 2 and os.path.isdir(prefs.get("dir", "")):
        folder = prefs["dir"]
    return folder


def folder_problem(folder):
    """What keeps downloads from being saved in this folder, or None."""
    if not isinstance(folder, str) or not os.path.isabs(folder) or not os.path.isdir(folder):
        return f"The download folder {folder} was not found. Choose another one in the panel’s settings."
    if not os.access(folder, os.W_OK):
        return f"Files cannot be saved in {folder}. Choose another folder in the panel’s settings."
    return None


def choose_folder(current):
    """Let the user pick the folder for all downloads; without one in the reply, nothing was chosen."""
    if not WINDOWS and not shutil.which("kdialog") and not shutil.which("zenity"):
        return {"ok": False, "error": "Choosing a folder needs kdialog or zenity. Please install one of them."}
    start = current if not folder_problem(current) else firefox_folder(firefox_prefs(firefox_profile() or ""))
    chosen = ask_folder(start, "Folder for all downloads")
    problem = chosen and folder_problem(chosen)
    return {"ok": False, "error": problem} if problem else {"ok": True, "folder": chosen}


def target_folder(profile):
    """Where Firefox would save a download, asking if it would; None if the user cancels."""
    prefs = firefox_prefs(profile)
    folder = firefox_folder(prefs)
    if prefs.get("useDownloadDir", True):
        return folder
    recent = LAST_FOLDER.read_text() if LAST_FOLDER.exists() else prefs.get("lastDir", "")
    chosen = ask_folder(recent if os.path.isdir(recent) else folder)
    if chosen is None:
        return None
    LAST_FOLDER.write_text(chosen)
    return chosen


def stamp(seconds):
    """A time for file names, such as 1m03.5s; colons are not allowed on Windows."""
    if seconds is None:
        return "end"
    minutes, rest = divmod(seconds, 60)
    hours, minutes = divmod(int(minutes), 60)
    rest = f"{rest:06.3f}".rstrip("0").rstrip(".")
    return (f"{hours}h{minutes:02}" if hours else f"{minutes}") + f"m{rest}s"


def cut_locally(trim):
    """Whether to download everything and cut it here.

    Sites send a part of a video at little more than playing speed, but the whole file at full speed.
    """
    if not trim or not trim["duration"]:
        return False
    length = (trim["end"] or trim["duration"]) - trim["start"]
    return length > 180 and length * 4 >= trim["duration"]


def segments_to(action, url, mode, settings, trim):
    """The kinds of SponsorBlock segments to cut or mute in this download."""
    if trim or mode in ANIMATIONS or not settings["skipSponsors"] or not on_site(url, "youtube.com", "youtu.be"):
        return []
    return [kind for kind, chosen in settings["segments"].items() if chosen == action]


def ytdlp_arguments(url, mode, settings, trim):
    animation = mode in ANIMATIONS
    arguments = HIGHEST if mode == "mp4" and settings["highest"] else MODES[mode]
    arguments = [*arguments]
    if mode == "mp3" and settings["bestAudio"]:
        arguments += ["--audio-quality", "0"]
    if settings["cover"] and not animation:
        arguments += ["--embed-metadata", "--embed-thumbnail"]
    if trim:
        # Subtitles and sponsor times belong to the whole video, so they are left out here.
        if not cut_locally(trim):
            end = trim["end"] if trim["end"] is not None else "inf"
            arguments += ["--download-sections", f"*{trim['start']}-{end}"]
            if settings["exactCuts"] and not animation and mode != "mp3":
                arguments += ["--force-keyframes-at-cuts"]
    else:
        if animation:
            arguments += ["--match-filters", f"duration<=?{MAX_ANIMATION} & !is_live"]
        elif settings["subtitles"] and settings["languages"] and mode != "mp3":
            arguments += ["--embed-subs", "--sub-langs", ",".join(f"{l}.*" for l in settings["languages"])]
        if cuts := segments_to("cut", url, mode, settings, trim):
            arguments += ["--sponsorblock-remove", ",".join(cuts)]
            if settings["exactCuts"] and mode != "mp3":
                arguments += ["--force-keyframes-at-cuts"]
        if mutes := segments_to("mute", url, mode, settings, trim):
            # yt-dlp cannot mute; it only reports where the segments are once everything else is cut.
            arguments += ["--sponsorblock-mark", ",".join(mutes), "--no-embed-chapters",
                          "--print", "after_move:chapters:%(chapters)j"]
    part = f" ({stamp(trim['start'])}-{stamp(trim['end'])})" if trim else ""
    if trim:
        # yt-dlp lets ffmpeg fetch parts and does not pass on its progress.
        arguments += ["--downloader-args", "ffmpeg:-progress pipe:2 -nostats"]
    return arguments + ["-o", f"%(title).{100 if WINDOWS else 180}B{part} [%(id)s].%(ext)s"]


def number(text):
    try:
        return float(text)
    except ValueError:  # "NA" or "N/A"
        return None


def progress_reader(job, length):
    """Picks yt-dlp's progress lines out of its output; length is that of a trimmed part, if known."""
    def read(line):
        if line.startswith("progress:"):
            status, done, total, estimate, codec = line.removeprefix("progress:").split("|")
            done, total = number(done), number(total) or number(estimate)
            if status == "finished":
                job.update(stage="Finishing", percent=None)
            elif status == "downloading":
                job.update(stage="Downloading sound" if codec == "none" else "Downloading",
                           percent=min(100, 100 * done / total) if done is not None and total else None)
            return True
        if line.startswith("title:"):
            job.update(title=json.loads(line.removeprefix("title:")))
            return True
        # ffmpeg's progress
        match = re.fullmatch(r"(\w+)=\s*(\S*)", line)
        if match and match[1] == "out_time_us":
            seconds = number(match[2])
            job.update(stage="Downloading",
                       percent=min(100, max(0, seconds / 1e4 / length)) if seconds is not None and length else None)
        return bool(match)
    return read


def run_ytdlp(job, url, arguments, folder, length, *extra, info=None):
    # IPv4 only: where IPv6 is broken (common on VPNs), yt-dlp waits 8 s for each attempt to time out.
    run = job.run(
        [*ytdlp_command(url), *arguments, "--force-ipv4", "--encoding", "utf-8",
         "--no-playlist", "-P", folder, "--no-simulate",
         "--progress", "--newline", "--progress-delta", "0.5", "--progress-template",
         "download:progress:%(progress.status)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s"
         "|%(progress.total_bytes_estimate)s|%(info.vcodec)s",
         "--print", "before_dl:title:%(title)j",
         "--print", "before_dl:about:%(.{title,artists,track,uploader,categories})j", "--print", "after_move:file:%(filepath)s", *extra,
         *(["--load-info-json", info] if info else ["--", url])],
        progress_reader(job, length))
    with LOG.open("a", encoding="utf-8") as log:
        log.write(f"{url} {' '.join([*arguments, *extra])}\nexit code {run.returncode}\n{run.stdout}{run.stderr}\n")
    return run


def printed(run, name):
    """What yt-dlp printed under this name, one entry per file; titles may contain other line separators."""
    return [line.removeprefix(f"{name}:") for line in run.stdout.split("\n") if line.startswith(f"{name}:")]


def marked_ranges(run, kinds):
    """The [start, end] times in seconds of the marked segments of these kinds."""
    ranges = []
    for line in printed(run, "chapters"):
        try:
            chapters = json.loads(line)
        except ValueError:  # "NA": the video has none
            continue
        for c in chapters or []:
            if set(c.get("categories", ())) & set(kinds):
                # The site's rounded length can fall just short of the real end.
                last = 5 if c is chapters[-1] else 0
                ranges.append([float(c["start_time"]), float(c["end_time"]) + last])
    return ranges


def newest_release(repo):
    """The address of a GitHub repository's newest release, which ends in its version, or "" if there is none."""
    page = urllib.request.Request(f"https://github.com/{repo}/releases/latest", method="HEAD")
    try:
        with urllib.request.urlopen(page, timeout=6) as response:
            return response.url
    except OSError:
        return ""


def newest_version():
    """The newest yt-dlp that update_ytdlp() could install, or "" if that cannot be found out."""
    try:
        if WINDOWS:
            # winget often gets new versions a few days late.
            text = subprocess.run(["winget", "show", "--exact", "--id", "yt-dlp.yt-dlp", "--source", "winget",
                                   "--disable-interactivity"], stdin=subprocess.DEVNULL, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=15, **QUIET).stdout
        else:
            text = newest_release("yt-dlp/yt-dlp")
    except (OSError, subprocess.TimeoutExpired):
        return ""
    match = re.search(r"\b\d{4}\.\d{1,2}\.\d{1,2}(\.\d+)?\b", text)
    return match[0] if match else ""


def newer(version, than):
    def key(text):
        return [int(part) for part in re.findall(r"\d+", text)]
    return bool(version and than) and key(version) > key(than)


def version_status():
    found = {}
    check = threading.Thread(target=lambda: found.update(newest=newest_version()))
    check.start()
    version = installed_version()
    check.join()
    newest = found.get("newest", "")
    return {"version": version, "newest": newest, "outdated": newer(newest, version)}


def extension_status(version):
    """Whether a newer version of the extension than this one has been released."""
    if not isinstance(version, str) or not re.fullmatch(r"\d+(\.\d+){0,3}", version):
        return {"ok": False, "error": "Unknown version."}
    newest = re.search(r"/tag/v(\d+(\.\d+){0,3})$", newest_release(REPO))
    if not newest:
        return {"ok": False, "error": "Could not check GitHub"}
    return {"ok": True, "newest": newest[1], "outdated": newer(newest[1], version)}


def ytdlp_version(command):
    try:
        run = subprocess.run([*command, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             timeout=30, **QUIET)
        return run.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def errors_of(run):
    return [line for line in run.stderr.splitlines() if line.startswith("ERROR")]


def worked(run):
    """Whether yt-dlp saved what there is. In posts with pictures and videos, it reports each picture as an error."""
    errors = errors_of(run)
    return run.returncode == 0 or bool(errors and printed(run, "file") and all(NO_VIDEO in line for line in errors))


def fetch(job, url, arguments, folder, cookies, length):
    """Run yt-dlp, retrying once; raises Failed if that does not help."""
    # Cookies first: on VPN addresses bot checks block anonymous requests.
    extra = ["--cookies-from-browser", "firefox"] if cookies else []
    run = run_ytdlp(job, url, arguments, folder, length, *extra)
    if picture := REDDIT_PICTURE.search(run.stderr):
        return fetch_gif(job, url, arguments, folder, extra, picture[1])
    first = run
    silent = "unable to obtain file audio codec" in run.stderr
    pictures = any(NO_VIDEO in line or "There is no video in this post" in line for line in errors_of(run))
    # Asking again right away only prolongs this.
    refused = on_site(url, "instagram.com", "tiktok.com") and "HTTP Error 429" in run.stderr
    if not worked(run) and not silent and not pictures and not refused and cookies:
        if not job.position:
            notify("Download failed, retrying without cookies", 4)
        job.update(stage="Trying again", percent=None)
        run = run_ytdlp(job, url, arguments, folder, length)
        if picture := REDDIT_PICTURE.search(run.stderr):
            return fetch_gif(job, url, arguments, folder, [], picture[1])
    if worked(run):
        return run
    if silent:
        raise Failed(SILENT)
    if pictures and on_site(url, "instagram.com"):
        raise Failed("This post has no video, only pictures.")
    if refused:
        raise Failed("The site refuses more requests for now, which is common without a login. "
                     + ("Log in to it in Firefox, or wait a while if you are." if cookies else
                        "Turn on “Use my Firefox logins” in the panel’s settings."), f" (log: {LOG})")
    elif not cookies and re.search(r"cookies|sign in|log ?in|blocked", run.stderr, re.I):
        raise Failed("The site wants a login. Turn on “Use my Firefox logins” in the panel’s settings.")
    # The try with cookies says more than the anonymous one, which often just asks to sign in.
    errors = errors_of(first)
    if on_site(url, "instagram.com", "tiktok.com") and any("--cookies" in line for line in errors):
        raise Failed("The site wants a login. Log in to it in Firefox and try again. If you are, your account may not "
                     "have access.", f" (log: {LOG})")
    advice = (" A newer yt-dlp is available: updating it in the panel’s settings may help."
              if not job.position and version_status()["outdated"] else "")
    raise Failed(f"Download failed.{advice} {errors[-1] if errors else ''}", f" (log: {LOG})")


def fetch_gif(job, url, arguments, folder, extra, ending):
    """Like fetch, for a post with a GIF that Reddit hosts itself. It is saved as it is, whole and as a .gif file."""
    if ending.lower() != "gif":
        raise Failed("This post has no video, only a picture.")
    if "mp3" in arguments:
        raise Failed(SILENT)
    # Only the file name is kept: the other arguments are for videos.
    run = run_ytdlp(job, url, ["-f", "b", *arguments[arguments.index("-o"):]], folder, None,
                    "--add-headers", "Accept:*/*", *extra)
    if not worked(run):
        errors = errors_of(run)
        raise Failed(f"The GIF could not be downloaded. {errors[-1] if errors else ''}", f" (log: {LOG})")
    return run


def fail(job, text, popup_only=""):
    job.end("failed", text)
    notify(text + popup_only, 15)


def fetch_media(job, url, arguments, folder, length, media):
    """Like fetch, but with the file addresses that the page already had, so that yt-dlp need not ask the site."""
    info = Path(folder) / "info.json"
    # Without "webpage_url", which yt-dlp would ask after all if this fails.
    info.write_text(json.dumps({
        "id": media["id"], "title": media["title"], "duration": media["duration"],
        "extractor": "Instagram", "extractor_key": "Instagram",
        "formats": [{"format_id": str(-place), "quality": -place, "url": address, "ext": "mp4",
                     "http_headers": {"Referer": "https://www.instagram.com/"}}
                    for place, address in enumerate(media["addresses"])],
    }))
    run = run_ytdlp(job, url, arguments, folder, length, info=str(info))
    if run.returncode:
        raise Failed(SILENT if "unable to obtain file audio codec" in run.stderr
                     else "The video in the page could not be downloaded. Reload the page and try again.", f" (log: {LOG})")
    return run


def fetch_either(job, url, arguments, folder, cookies, length, media):
    """Asks the site first if there is a login, since that can give more; otherwise takes what the page has."""
    ways = [lambda: fetch(job, url, arguments, folder, cookies, length),
            lambda: fetch_media(job, url, arguments, folder, length, media)]
    asked_first = cookies and media["loggedIn"]
    first, second = ways if asked_first else reversed(ways)
    try:
        return first()
    except Failed as error:
        if str(error) == SILENT:
            raise
        job.update(stage="Trying again", percent=None)
        try:
            return second()
        except Failed:
            if asked_first:
                raise error
            raise


def clean_media(url, given):
    """Where the page says that the video is; None unless all of it is as expected."""
    if not isinstance(given, dict) or not on_site(url, "instagram.com"):
        return None
    addresses, name, title = given.get("addresses"), given.get("id"), given.get("title")
    if not isinstance(addresses, list) or not 1 <= len(addresses) <= 4 or not all(
            allowed(a, "cdninstagram.com", "fbcdn.net") and a.startswith("https://") for a in addresses):
        return None
    if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,60}", name, re.A) or not isinstance(title, str):
        return None
    length = given.get("duration")
    return {"addresses": addresses, "id": name, "title": re.sub(r"[\x00-\x1f\x7f]", " ", title)[:200],
            "duration": length if isinstance(length, (int, float)) and 0 < length < math.inf else None,
            "loggedIn": given.get("loggedIn") is True}


def convert(job, video, mode, any_size):
    """Convert a video to a small GIF or animated WebP beside it; returns its path.

    One over SIZE_LIMIT is made again in lower quality, unless any_size is set.
    """
    draft, smaller = video.with_suffix(f".draft.{mode}"), video.with_suffix(".small.gif")
    full_size = 0
    for share, arguments in ANIMATIONS[mode]:
        # Saves the time for what would clearly be too big as well.
        if full_size * share * 0.9 > SIZE_LIMIT and share != ANIMATIONS[mode][-1][0]:
            continue
        run_ffmpeg(job, "-t", str(MAX_ANIMATION), "-i", str(video), "-an", *arguments, str(draft))
        if mode == "gif" and shutil.which("gifsicle"):
            run = job.run(["gifsicle", "-O3", "--lossy=80", str(draft), "-o", str(smaller)])
            if run.returncode == 0 and 0 < smaller.stat().st_size < draft.stat().st_size:
                smaller.replace(draft)
        if any_size or draft.stat().st_size <= SIZE_LIMIT:
            break
        full_size = draft.stat().st_size / share
    return draft.replace(video.with_suffix(f".{mode}"))


def from_gif(job, file, mode, trim, any_size):
    """Turn a downloaded GIF into what was asked for; returns its path."""
    if mode == "gif" and not trim and (any_size or file.stat().st_size <= SIZE_LIMIT):
        return file
    length = playing_time(file)
    if trim and 0 < length <= trim["start"]:
        raise Failed("The start is after the end of the GIF.")
    if mode in ANIMATIONS and not trim and length > MAX_ANIMATION + 0.05:
        raise Failed(f"The GIF is longer than {MAX_ANIMATION} seconds. Trim it in the panel first.")
    # The times come after the input, since GIFs cannot be searched reliably.
    times = ["-ss", str(trim["start"])] if trim else []
    if trim and trim["end"] is not None:
        times += ["-to", str(trim["end"])]
    if mode in ANIMATIONS:
        if not trim:
            return convert(job, file, mode, any_size)
        # Without loss, as this is converted once more.
        part = file.with_suffix(".mkv")
        run_ffmpeg(job, "-i", str(file), *times, "-c:v", "ffv1", str(part))
        return convert(job, part, mode, any_size)
    # Most players need even sizes and this pixel format.
    share = "min(1,720/min(iw,ih))" if mode == "mp4-720" else "1"
    video = file.with_suffix(".mp4")
    run_ffmpeg(job, "-i", str(file), *times, "-vf", f"scale='max(2,trunc(iw*{share}/2)*2)':'max(2,trunc(ih*{share}/2)*2)'",
               "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(video))
    return video


def cut(job, video, trim, exact):
    """Cut a complete download down to the chosen part; returns its path."""
    part = video.with_name(f"part{video.suffix}")
    end = ["-to", str(trim["end"])] if trim["end"] is not None else []
    # Without re-encoding, players skip the few frames before the start by a mark in the file.
    codec = ["-c:v:0", "libx264", "-crf", "18", "-preset", "veryfast"] if exact and video.suffix != ".mp3" else []
    run_ffmpeg(job, "-ss", str(trim["start"]), *end, "-i", str(video), "-map", "0:v?", "-map", "0:a?",
               "-c", "copy", *codec, str(part))
    return part.replace(video)


def mute(job, file, ranges, best):
    """Silence these times in a file; the picture is left as it is. Returns its path."""
    quiet = file.with_name(f"quiet{file.suffix}")
    when = "+".join(f"between(t,{start:.3f},{end:.3f})" for start, end in ranges)
    codec = ["libmp3lame", "-q:a", "0" if best else "5"] if file.suffix == ".mp3" else ["aac", "-b:a", "192k"]
    run_ffmpeg(job, "-i", str(file), "-map", "0", "-dn", "-c", "copy", "-af", f"volume=0:enable='{when}'",
               "-c:a", *codec, str(quiet))
    return quiet.replace(file)


def run_ffmpeg(job, *arguments):
    # A crafted video must not make ffmpeg open anything but itself.
    job.run(["ffmpeg", "-v", "error", "-y", "-protocol_whitelist", "file", *arguments]).check_returncode()


def artist_of(run, url):
    """The artist to put before a song's title, or "" if it is no song or the title has the artist already."""
    try:
        about = json.loads(printed(run, "about")[0])
        title, music_site = about["title"], on_site(url, "music.youtube.com")
        if not on_site(url, *SITE_NAMES["youtube"]) or not (music_site or "Music" in (about.get("categories") or [])):
            return ""
        # YouTube also credits songs that only play in the background; then the track is not what the title says.
        artists = about.get("artists") or []
        if (about.get("track") or "").casefold() not in title.casefold():
            artists = []
        in_parts = re.search(r"\s[-–—|]\s|:\s", title)
        uploader = re.sub(r"( - Topic|VEVO)$", "", about.get("uploader") or "")
        if not artists and music_site and not in_parts and uploader not in ("Release", "Various Artists"):
            artists = [uploader]
        if artists and in_parts and artists[0].casefold() in title.casefold():
            return ""
        return ", ".join(artists[:3])
    except (IndexError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def deliver(path, folder, title_only, prefix="", artist=""):
    """Move a finished file to the download folder; returns where it went."""
    if artist:
        # File names can have 255 bytes, and paths on Windows 260 characters.
        room = min(60, (160 if WINDOWS else 240) - len((prefix + path.name).encode()))
        artist = safe_name(artist, room)
        prefix += f"{artist} - " if artist else ""
    name = prefix + path.name
    if not title_only:
        return shutil.move(path, Path(folder) / name)
    # Different videos can share a title, so an existing file is never replaced.
    stem = prefix + re.sub(r" \[[^\[\]]*\]$", "", path.stem)
    target, number = Path(folder) / f"{stem}{path.suffix}", 2
    while target.exists():
        target, number = Path(folder) / f"{stem} ({number}){path.suffix}", number + 1
    return shutil.move(path, target)


@contextlib.contextmanager
def stats_lock():
    """Keeps downloads that end at the same moment from overwriting each other's numbers."""
    lock = STATS.with_suffix(".lock")
    for _ in range(100):
        try:
            lock.mkdir(parents=True)
            break
        except OSError:
            time.sleep(0.05)
    # After five seconds, the lock is one that a crash left behind.
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.rmdir()


def read_stats():
    """Only totals, without anything that tells which videos they were."""
    empty = {"since": time.time(), "kinds": {}, "sites": {}, "biggest": 0, "seconds": 0}
    try:
        stats = json.loads(STATS.read_text())
        return {name: stats[name] for name in empty}
    except (OSError, ValueError, KeyError, TypeError):
        return empty


def playing_time(path):
    """In seconds, or 0 if it cannot be found out."""
    try:
        run = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries", "format=duration",
                              "-of", "csv=p=0", str(path)],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, **QUIET)
        return number(run.stdout.strip()) or 0
    except (OSError, subprocess.TimeoutExpired):
        return 0


def count(url, mode, paths):
    """Add finished files to the statistics on this PC."""
    kind = KINDS[mode]
    site = next(name for name, hosts in SITE_NAMES.items() if on_site(url, *hosts))
    sizes = [os.path.getsize(path) for path in paths]
    seconds = sum(map(playing_time, paths)) if kind in ("video", "audio") else 0
    with stats_lock():
        stats = read_stats()
        for group, name in (("kinds", kind), ("sites", site)):
            files, size = stats[group].get(name, (0, 0))
            stats[group][name] = [files + len(sizes), size + sum(sizes)]
        stats["biggest"] = max(stats["biggest"], *sizes)
        stats["seconds"] += seconds
        draft = STATS.with_suffix(".new")
        draft.write_text(json.dumps(stats))
        draft.replace(STATS)


def reset_stats():
    with stats_lock():
        STATS.unlink(missing_ok=True)
    return {"ok": True, **read_stats()}


def videos_text(number):
    return f"{number} video{'' if number == 1 else 's'}"


def size_text(size):
    if size >= 999_950_000:
        return f"{size / 1e9:.1f} GB"
    return f"{size / 1e6:.1f} MB" if size >= 999_500 else f"{max(1, round(size / 1000))} KB"


def remove_leftovers(folder):
    """Delete this helper's own temporary folders that a crash or shutdown left behind over a week ago."""
    for path in Path(folder).glob(f"{WORK_PREFIX}*"):
        try:
            if path.is_dir() and not path.is_symlink() and time.time() - path.stat().st_mtime > 7 * 86400:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def download(job, url, mode, profile, options):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    folder = options["folder"] or target_folder(profile)
    if folder is None:
        raise Cancelled
    # Only for this user: it shows what was downloaded.
    LOG.unlink(missing_ok=True)
    LOG.touch(mode=0o600)
    remove_leftovers(folder)
    if options["playlist"]:
        download_playlist(job, url, mode, folder, options["settings"])
        return
    trim = options["trim"]
    notify(f"Downloading {'part of ' if trim else ''}{LABELS.get(mode, '')}{url}", 4)
    done = save(job, url, mode, folder, options["settings"], trim, media=options["media"])
    size = size_text(sum(map(os.path.getsize, done)))
    job.end("done", f"Finished, {size}")
    notify(f"Finished: {os.path.basename(done[-1])}" + (f" ({size})" if mode in ANIMATIONS else ""), 8)


def save(job, url, mode, folder, settings, trim=None, prefix="", media=None, page=None):
    """Download the video or videos at this address into the folder; returns the files.

    page is where the user is, if that is another address of the same video.
    """
    animation = mode in ANIMATIONS
    if animation and trim:
        trim["end"] = min(trim["end"] or math.inf, trim["start"] + MAX_ANIMATION)
    end = trim and (trim["end"] or trim["duration"])
    length = end - trim["start"] if end else None
    arguments = ytdlp_arguments(url, mode, settings, trim)
    mutes = segments_to("mute", url, mode, settings, trim)
    name = {"gif": "GIF", "webp": "animated WebP"}.get(mode)
    # Beside the target, so that finished files only need renaming; animations are small.
    with tempfile.TemporaryDirectory(prefix=WORK_PREFIX, dir=None if animation else folder,
                                     ignore_cleanup_errors=True) as work:
        if media:
            run = fetch_either(job, url, arguments, work, settings["cookies"], length, media)
        else:
            run = fetch(job, url, arguments, work, settings["cookies"], length)
        files = [Path(file) for file in printed(run, "file")]
        if not files:
            raise Failed(f"No {name} made: the video is live or longer than {MAX_ANIMATION} seconds. "
                         "Trim it in the panel first." if name else "Nothing was downloaded.")
        ranges = marked_ranges(run, mutes)
        artist = artist_of(run, page or url)
        done = []
        try:
            if animation:
                job.update(stage=f"Converting to {name}", percent=None)
                notify(f"Converting to {name}", 4)
            for file in files:
                if file.suffix == ".gif":
                    job.update(stage="Converting", percent=None)
                    file = from_gif(job, file, mode, trim, settings["largeAnimations"])
                elif animation:
                    file = convert(job, file, mode, settings["largeAnimations"])
                elif cut_locally(trim):
                    job.update(stage="Trimming", percent=None)
                    file = cut(job, file, trim, settings["exactCuts"])
                elif ranges:
                    job.update(stage="Muting", percent=None)
                    file = mute(job, file, ranges, settings["bestAudio"])
                if job.cancelled:
                    raise Cancelled
                done.append(deliver(file, folder, settings["titleOnly"], prefix, artist))
        except (OSError, subprocess.CalledProcessError) as error:
            detail = getattr(error, "stderr", None) or str(error)
            with LOG.open("a", encoding="utf-8") as log:
                log.write(f"processing failed\n{detail}\n")
            raise Failed(f"The download could not be {'converted' if animation else 'finished'}.", f" (log: {LOG})")
    try:
        count(url, mode, done)
    except Exception as error:  # The download itself has worked, so this must not make it look failed.
        with LOG.open("a", encoding="utf-8") as log:
            log.write(f"not counted in the statistics: {error!r}\n")
    return done


def playlist_of(url):
    """The id of the YouTube playlist in an address, or None. Mixes are left out: YouTube makes them up endlessly."""
    if not on_site(url, "youtube.com"):
        return None
    playlist = parse_qs(urlsplit(url).query).get("list", [""])[0]
    if not re.fullmatch(r"[\w-]{2,64}", playlist, re.A) or re.match("RD(?!CLAK)", playlist):
        return None
    return playlist


def playlist_contents(run, playlist, cookies):
    """The title of a playlist, its videos as {id: length or None}, the cookie arguments that worked and {id: title}.

    The function run starts a command, like subprocess.run with captured text.
    """
    url = f"https://www.youtube.com/playlist?list={playlist}"
    for extra in ([["--cookies-from-browser", "firefox"]] if cookies else []) + [[]]:
        try:
            data = json.loads(run([*ytdlp_command(url), "--flat-playlist", "--dump-single-json", "--force-ipv4",
                                   "--encoding", "utf-8", *extra, "--", url]).stdout)
            entries = [entry for entry in data["entries"] if entry
                       and re.fullmatch(r"[\w-]{11}", str(entry.get("id")), re.A)
                       and entry.get("title") not in ("[Private video]", "[Deleted video]")]
            videos = {entry["id"]: number(str(entry.get("duration"))) for entry in entries}
            titles = {entry["id"]: str(entry.get("title") or "") for entry in entries}
        except (ValueError, KeyError, TypeError):
            continue
        if videos:
            return str(data.get("title") or "Playlist"), videos, extra, titles
    raise Failed("The playlist could not be read. If it is private, turn on “Use my Firefox logins” in the settings.",
                 f" (log: {LOG})")


def estimate(playlist, settings):
    """Roughly how large a playlist will be, from the lengths of its videos and the real size of a few of them."""
    def run(command):
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=60, **QUIET)

    def measure(video):
        url = f"https://www.youtube.com/watch?v={video}"
        try:
            size, length = map(number, run([
                *ytdlp_command(url), *(HIGHEST if settings["highest"] else MODES["mp4"]), "--force-ipv4", "--no-playlist",
                "--print", "%(filesize,filesize_approx)s %(duration)s", *cookies, "--", url]).stdout.split())
            return (size, length) if size and length else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    _, videos, cookies, _ = playlist_contents(run, playlist, settings["cookies"])
    known = [video for video, length in videos.items() if length]
    if not known:
        return {"videos": len(videos)}
    seconds = sum(videos[video] for video in known) / len(known) * len(videos)
    # Spread over the whole playlist, and at the same time, since each takes some seconds.
    count = min(4, len(known))
    with ThreadPoolExecutor(count) as pool:
        sizes = list(filter(None, pool.map(measure, [known[(2 * i + 1) * len(known) // (2 * count)] for i in range(count)])))
    # yt-dlp makes mp3s with a variable bit rate: about 130 kbit/s, or 245 in the best quality.
    result = {"videos": len(videos), "mp3": seconds * (245_000 if settings["bestAudio"] else 130_000) / 8}
    if sizes:
        result["mp4"] = seconds * sum(size for size, _ in sizes) / sum(length for _, length in sizes)
    return result


def estimate_playlist(message):
    playlist = playlist_of(message["url"]) if allowed(message.get("url")) else None
    if not playlist or not shutil.which("yt-dlp"):
        return {"ok": False}
    try:
        return {"ok": True, **estimate(playlist, clean_settings(message.get("settings")))}
    except (Failed, OSError, subprocess.TimeoutExpired):
        return {"ok": False}


def safe_name(text, size):
    """Text of at most this many bytes that every system accepts in file names."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", text).encode()[:max(0, size)].decode(errors="ignore").strip(". ")


def folder_name(title):
    """A title as a folder name that every system accepts."""
    name = safe_name(title, 60 if WINDOWS else 150)
    return f"_{name}" if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name, re.I) else name or "Playlist"


class Collection:
    """Which videos of a playlist are in its folder already, also if the file names do not have their ids."""

    def __init__(self, folder, ending):
        self.folder, self.ending, self.list = folder, ending, folder / ".ytdlp-menu.json"
        try:
            self.names = {key: name for key, name in json.loads(self.list.read_text(encoding="utf-8")).items()
                          if isinstance(name, str)}
        except (OSError, ValueError, AttributeError):
            self.names = {}

    @staticmethod
    def words(text):
        return re.sub(r"[\W_]+", "", text).casefold()

    def has(self, video, title):
        files = {path.name for path in self.folder.glob(f"*.{self.ending}")}
        if self.names.get(f"{video}.{self.ending}") in files or any(n.endswith(f"[{video}].{self.ending}") for n in files):
            return True
        # Files with title-only names from before there was a list: "01 - Title".
        for name in sorted(files - set(self.names.values())):
            old = re.fullmatch(r"\d+ - (.+?)( \(\d+\))?", name.removesuffix(f".{self.ending}"))
            if old and self.words(title) and self.words(title) in (self.words(old[1]), self.words(old[1] + (old[2] or ""))):
                self.add(video, name)
                return True
        return False

    def add(self, video, name):
        self.names[f"{video}.{self.ending}"] = name
        draft = self.list.with_suffix(".new")
        try:
            draft.write_text(json.dumps(self.names, ensure_ascii=False, indent=0), encoding="utf-8")
            draft.replace(self.list)
            if WINDOWS:
                subprocess.run(["attrib", "+h", str(self.list)], capture_output=True, **QUIET)
        except OSError as error:  # The video itself is there.
            with LOG.open("a", encoding="utf-8") as log:
                log.write(f"could not write {self.list}: {error}\n")


def download_playlist(job, page, mode, folder, settings):
    """Download the videos one by one, so that a broken one or cancelling does not affect the finished ones."""
    job.update(stage="Reading the playlist")

    def run(command):
        result = job.run(command)
        with LOG.open("a", encoding="utf-8") as log:
            log.write(f"{command[-1]}\nexit code {result.returncode}\n{result.stderr}\n")
        return result
    title, videos, _, titles = playlist_contents(run, playlist_of(page), settings["cookies"])
    job.update(title=title)
    notify(f"Downloading {videos_text(len(videos))}{' as mp3' if mode == 'mp3' else ''}: {title}", 4)
    folder = Path(folder) / folder_name(title)
    folder.mkdir(exist_ok=True)
    remove_leftovers(folder)
    ending = "mp3" if mode == "mp3" else "mp4"
    collection = Collection(folder, ending)
    done, there, failed, in_a_row = [], 0, 0, 0
    for index, video in enumerate(videos, 1):
        job.position = f"{index} of {len(videos)}"
        # From an earlier time.
        if collection.has(video, titles[video]):
            there += 1
            continue
        job.update(stage="Starting", percent=None)
        try:
            new = save(job, f"https://www.youtube.com/watch?v={video}", mode, folder, settings, page=page,
                       prefix=f"{index:0{max(2, len(str(len(videos))))}} - ")
            collection.add(video, os.path.basename(new[-1]))
            done += new
            in_a_row = 0
        except Failed as error:
            failed, in_a_row, last = failed + 1, in_a_row + 1, error
            # Then it is not the videos: the connection is gone, or the site refuses.
            if in_a_row == 10 or failed == len(videos):
                job.position = ""
                if not any(folder.iterdir()):
                    folder.rmdir()
                raise Failed(f"Stopped after {len(done)} of {videos_text(len(videos))}. {last}", f" (log: {LOG})")
    job.position = ""
    text = f"Finished, {videos_text(len(done))}, {size_text(sum(map(os.path.getsize, done)))}" if done else "Finished, nothing new"
    text += (f", {there} already there" if there else "") + (f", {failed} failed" if failed else "")
    job.end("done", text)
    notify(f"{title}: {text}", 8)


def ytdlp_programs():
    return [path for path in map(shutil.which, ("yt-dlp", "yt-dlp-standalone")) if path]


def installed_version():
    """The version in use, or the older one if the two builds differ."""
    commands = [[path] for path in ytdlp_programs()]
    versions = [None] * len(commands)

    def ask(index):
        versions[index] = ytdlp_version(commands[index])
    threads = [threading.Thread(target=ask, args=(index,)) for index in range(len(commands))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return min(filter(None, versions), default="")


def update_ytdlp(job):
    job.update(stage="Updating")
    before = installed_version()
    if WINDOWS:
        commands = [["winget", "upgrade", "--exact", "--id", "yt-dlp.yt-dlp", "--source", "winget",
                     "--disable-interactivity"]]
    else:
        # These check the downloaded file's checksum before replacing themselves.
        commands = [[path, "-U"] for path in ytdlp_programs()]
        if not all(os.access(path, os.W_OK) for path in ytdlp_programs()):
            job.end("failed", "This yt-dlp belongs to your system, so update it together with the system.")
            return
    problem = None
    for command in commands:
        run = job.run(command)
        # winget's code for "no newer version available"
        if run.returncode not in (0, 0x8A15002B, 0x8A15002B - 2**32):
            lines = (run.stderr.strip() or run.stdout.strip()).splitlines()
            problem = lines[-1] if lines else f"error {run.returncode}"
    after = installed_version()
    if problem:
        job.end("failed", f"The update failed: {problem}")
    elif after == before:
        job.end("done", f"Version {after} is the newest")
    else:
        # Unpacks the new version now instead of during the next download.
        ytdlp_command("")
        job.end("done", f"Updated to version {after}")


def background(job_id, mode, *arguments):
    """The detached process that does one download or update."""
    job = Job(job_id, mode)
    try:
        if mode == "update":
            update_ytdlp(job)
        else:
            url, profile, options = arguments
            download(job, url, mode, profile, json.loads(options))
    except Cancelled:
        job.position = ""
        job.end("cancelled", "Cancelled")
    except Failed as error:
        fail(job, str(error), error.popup_only)
    except Exception as error:
        job.position = ""
        fail(job, f"Something went wrong: {error}")
        raise
    finally:
        job.path.with_suffix(".cancel").unlink(missing_ok=True)


def start(mode, *arguments):
    """Start background() in a process that outlives this host and Firefox itself; returns the job's id."""
    job_id = secrets.token_hex(8)
    command = [sys.executable, "-X", "utf8", os.path.abspath(__file__), "--background", job_id, mode, *arguments]
    silent = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    if WINDOWS:
        try:
            subprocess.Popen(command, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                             **silent)
        except PermissionError:
            # Whatever started Firefox does not let programs outlive it, so this one stops together with Firefox.
            subprocess.Popen(command, **QUIET, **silent)
    else:
        subprocess.Popen(command, start_new_session=True, **silent)
    return job_id


def start_download(message):
    url, mode = message.get("url"), message.get("mode", "mp4")
    if not allowed(url):
        return {"ok": False, "error": "Not a supported video link."}
    if not isinstance(mode, str) or mode not in MODES:
        return {"ok": False, "error": "Unknown download option."}
    options = {"settings": clean_settings(message.get("settings")), "playlist": None,
               "media": clean_media(url, message.get("media")), "folder": message.get("folder")}
    if options["folder"] is not None and (problem := folder_problem(options["folder"])):
        return {"ok": False, "error": problem}
    if message.get("playlist") is True:
        options["playlist"] = playlist_of(url)
        if not options["playlist"] or mode not in ("mp4", "mp3"):
            return {"ok": False, "error": "This playlist cannot be downloaded."}
    try:
        options["trim"] = clean_trim(message.get("trim"))
    except ValueError:
        return {"ok": False, "error": "The start and end times do not fit together."}
    if not shutil.which("yt-dlp"):
        return {"ok": False, "error": "yt-dlp is not installed."}
    return {"ok": True, "id": start(mode, url, str(firefox_profile() or ""), json.dumps(options))}


def update_helper(code):
    """Replace this file by the newer one that came with the extension, after a test whether that one works."""
    number = re.search(r"^HELPER = (\d+)$", code, re.M) if isinstance(code, str) else None
    if not number or int(number[1]) <= HELPER:
        return {"ok": False, "error": "There is no newer downloader."}
    here, new = Path(__file__).resolve(), None
    try:
        handle, new = tempfile.mkstemp(prefix="new-", suffix=".py", dir=here.parent)
        with open(handle, "w", encoding="utf-8", newline="") as file:
            file.write(code)
        question = json.dumps({"action": "status"}).encode()
        run = subprocess.run([sys.executable, "-X", "utf8", new], input=struct.pack("=I", len(question)) + question,
                             capture_output=True, timeout=20, **QUIET)
        if json.loads(run.stdout[4:] or "{}").get("helper") != int(number[1]):
            return {"ok": False, "error": "The new downloader does not start, so the old one was kept."}
        shutil.copymode(here, new)
        os.replace(new, here)
        return {"ok": True}
    except (ValueError, subprocess.TimeoutExpired):
        return {"ok": False, "error": "The new downloader does not start, so the old one was kept."}
    except OSError as error:
        return {"ok": False, "error": f"The downloader could not be updated ({error}). Run the installer again."}
    finally:
        if new:
            Path(new).unlink(missing_ok=True)


def start_update():
    # Downloads in progress still load parts of the version that would be replaced.
    if any(job["state"] == "running" for job in current_jobs()):
        return {"ok": False, "error": "Wait until the running downloads are finished."}
    return {"ok": True, "id": start("update")}


def cancel(job_id):
    if not isinstance(job_id, str) or not re.fullmatch("[0-9a-f]{16}", job_id):
        return {"ok": False, "error": "Unknown download."}
    if (JOBS / f"{job_id}.json").exists():
        (JOBS / f"{job_id}.cancel").touch()
    return {"ok": True}


def answer(message):
    action = message.get("action", "download")
    if action == "download":
        return start_download(message)
    if action == "status":
        return {"ok": True, "jobs": current_jobs(), "helper": HELPER}
    if action == "cancel":
        return cancel(message.get("id"))
    if action == "version":
        return {"ok": True, **version_status()}
    if action == "stats":
        with stats_lock():  # Windows cannot replace a file that is being read.
            return {"ok": True, **read_stats()}
    if action == "reset-stats":
        return reset_stats()
    if action == "estimate":
        return estimate_playlist(message)
    if action == "extension":
        return extension_status(message.get("version"))
    if action == "update":
        return start_update()
    if action == "choose-folder":
        return choose_folder(message.get("folder"))
    if action == "update-helper":
        return update_helper(message.get("code"))
    return {"ok": False, "error": "Unknown request."}


def main():
    if len(sys.argv) > 3 and sys.argv[1] == "--background":
        background(*sys.argv[2:])
        return
    # One message for a download, or many while the panel is open.
    while len(header := sys.stdin.buffer.read(4)) == 4:
        message = json.loads(sys.stdin.buffer.read(struct.unpack("=I", header)[0]))
        reply = answer(message)
        if "action" in message:
            reply["action"] = message["action"]
        data = json.dumps(reply).encode()
        sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
        sys.stdout.buffer.flush()


main()
