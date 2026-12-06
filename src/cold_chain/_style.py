"""Shared stylesheet for the HTML report (frosted glass, light and dark)."""

from __future__ import annotations

CSS = """
:root{--ink:#2b1d16;--muted:#6f5648;--panel:rgba(255,250,244,.58);--edge:rgba(255,255,255,.7);
--shadow:0 10px 40px rgba(120,60,20,.18);--accent:#c2551f;--accent2:#e08a2c;--ok:#4f8a4b;
--warn:#c98a12;--bad:#b8322a;--blue:#3b6ea5;--track:rgba(80,40,20,.12);
--pill:rgba(255,255,255,.55);--pill-on:#2b1d16;--pill-on-ink:#fff7ef;--band:rgba(79,138,75,.14);
--h1:rgba(201,138,18,.22);--h2:rgba(224,138,44,.45);--h3:rgba(194,85,31,.7);--h4:#9c3a14;
--bg:radial-gradient(1200px 700px at 8% 0%,#ffd3a8 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#b9d7f0 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#ffe2a6 0,transparent 60%),
radial-gradient(700px 500px at 0% 90%,#cfe6d8 0,transparent 55%),#fbeee2}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--ink:#f6e8dc;--muted:#c9ab98;
--panel:rgba(40,24,22,.55);--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);
--accent:#ff9a5c;--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;--blue:#7fb2e5;
--track:rgba(255,230,210,.12);--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;
--pill-on-ink:#2b1d16;--band:rgba(143,210,138,.12);
--h1:rgba(255,207,92,.18);--h2:rgba(255,195,107,.38);--h3:rgba(255,154,92,.62);--h4:#ff7a4e;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#1f3a52 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}}
:root[data-theme=dark]{--ink:#f6e8dc;--muted:#c9ab98;--panel:rgba(40,24,22,.55);
--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);--accent:#ff9a5c;
--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;--blue:#7fb2e5;
--track:rgba(255,230,210,.12);--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;
--pill-on-ink:#2b1d16;--band:rgba(143,210,138,.12);
--h1:rgba(255,207,92,.18);--h2:rgba(255,195,107,.38);--h3:rgba(255,154,92,.62);--h4:#ff7a4e;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#1f3a52 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}
*{box-sizing:border-box}
html{background:var(--bg);background-attachment:fixed;min-height:100%}
body{margin:0;min-height:100vh;color:var(--ink);background:transparent;
font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:24px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;
margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:-.01em}
h2{font-size:18px;margin:0 0 12px}
h3{font-size:14px;margin:0 0 8px}
.sub{color:var(--muted);font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:6px;border-radius:999px;background:var(--panel);
border:1px solid var(--edge);backdrop-filter:blur(16px) saturate(140%);
-webkit-backdrop-filter:blur(16px) saturate(140%);box-shadow:var(--shadow)}
nav a,nav button{border:0;font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;
color:var(--ink);background:transparent;text-decoration:none;cursor:pointer}
nav a.on{background:var(--pill-on);color:var(--pill-on-ink)}
.panel{background:var(--panel);border:1px solid var(--edge);border-radius:22px;padding:20px;
margin-bottom:18px;backdrop-filter:blur(18px) saturate(140%);
-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:var(--shadow)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.tile{padding:14px 16px;border-radius:18px;background:var(--pill);border:1px solid var(--edge)}
.tile .k{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.tile .v{font-size:22px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.tile .n{font-size:12px;color:var(--muted);margin-top:4px}
.tile.hi .v{color:var(--accent)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 8px;text-align:left;border-bottom:1px solid var(--track);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td.w{min-width:240px}td.t{white-space:nowrap}
.note{color:var(--muted);font-size:13px;margin:0 0 10px}
.callout{border-left:4px solid var(--accent);padding:8px 14px;margin:0 0 14px;font-size:14px}
.mono{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:12px;
overflow-x:auto;white-space:pre-wrap}
.filters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;align-items:center}
.filters span{font-size:12px;color:var(--muted);margin-right:4px}
.filters button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.filters button.on{background:var(--pill-on);color:var(--pill-on-ink)}
svg text{fill:var(--ink);font:12px "Segoe UI",system-ui,sans-serif}
svg .muted{fill:var(--muted)}
svg text.small{font-size:9px}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin:8px 0}
.sw{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:5px;
vertical-align:-2px;border:1px solid var(--track)}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:24px}
@media (max-width:640px){h1{font-size:21px}.tile .v{font-size:20px}}
.axis{stroke:var(--track);stroke-width:1}
.lim{stroke:var(--bad);stroke-width:1.2;stroke-dasharray:5 3;fill:none}
.band{fill:var(--band)}
.ln{fill:none;stroke-width:1.8}
.ln.dash{stroke-dasharray:6 4}.ln.dot{stroke-dasharray:2 3}.ln.dashdot{stroke-dasharray:8 3 2 3}
.l0{stroke:var(--accent)}.l1{stroke:var(--blue)}.l2{stroke:var(--ok)}.l3{stroke:var(--bad)}
.mk0{fill:var(--accent)}.mk1{fill:var(--blue)}.mk2{fill:var(--ok)}.mk3{fill:var(--bad)}
.bar{fill:var(--accent)}.bar.b1{fill:var(--blue)}.bar.b2{fill:var(--ok)}.bar.b3{fill:var(--warn)}
.bar.b4{fill:var(--bad)}.bar.b5{fill:var(--muted)}
.chart{overflow-x:auto;margin-bottom:12px}.chart svg{display:block;min-width:640px}
.hm0{fill:transparent;stroke:var(--track)}.hm1{fill:var(--h1)}.hm2{fill:var(--h2)}
.hm3{fill:var(--h3)}.hm4{fill:var(--h4)}
.sw.hm1{background:var(--h1)}.sw.hm2{background:var(--h2)}.sw.hm3{background:var(--h3)}
.sw.hm4{background:var(--h4)}.sw.band{background:var(--band)}
.tag{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
border:1px solid var(--edge);background:var(--pill)}
"""
