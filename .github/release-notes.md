Adds a download button to Firefox for YouTube, Twitter/X, Reddit, Instagram and TikTok videos. You need the regular Firefox, version 140 or newer.

## New in VERSION

CHANGES

Earlier versions are in the [changelog](https://github.com/ChaboChiken/ytdlp-menu/blob/main/CHANGELOG.md).

## Install

Download **[ytdlp-menu.zip](https://github.com/ChaboChiken/ytdlp-menu/releases/download/vVERSION/ytdlp-menu.zip)**, then:

**Windows 10 or 11**
1. Right-click the zip and choose **Extract All**.
2. Open the extracted `ytdlp-menu` folder and double-click **`install.bat`**. If Windows warns about it, choose **More info > Run anyway**.
3. Firefox opens and asks whether to add the extension. Agree.

**Linux** (not for the Snap or Flatpak version of Firefox)

    unzip ytdlp-menu.zip
    ./ytdlp-menu/install.sh

Do not use sudo; it asks for your password itself if it needs it. At the end, Firefox asks whether to add the extension.

The installer also adds what is missing of yt-dlp, ffmpeg, Deno and, on Windows, Python.

## Update

Firefox updates the extension by itself. If the panel shows **Update downloader**, click it. If it says to run the installer again, which happens with versions before 1.22, download the zip again and run the installer once more.

More help is in the [README](https://github.com/ChaboChiken/ytdlp-menu#readme). The other files below are for Firefox and the installer; you do not need them.
