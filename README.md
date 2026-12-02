# Shorts Clipper

Free, open-source tool that turns a long video (YouTube link or file) into HD 9:16 clips with captions
(Urdu / Hindi / Roman / English) and ready-made titles, descriptions and hashtags.

- **Web version (no install):** https://clipper.goodmoneysource.com
- **Windows app:** https://github.com/Asad2244/shorts-clipper/releases/latest
- **Free creator tools (title checker, title and hashtag generators):** https://clipper.goodmoneysource.com/tools/

## Repository layout

- `clipper-site/` static website (runs ffmpeg.wasm in the browser; your video is never uploaded)
- `clipper-app/` Windows app source (Python: yt-dlp, faster-whisper, ffmpeg)
- `tools/build_windows.ps1` builds the app and zips it
- `.github/workflows/build-windows.yml` builds the app on GitHub
- `HANDOFF.md` developer notes

## What the app does and does not do

- Works on your own computer. Nothing is uploaded unless you press a YouTube upload button yourself
  after connecting your own Google account.
- Use it only for videos you own or have permission to clip.

## Code signing policy

Free code signing for the Windows release is provided by [SignPath.io](https://signpath.io), certificate by
[SignPath Foundation](https://signpath.org) (applied for; until approved, releases are unsigned and Windows may show a warning).

- Only releases built from this repository's source by the GitHub Actions workflow are submitted for signing.
- The only maintainer and approver is the repository owner, [@Asad2244](https://github.com/Asad2244).
- **Privacy:** this program will not transfer any information to other networked systems unless specifically
  requested by the user or the person installing or operating it. The app contacts YouTube (through yt-dlp) only to
  fetch the link the user pastes, and Hugging Face once to download the caption model on first use.

## License

MIT, see `LICENSE`.
