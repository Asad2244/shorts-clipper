# Clipping tools, read from their own pages (10 Dec 2026)

Pages read with Obscura (`fetch --dump text`, robots.txt respected): Vizard, Submagic, Klap, Munch, 2short.ai, Choppity, plus Opus (earlier). CapCut's page returned nothing, VEED's tool URL was a 404. These are each vendor's own claims.

| Tool | What the page promises |
|---|---|
| Klap | Paste a link or drop a file; "AI Reframe 2" picks a layout (split screen, screencast, gaming); virality score; AI post captions; auto-post; trial = 1 video |
| 2short.ai | Face tracking keeps the speaker centred; one-click animated subtitles; 1080p no watermark; 1:1, 9:16, 16:9; brand logo presets; free = 30 min analysis a month |
| Vizard | "No sign up"; 30+ clips in one click; edit by text; caption translation (100+ languages); timeline; brand templates; link share |
| Submagic | Pick a template first; captions, cuts, B-roll, zooms, music; editor panel (style, highlight colour, caption size, music); scheduling |
| Choppity | Clips + screen recorder + scheduler; portrait layouts; colourful backgrounds; smart zooms |
| Munch | Marketing-first: learns your business, plans posts, calendar |

## Common pattern
upload or link -> AI picks moments -> vertical reframe -> animated captions -> score -> post.

## What Shorts Clipper can add for free (ordered by effort)
1. Output ratio 9:16 / 1:1 / 4:5 (small change).
2. One-click presets (Podcast, Motivation, News...) that set caption look, layout, filter.
3. Logo upload + saved brand preset (localStorage).
4. Animated captions: word pops in (more caption frames in the ffconcat track).
5. Trim by words: use the word timestamps we already have to move start/end.
6. Face-tracking reframe (MediaPipe Face Detector, Apache-2.0, runs in the browser).
7. Prompt-based moments through the existing Groq proxy.
