# FreeInk Han for Web

Experimental browser library for the included FreeInk Han v4 bank. Keep
freeink-han.js and FreeInkHan.inkfont together. The script includes the
WebAssembly decoder. No dependencies or build step are needed.

Run `python3 -m http.server 8000 --bind 127.0.0.1` here and open
http://127.0.0.1:8000/example.html. Use HTTP or HTTPS so fetch can read the
font. For a strict content security policy, allow the script and font fetch
from your host and WebAssembly compilation in your script policy.

See example.html for a minimal integration. FreeInkHan.load(lang) accepts
zh-Hans, zh-Hant or ja. Set lang on your element too. Each call creates a
new face. Reuse its family name across elements. Call font.unload() when
you no longer need that face. The bank is fetched once per script instance.
If loading fails, leave your existing fallback fonts in place.

bankBytes is the decoded file length. fontBytes is the reconstructed
TrueType file length, excluding working memory and browser caches.
buildMs measures main-thread reconstruction through FontFace registration,
excluding network, WebAssembly initialization, layout and painting.

The bank covers 10,891 character codes. Other characters use browser
fallback. Regional forms do not translate text. Outlines are fitted and
unhinted. No complex shaping or vertical layout tables are included.
This library cannot open arbitrary .inkfont files or converter output.

Keep licenses.txt with redistributed files. Code is MIT licensed and the
modified font uses the SIL Open Font License 1.1.
