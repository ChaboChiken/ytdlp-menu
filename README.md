# Download with yt-dlp, for Firefox

Adds a download button to Firefox's address bar on YouTube, Twitter/X, Reddit, Instagram and TikTok videos.

<table>
  <tr>
    <td width="33%" valign="top">
      <img src=".github/screenshots/download.png" alt="The panel with buttons for mp4, a smaller mp4, mp3, animated WebP and GIF"><br>
      <b>Download</b><br>
      One click on the address bar button opens this. Pick a format and the download starts.
    </td>
    <td width="33%" valign="top">
      <img src=".github/screenshots/playlist.png" alt="A playlist video with a running download and the trim controls open"><br>
      <b>Trim and playlists</b><br>
      Save only the part you want, or grab the whole playlist at once. Running downloads show their progress at the top.
    </td>
    <td width="33%" valign="top">
      <img src=".github/screenshots/statistics.png" alt="Statistics by type and site, with fun facts"><br>
      <b>Statistics</b><br>
      See how much you have downloaded, by type and site, with a few fun facts. The numbers never leave your PC.
    </td>
  </tr>
</table>

<details>
<summary>More screenshots: settings, SponsorBlock and colors</summary>
<table>
  <tr>
    <td width="33%" valign="top">
      <img src=".github/screenshots/settings.png" alt="The settings"><br>
      <b>Settings</b><br>
      File names, quality, subtitles and more. Everything works without changing any of it.
    </td>
    <td width="33%" valign="top">
      <img src=".github/screenshots/sponsorblock.png" alt="Choosing what SponsorBlock cuts or mutes"><br>
      <b>SponsorBlock</b><br>
      Skip the boring parts of YouTube videos: choose what is cut out, muted or left alone.
    </td>
    <td width="33%" valign="top">
      <img src=".github/screenshots/color.png" alt="Choosing a color"><br>
      <b>Color</b><br>
      Red not your thing? Pick another color for the panel and the address bar icon.
    </td>
  </tr>
</table>
</details>

The videos and numbers in these pictures are made up.

- **Click** the button for a panel: mp4, mp4 up to 720p, mp3, animated WebP or GIF.
- **Animated WebP** is a moving picture like a GIF, but sharper. Discord, browsers and most current apps show it. GIF and
  WebP files are kept under 20 MB where possible, Discord's limit without Nitro; a setting turns that off.
- **Trim** in the panel saves only a part. Pause the video where the part should start, open the panel and click "Use
  current"; do the same for the end. The times are kept while Firefox is open.
- **The cog** in the panel opens settings: color, download folder, file names, quality, subtitles, SponsorBlock
  and more.
- **The chart icon** shows statistics: how much you have downloaded, by type and site. Only these totals are kept, on
  your PC, without any titles or links, and nothing is sent anywhere.
- **Running downloads** show their progress in the panel, with a button to cancel. They continue when it is closed.
- **Playlists:** on a YouTube video that plays from a playlist, the panel can also download all of it as mp4 or mp3. The
  files go into a folder with the playlist's name, numbered in order. If you add videos to the playlist and download it again,
  the ones that are already in the folder are skipped; do not rename them. The size shown is a rough estimate from the lengths
  of the videos and the size of a few of them; point at the mp3 button to see its size. Mixes are endless, so they are not
  offered.
- **Songs** from YouTube and YouTube Music are saved as "Artist - Song", unless the title has the artist already.
- **Middle-click** the button to download the mp4 right away.
- **On Twitter/X**, posts with a video or GIF have a download button beside the share button. One click saves videos as mp4
  and GIFs as GIF.
- **On Instagram**, open the post, reel or story first. What Firefox can play without a login can be downloaded
  without one, too. With a login, a post with several videos or a highlight gives all of its videos, without the
  pictures; otherwise only the one that is shown.
- **On TikTok**, the button also works in the feeds, such as "For You": it takes the video in the middle of the window. On
  profiles, open the video first. Photo posts are not supported.
- **Right-click** a video link for "Download with yt-dlp (mp4)".

Files go where Firefox saves downloads, and it asks for a folder if Firefox is set to always ask. To save them elsewhere,
choose a **Download folder** in the panel's settings.

## Install on Linux

Works with regular Firefox, version 140 or newer. Snap and Flatpak versions are not supported.

Download **[ytdlp-menu.zip](https://github.com/ChaboChiken/ytdlp-menu/releases/latest/download/ytdlp-menu.zip)**, then:

    unzip ytdlp-menu.zip
    ./ytdlp-menu/install.sh

Do not run it with sudo; it asks for your password itself if it needs it. At the end, Firefox asks whether to add the extension.

It downloads the extension signed by Mozilla, yt-dlp and Deno from their official GitHub releases (about 90 MB), and
installs ffmpeg, gifsicle, curl and unzip from your distribution if they are missing.

## Install on Windows 10 or 11

You need the normal Firefox, version 140 or newer, from mozilla.org. The Microsoft Store version has not been tested.

1. **Download [ytdlp-menu.zip](https://github.com/ChaboChiken/ytdlp-menu/releases/latest/download/ytdlp-menu.zip)**.
2. **Unpack the whole zip** (right-click > Extract All). The installer does not work from inside the zip.
3. **Double-click `install.bat`.** If Windows warns about an unknown publisher, choose **More info > Run anyway**. It
   needs no administrator rights, but Windows may ask for permission while it installs Python, yt-dlp, ffmpeg and Deno
   with winget. Programs you already have are kept.
4. **Firefox opens and asks whether to add the extension.** Agree.

If something goes wrong:

- **"winget is missing":** install **App Installer** from the Microsoft Store and run `install.bat` again.
- **The button does not appear:** it only shows on video pages of YouTube, Twitter/X, Reddit, Instagram and TikTok, inside the
  address bar.
- **Downloads fail:** look in `%LOCALAPPDATA%\ytdlp-menu\last-download.log`. Paste that into the address bar of File
  Explorer to open it.

## Update

- **The extension** updates itself: Firefox looks for a new version about once a day and installs it without a restart.
  **Check for updates** at the top of the panel's settings does it right away.
- **The downloader** is the part on your PC that runs yt-dlp and saves the videos (`ytdlp_menu.py`), since Firefox does not
  let extensions do that. When there is a new one, the panel shows **Update downloader**; one click installs it. Only copies from before 1.22 need the installer once more: download the zip again and run it.
- **yt-dlp** has its own **Update** button in the panel's settings.

## Good to know

- **Firefox says it collects browsing activity.** Mozilla requires that notice because the extension hands the video's
  address to the downloader on your own PC. Nothing is sent to the people who made it.
- **It uses your Firefox logins.** yt-dlp reads your Firefox cookies, so downloads run as your account on these
  sites. Very heavy use can get an account restricted, above all on Instagram.
- **Downloads stopped working?** Sites change often. Click **Update** in the panel's settings, or update yt-dlp by hand:
  - Linux: `~/.local/bin/yt-dlp -U; ~/.local/bin/yt-dlp-standalone -U`
  - Windows: `winget upgrade yt-dlp.yt-dlp`
- **Still failing?** This file shows what went wrong last time:
  - Linux: `~/.local/state/ytdlp-menu.log`
  - Windows: `%LOCALAPPDATA%\ytdlp-menu\last-download.log`
- **Popups on Linux** need kdialog (KDE) or notify-send. Choosing a folder needs kdialog or zenity.

## Remove

Linux: `./uninstall.sh`. Windows: `uninstall.bat`, then remove the extension in `about:addons`.

## Credits

Made by [ChaboChiken](https://github.com/ChaboChiken) and [Claude](https://claude.com/claude-code), Anthropic's AI
assistant, which wrote the code. The downloading itself is done by [yt-dlp](https://github.com/yt-dlp/yt-dlp).
