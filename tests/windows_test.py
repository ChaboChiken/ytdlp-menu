"""Tests the installed helper and the extension on Windows, in real Firefox. Run by .github/workflows/windows.yml."""
import ctypes, json, os, shutil, stat, struct, subprocess, sys, tempfile, threading, time, traceback, urllib.request, winreg
from pathlib import Path
from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.firefox.service import Service

REPO = Path(__file__).resolve().parent.parent
LOCAL = Path(os.environ["LOCALAPPDATA"])
DOWNLOADS = Path.home() / "Downloads"
LINKS = LOCAL / "Microsoft/WinGet/Links"
UUID = "11111111-2222-3333-4444-555555555555"
VIDEO = "https://www.youtube.com/watch?v="
problems = []


def check(name, passed, detail=""):
    print("PASS" if passed else "FAIL", name, detail, flush=True)
    if not passed:
        problems.append(name)
        print(f"::error::{name}: {str(detail)[:900]}", flush=True)


def note(text):
    print(f"::notice::{text}", flush=True)


def host():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Mozilla\NativeMessagingHosts\ytdlp_menu") as key:
        return json.loads(Path(winreg.QueryValueEx(key, "")[0]).read_text())["path"]


def ask(message):
    """Talk to the installed helper the way Firefox does."""
    data = json.dumps(message).encode()
    run = subprocess.run([host()], input=struct.pack("=I", len(data)) + data, capture_output=True, timeout=90)
    if not run.stdout:
        raise RuntimeError(run.stderr.decode(errors="replace"))
    return json.loads(run.stdout[4:])


def finish(job_id, seconds=120):
    job = {}
    for _ in range(seconds):
        job = next((j for j in ask({"action": "status"})["jobs"] if j["id"] == job_id), job)
        if job and job["state"] != "running":
            break
        time.sleep(1)
    return job


def install_stand_in():
    """Replace yt-dlp by a program that delivers a local clip, since sites block downloads from test machines."""
    folder = Path(tempfile.mkdtemp())
    clip = folder / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=20:d=4",
                    "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-c:a", "aac", clip], check=True)
    (folder / "standin.py").write_text(f'''
import json, shutil, subprocess, sys, time
def main():
    a = sys.argv
    if "--version" in a:
        return print("2020.01.01")
    if "--flat-playlist" in a:
        ids = ["firstvideo1", "brokenvideo", "lastvideo_3"]
        return print(json.dumps({{"title": "List: a/b?", "entries": [{{"id": i, "title": "x", "duration": 100}} for i in ids]}}))
    if "%(filesize,filesize_approx)s %(duration)s" in a:
        return print("NA 100" if "broken" in a[-1] else "5000000 50")
    if "broken" in a[-1]:
        sys.exit("ERROR: broken")
    if "slow" in a[-1]:
        print("progress:downloading|10|100|NA|avc1", flush=True)
        subprocess.run([sys.executable, "-c", "import time; time.sleep(77)"])
    if "late" in a[-1]:
        time.sleep(8)
    file = a[a.index("-P") + 1] + "\\\\T\\u00ebst \\u65e5\\u672c [" + (a[-1][-11:] if "video" in a[-1] else a[-1][-4:]) + "].mp4"
    shutil.copy({str(clip)!r}, file)
    sys.stdout.reconfigure(encoding="utf-8")
    print('title:"T\\u00ebst \\u65e5\\u672c"')
    print("about:" + json.dumps({{"title": "x", "track": "x", "artists": ["J\u00f3n"], "categories": ["People & Blogs"]}}))
    print("file:" + file)
''', encoding="utf-8")
    (folder / "setup.py").write_text('from setuptools import setup\nsetup(name="standin", version="1", '
                                     'py_modules=["standin"], entry_points={"console_scripts": ["yt-dlp=standin:main"]})')
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--no-build-isolation", folder], check=True)
    exe = shutil.which("yt-dlp", path=str(Path(sys.executable).parent / "Scripts"))
    LINKS.mkdir(parents=True, exist_ok=True)
    (LINKS / "yt-dlp.exe").unlink(missing_ok=True)
    shutil.copy(exe, LINKS / "yt-dlp.exe")


def firefox():
    options = Options()
    options.add_argument("-headless")
    options.set_preference("extensions.webextensions.uuids", json.dumps({"ytdlp-menu@local": UUID}))
    driver = Path(os.environ["GECKOWEBDRIVER"]) / "geckodriver.exe"
    return webdriver.Firefox(options=options, service=Service(str(driver), service_args=["--allow-system-access"]))


def open_panel(driver):
    before = set(driver.window_handles)
    with driver.context("chrome"):
        driver.execute_script(
            "const e = WebExtensionPolicy.getByID('ytdlp-menu@local').extension;"
            "gBrowser.selectedTab = gBrowser.addTab(arguments[0], {triggeringPrincipal: e.principal});",
            f"moz-extension://{UUID}/panel.html")
    time.sleep(2)
    driver.switch_to.window((set(driver.window_handles) - before).pop())


def text(driver, element):
    return driver.execute_script(f"return document.getElementById('{element}').textContent")


def test_real_ytdlp():
    version = ask({"action": "version"})
    check("yt-dlp version is found", version["ok"] and version["version"], version)
    check("winget knows the newest version", version["newest"], version)
    reply = ask({"action": "update"})
    job = finish(reply["id"], 180)
    check("updating with winget", job.get("state") == "done", job)
    reply = ask({"url": VIDEO + "jNQXAC9IVRw", "mode": "mp4"})
    job = finish(reply["id"])
    note(f"Real YouTube download (may be blocked for test machines): {job.get('state')}, {job.get('stage')}")


def test_firefox():
    package = str(REPO / "ytdlp-menu-unsigned.xpi")
    driver = firefox()
    try:
        note(f"Firefox {driver.capabilities['browserVersion']}")
        try:
            driver.install_addon(package, temporary=False)
            check("release Firefox refuses the unsigned extension", False)
        except WebDriverException as error:
            check("release Firefox refuses the unsigned extension", "sign" in error.msg.lower(), error.msg)
        driver.install_addon(package, temporary=True)
        open_panel(driver)
        driver.execute_script("document.getElementById('open-settings').click()")
        for _ in range(60):
            time.sleep(0.5)
            if "Checking" not in text(driver, "version"):
                break
        check("panel reaches the helper", text(driver, "version").strip()[-10:] == "2020.01.01", text(driver, "version"))
        driver.execute_script("document.getElementById('check-extension').click()")
        for _ in range(40):
            time.sleep(0.5)
            if "Checking" not in text(driver, "extension-version"):
                break
        shown = text(driver, "extension-version")
        newest = urllib.request.urlopen("https://github.com/ChaboChiken/ytdlp-menu/releases/latest").url
        expected = ("Up to date", "is available") if "/tag/" in newest else ("Could not check",)
        check("update check of the extension", any(e in shown for e in expected), (shown, newest))
        check("helper is new enough", "outdated" not in text(driver, "status"), text(driver, "status"))
        height = driver.execute_script("return document.body.offsetHeight")
        check("settings page fits", height <= 600, height)
        started = driver.execute_async_script(
            "const done = arguments[0];"
            "browser.runtime.sendMessage({url: '" + VIDEO + "late', mode: 'mp4'}).then((e) => done('sent:' + e));")
        check("download starts from the extension", started == "sent:null", started)
    finally:
        driver.quit()
    # Firefox is closed now; the download has to go on without it.
    for _ in range(30):
        if list(DOWNLOADS.glob("*[[]late].mp4")):
            break
        time.sleep(1)
    check("download survives closing Firefox", list(DOWNLOADS.glob("*[[]late].mp4")))


def test_downloads():
    for mode, ending in {"mp4": "mp4", "gif": "gif", "webp": "webp"}.items():
        job = finish(ask({"url": VIDEO + mode.rjust(4, "x")[-4:], "mode": mode})["id"])
        found = [p.name for p in DOWNLOADS.glob(f"T\u00ebst \u65e5\u672c*.{ending}")]
        check(f"{mode} download", job.get("state") == "done" and found, (job, found))
    kinds = ask({"action": "stats"})["kinds"]
    check("statistics", kinds.get("gif", [0])[0] == 1 and kinds.get("webp", [0])[0] == 1 and kinds["video"][1] > 0, kinds)
    playlist = {"url": VIDEO + "firstvideo1&list=PLtest", "mode": "mp4", "playlist": True}
    size = ask({**playlist, "action": "estimate"})
    check("playlist size", size == {"ok": True, "videos": 3, "mp4": 3e7, "mp3": 4875000, "action": "estimate"}, size)
    job = finish(ask(playlist)["id"])
    found = sorted(path.name for path in (DOWNLOADS / "List_ a_b_").glob("*.mp4"))
    check("playlist", job.get("state") == "done" and "2 videos" in job["stage"] and "1 failed" in job["stage"]
          and [name[:5] for name in found] == ["01 - ", "03 - "], (job, found))
    marks = (DOWNLOADS / "List_ a_b_/.ytdlp-menu.json").stat().st_file_attributes
    check("the list of videos is hidden", marks & stat.FILE_ATTRIBUTE_HIDDEN, marks)
    job = finish(ask(playlist)["id"])
    check("playlist again skips what is there", "2 already there" in job.get("stage", ""), job)
    shutil.rmtree(DOWNLOADS / "List_ a_b_")
    songs = {**playlist, "url": playlist["url"].replace("www.", "music."), "settings": {"titleOnly": True}}
    finish(ask(songs)["id"])
    found = sorted(path.name for path in (DOWNLOADS / "List_ a_b_").glob("*.mp4"))
    check("artist in the names of songs", found == [f"{n} - J\u00f3n - T\u00ebst \u65e5\u672c.mp4" for n in ("01", "03")], found)
    job = finish(ask(songs)["id"])
    check("playlist with title-only names skips what is there", "2 already there" in job.get("stage", ""), job)
    kinds = ask({"action": "stats"})["kinds"]
    reply = ask({"url": VIDEO + "slow", "mode": "mp4"})
    time.sleep(5)
    status = ask({"action": "status"})["jobs"]
    check("progress is shown", any(j.get("percent") == 10 for j in status), status)
    ask({"action": "cancel", "id": reply["id"]})
    job = finish(reply["id"], 20)
    check("cancelling", job.get("state") == "cancelled", job)
    left = subprocess.run(["powershell", "-NoProfile", "-Command",
                           "(Get-CimInstance Win32_Process | ? { $_.Name -like 'python*' -and "
                           "$_.CommandLine -like '*sleep(77)*' }).CommandLine"], capture_output=True, text=True).stdout
    check("cancelling stops every program", not left.strip(), left)
    check("cancelled downloads do not count", ask({"action": "stats"})["kinds"] == kinds)
    check("resetting the statistics", ask({"action": "reset-stats"})["kinds"] == {})
    check("no leftovers", not list(DOWNLOADS.glob(".ytdlp-menu-*")), list(DOWNLOADS.glob(".ytdlp-menu-*")))


def test_folder():
    folder = Path.home() / "Vid\u00e9os \u65e5\u672c"
    folder.mkdir()
    link = {"url": VIDEO + "ownfolder", "mode": "mp4"}
    job = finish(ask({**link, "folder": str(folder)})["id"])
    check("own download folder", job.get("state") == "done" and len(list(folder.glob("*.mp4"))) == 1
          and not list(DOWNLOADS.glob("*ownfolder*")), (job, list(folder.iterdir())))
    reply = ask({**link, "folder": str(folder / "gone")})
    check("missing download folder", "was not found" in reply.get("error", ""), reply)
    # Presses OK in the real dialog, which chooses the folder that it starts in.
    answers = []
    asking = threading.Thread(target=lambda: answers.append(ask({"action": "choose-folder", "folder": str(folder)})))
    asking.start()
    window = 0
    for _ in range(40):
        window = ctypes.windll.user32.FindWindowW(None, "Folder for all downloads")
        if window:
            time.sleep(2)
            ctypes.windll.user32.PostMessageW(window, 0x111, 1, 0)
            asking.join(3)
        if not asking.is_alive():
            break
        time.sleep(0.5)
    asking.join(60)
    check("folder dialog", window and answers and answers[0].get("folder") == str(folder), (window, answers))


def test_helper_update():
    installed = Path(host()).with_name("ytdlp_menu.py")
    code = installed.read_bytes().decode()
    number = ask({"action": "status"})["helper"]
    newer = code.replace(f"\nHELPER = {number}\n", f"\nHELPER = {number + 1}\n")
    reply = ask({"action": "update-helper", "code": newer.replace("def main", "def main(")})
    check("a broken downloader is refused", "does not start" in reply.get("error", "") and installed.read_bytes().decode() == code, reply)
    job = ask({"url": VIDEO + "slow", "mode": "mp4"})["id"]
    time.sleep(3)
    reply = ask({"action": "update-helper", "code": newer})
    status = ask({"action": "status"})
    check("the helper updates itself", reply["ok"] and status["helper"] == number + 1, (reply, status))
    check("downloads continue meanwhile", any(j["id"] == job and j["state"] == "running" for j in status["jobs"]), status)
    ask({"action": "cancel", "id": job})
    finish(job, 20)
    check("no older helper", not ask({"action": "update-helper", "code": code})["ok"])
    check("no leftovers of the update", not list(installed.parent.glob("new-*")))
    installed.write_bytes(code.encode())


# The first runs inside GitHub's own process group, which programs are not allowed to leave.
for test in ((test_real_ytdlp,) if "--inside" in sys.argv else (install_stand_in, test_firefox, test_downloads, test_folder, test_helper_update)):
    try:
        test()
    except Exception as error:
        traceback.print_exc()
        check(test.__name__, False, repr(error))
sys.exit(bool(problems))
