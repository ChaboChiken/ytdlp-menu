# Download with yt-dlp, for Firefox

Adds a download button to Firefox's address bar on YouTube, Twitter/X and Reddit videos.

- **Click** the button for a panel: mp4, mp4 up to 720p, mp3, animated WebP or GIF.
- **Animated WebP** is a moving picture like a GIF, but sharper. Discord, browsers and most current apps show it. GIF and
  WebP files are kept under 20 MB where possible, Discord's limit without Nitro; a setting turns that off.
- **Trim** in the panel saves only a part. Pause the video where the part should start, open the panel and click "Use
  current"; do the same for the end. The times are kept while Firefox is open.
- **The cog** in the panel opens settings: color, file names, quality, subtitles, SponsorBlock
  and more.
- **Running downloads** show their progress in the panel, with a button to cancel. They continue when it is closed.
- **Middle-click** the button to download the mp4 right away.
- **Right-click** a video link for "Download with yt-dlp (mp4)".

Files go where Firefox saves downloads, and it asks for a folder if Firefox is set to always ask.

## Install on Linux

Works with regular Firefox, version 140 or newer. Snap and Flatpak versions are not supported.

    unzip ytdlp-menu-*.zip
    ./ytdlp-menu/install.sh

Do not run it with sudo; it asks for your password itself. On Debian,
Arch and CachyOS, then quit Firefox completely and open it again. If the button is missing after the first install on
Arch or CachyOS, do that once more. On other systems, Firefox asks right away whether to add the extension.

It downloads yt-dlp and Deno from their official GitHub releases (about 90 MB), and installs ffmpeg, gifsicle, curl and
unzip from your distribution if they are missing.

## Install on Windows 10 or 11

Unpack the whole zip first, then double-click `install.bat`. It uses winget to
install Python, yt-dlp, ffmpeg and Deno if they are missing, and needs no administrator rights. At the end, Firefox asks
whether to add the extension.

## Update

**Check for updates** at the top of the panel's settings compares your version with the one on GitHub. While the
repository is private, that needs GitHub's `gh` program, signed in with `gh auth login`.

On Linux, install a new version from your clone of the repository, then quit Firefox completely and open it again:

    git -C ~/ytdlp-menu pull
    ~/ytdlp-menu/install.sh

## Good to know

- **Firefox says it collects browsing activity.** Mozilla requires that notice because the extension hands the video's
  address to the helper on your own PC. Nothing is sent to the people who made it.
- **It uses your Firefox logins.** yt-dlp reads your Firefox cookies, so downloads run as your YouTube, Twitter/X or
  Reddit account. Very heavy use can get an account restricted.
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
