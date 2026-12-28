@echo off
rem Removes the helper. yt-dlp, ffmpeg, Deno and Python stay installed.
reg delete "HKCU\Software\Mozilla\NativeMessagingHosts\ytdlp_menu" /f
rmdir /s /q "%LOCALAPPDATA%\ytdlp-menu"
echo Now remove "Download with yt-dlp" in Firefox under about:addons.
pause
