#!/bin/sh
# macOS and Linux setup: checks what's needed and adds a "Grab Video" launcher.
set -eu
repo=$(cd "$(dirname "$0")" && pwd)
os=$(uname -s)

if [ "$os" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
    brew install python python-tk yt-dlp ffmpeg deno
fi

python=$(command -v python3 || true)
if [ -z "$python" ] || ! "$python" -c 'import tkinter' 2>/dev/null; then
    echo "Python 3 with Tkinter is required."
    echo "  macOS:         brew install python python-tk   (get Homebrew at https://brew.sh)"
    echo "  Debian/Ubuntu: sudo apt install python3 python3-tk"
    echo "  Fedora:        sudo dnf install python3 python3-tkinter"
    exit 1
fi

if [ "$os" = "Darwin" ]; then
    app="$HOME/Applications/Grab Video.app/Contents"
    mkdir -p "$app/MacOS"
    cat > "$app/MacOS/grab-video" <<EOF
#!/bin/sh
cd "$repo" && exec "$python" -m grab_video
EOF
    chmod +x "$app/MacOS/grab-video"
    mkdir -p "$app/Resources"
    cp "$repo/grab_video/assets/icon.icns" "$app/Resources/icon.icns"
    cat > "$app/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Grab Video</string>
  <key>CFBundleIdentifier</key><string>io.github.grab-video</string>
  <key>CFBundleExecutable</key><string>grab-video</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
    echo 'Done. Open "Grab Video" from the Applications folder in your home folder.'
else
    mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
    cat > "$HOME/.local/bin/grab-video" <<EOF
#!/bin/sh
cd "$repo" && exec "$python" -m grab_video
EOF
    chmod +x "$HOME/.local/bin/grab-video"
    cat > "$HOME/.local/share/applications/grab-video.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Grab Video
Comment=Download a video and copy it, ready to paste
Exec="$HOME/.local/bin/grab-video"
Icon=$repo/grab_video/assets/icon.png
Terminal=false
Categories=AudioVideo;Network;
EOF
    echo 'Done. Find "Grab Video" in your app menu.'

    command -v xclip >/dev/null 2>&1 || command -v wl-copy >/dev/null 2>&1 ||
        echo "For automatic copying, install xclip (X11) or wl-clipboard (Wayland)."
    command -v ffmpeg >/dev/null 2>&1 || echo "Also install ffmpeg with your package manager."
    command -v yt-dlp >/dev/null 2>&1 ||
        echo 'Also install yt-dlp:  pipx install "yt-dlp[default]"  (distro packages are often out of date)'
    command -v deno >/dev/null 2>&1 || echo "Also install Deno, which YouTube downloads need: https://deno.com"
fi
