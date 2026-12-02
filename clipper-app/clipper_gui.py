"""Shorts Clipper entry point.
  ShortsClipper.exe                -> modern window (clipper_web.py)
  ShortsClipper.exe "<link|file>"  -> window with the link filled in (also clipper://?url=...)
  ShortsClipper.exe --cli <args>   -> headless pipeline (used by the window itself and for tests)
"""
import os, sys, traceback
from urllib.parse import urlparse, parse_qs, unquote

if __name__ == "__main__":
    import multiprocessing; multiprocessing.freeze_support()
    if len(sys.argv) > 2 and sys.argv[1] == "--cli":
        _log = open(os.path.join(os.path.expanduser("~"), "ShortsClipper-cli.log"), "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = _log
        import clipper
        try:
            if sys.argv[2] == "--batch":
                import clipper_batch; clipper_batch.main(sys.argv[3:])
            else:
                clipper.main(sys.argv[2:])
            sys.exit(0)
        except SystemExit:
            raise
        except BaseException as _e:
            traceback.print_exc(); print("ERROR: " + str(_e), flush=True); sys.exit(1)
    preset = ""
    if len(sys.argv) > 1:
        a = sys.argv[1]
        if a.lower().startswith("clipper://"):
            preset = unquote(parse_qs(urlparse(a).query).get("url", [""])[0])
        else:
            preset = a
    import clipper_web
    clipper_web.run(preset)