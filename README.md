# Grab Video

Paste a video link, click Download, then paste the **video itself** into WhatsApp or any other chat. No phone, no file transfer.

![Grab Video window](docs/screenshot.png)

- Low (480p), Medium (720p) or Best (1080p), saved as MP4 (H.264 preferred)
- The finished file is copied to your clipboard
- Works on Windows, macOS and Linux
- Downloads are done by [yt-dlp](https://github.com/yt-dlp/yt-dlp), so it handles the sites yt-dlp handles

## Install

Download this repository (**Code > Download ZIP**, or clone it) and keep the folder: the launcher runs the app from it.

```sh
git clone https://github.com/odeke/grab-video.git
```

### Windows

In PowerShell, from the folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

This installs Python and yt-dlp with `winget` if they are missing, and adds **Grab Video** to your Desktop.

### macOS

Install [Homebrew](https://brew.sh), then from the folder:

```sh
sh install.sh
```

**Grab Video** appears in the Applications folder in your home folder.

### Linux

Install Python 3 with Tkinter, FFmpeg, [Deno](https://deno.com), a clipboard tool (`xclip` or `wl-clipboard`) and yt-dlp. On Debian or Ubuntu:

```sh
sudo apt install python3 python3-tk ffmpeg xclip pipx
pipx install "yt-dlp[default]"
sh install.sh
```

Whether pasting a copied file works depends on your desktop and chat app. If it doesn't, use **Open folder** and drag the video in.

## Run without installing

```sh
python -m grab_video
```

## Where videos go

`Videos/VideoGrab` (Windows and Linux) or `Movies/VideoGrab` (macOS).

## If downloads stop working

Video sites change often. Update yt-dlp: `winget upgrade yt-dlp.yt-dlp`, `brew upgrade yt-dlp` or `pipx upgrade yt-dlp`.

## Tests

```sh
python -m unittest discover -s tests
```

## Use it responsibly

Only download and share videos you have the right to. Sites' terms of service and copyright law still apply.

## License

[MIT](LICENSE)
