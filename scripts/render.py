#!/usr/bin/env python3
"""Package usage JSON as one self-contained, client-rendered HTML dashboard (zh-TW UI).

Usage: render.py [--in out/usage.json] [--out out/report.html] [--title ...]
                 [--theme auto|light|dark] [--data-url URL] [--quota-weights prices.quota.json]
The page has no external dependencies (no CDN, fonts or images) and opens offline.
Only --data-url enables a network request; the embedded JSON is always the fallback.
"""
import argparse
import html
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

CSS = r"""
:root {
  color-scheme: light;
  --bg: #f5f6fa; --surface: #ffffff; --surface-2: #f0f2f8; --surface-3: #e8ebf3;
  --border: #e2e6ef; --border-strong: #cfd5e2;
  --text: #101828; --text-2: #344054; --muted: #667085; --faint: #98a2b3;
  --accent: #4f46e5; --accent-2: #6366f1; --accent-soft: #eef0ff; --accent-ink: #ffffff;
  --boost: #7c3aed; --boost-soft: #f3edff; --boost-ink: #5b21b6;
  --good: #047857; --good-soft: #e7f6ef; --warn: #b45309; --warn-soft: #fff4e5; --bad: #b42318; --bad-soft: #fdecea;
  --raw: #94a3b8; --grid: #edf0f5; --shadow: 0 1px 2px rgba(16, 24, 40, .04), 0 4px 16px rgba(16, 24, 40, .05);
  --shadow-lg: 0 12px 40px rgba(16, 24, 40, .16);
  --radius: 16px; --radius-sm: 10px; --ease: cubic-bezier(.22, 1, .36, 1);
  --font: ui-sans-serif, system-ui, -apple-system, "Segoe UI", "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", "Helvetica Neue", Arial, sans-serif;
  --mono: ui-monospace, "SF Mono", "JetBrains Mono", Menlo, Consolas, monospace;
}
html[data-theme="dark"] {
  color-scheme: dark;
  --bg: #0b0f17; --surface: #111827; --surface-2: #172031; --surface-3: #1f2a3e;
  --border: #243047; --border-strong: #33415c;
  --text: #edf1f8; --text-2: #cdd5e3; --muted: #97a3b8; --faint: #6b7890;
  --accent: #8b93ff; --accent-2: #a5abff; --accent-soft: #1d2246; --accent-ink: #0b0f17;
  --boost: #b794ff; --boost-soft: #261c44; --boost-ink: #d6c4ff;
  --good: #5fd3a4; --good-soft: #10302a; --warn: #f5b85b; --warn-soft: #34260f; --bad: #ff8a80; --bad-soft: #3a1717;
  --raw: #5b6b85; --grid: #1b2436; --shadow: 0 1px 2px rgba(0, 0, 0, .3), 0 6px 20px rgba(0, 0, 0, .25);
  --shadow-lg: 0 16px 48px rgba(0, 0, 0, .55);
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html { scroll-behavior: smooth; scroll-padding-top: 150px; }
body { margin: 0; background: var(--bg); color: var(--text); font: 15px/1.55 var(--font); font-variant-numeric: tabular-nums; -webkit-font-smoothing: antialiased; }
h1, h2, h3, h4, p { margin: 0; }
button, input, select, summary { font: inherit; color: inherit; }
button { cursor: pointer; }
a { color: var(--accent); text-underline-offset: 3px; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 6px; }
.sr-only { position: absolute; width: 1px; height: 1px; margin: -1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.skip { position: absolute; z-index: 100; left: 12px; top: 8px; padding: 10px 14px; background: var(--surface); border-radius: 8px; transform: translateY(-200%); }
.skip:focus { transform: none; }
.en { color: var(--faint); font-size: .78em; font-weight: 500; letter-spacing: .01em; }
.lbl { display: inline-flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
thead .lbl { display: inline-flex; flex-direction: column; align-items: inherit; gap: 0; }
th.left .lbl, th:first-child .lbl { align-items: flex-start; }
thead th:not(.left):not(:first-child) .lbl { align-items: flex-end; }
.mono { font-family: var(--mono); font-size: .92em; }

/* ---------- top bar ---------- */
.topbar { position: sticky; top: 0; z-index: 30; background: color-mix(in srgb, var(--bg) 82%, transparent); backdrop-filter: saturate(1.6) blur(14px); -webkit-backdrop-filter: saturate(1.6) blur(14px); border-bottom: 1px solid var(--border); }
.bar-inner { max-width: 1440px; margin: 0 auto; padding: 0 28px; }
.bar-row { display: flex; align-items: center; gap: 18px; min-height: 58px; }
.brand { display: flex; align-items: center; gap: 10px; min-width: 0; flex: none; }
.logo { width: 32px; height: 32px; border-radius: 9px; display: grid; place-items: center; color: #fff; background: linear-gradient(135deg, var(--accent), var(--boost)); box-shadow: 0 4px 12px color-mix(in srgb, var(--accent) 35%, transparent); }
.brand-text strong { display: block; font-size: 15px; line-height: 1.2; letter-spacing: -.01em; }
.brand-text span { display: block; font-size: 11.5px; color: var(--muted); line-height: 1.2; }
.nav { display: flex; gap: 2px; overflow-x: auto; scrollbar-width: none; flex: 1; min-width: 0; }
.nav::-webkit-scrollbar { display: none; }
.nav a { white-space: nowrap; text-decoration: none; color: var(--muted); font-size: 13.5px; font-weight: 550; padding: 7px 12px; border-radius: 999px; transition: background .15s, color .15s; }
.nav a:hover { color: var(--text); background: var(--surface-2); }
.nav a[aria-current="true"] { color: var(--accent); background: var(--accent-soft); }
.icon-btn { flex: none; display: inline-flex; align-items: center; gap: 6px; height: 36px; padding: 0 12px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); color: var(--text-2); font-size: 13px; font-weight: 550; transition: border-color .15s, background .15s; }
.icon-btn:hover { border-color: var(--border-strong); background: var(--surface-2); }
.controls { display: flex; align-items: center; gap: 10px 18px; flex-wrap: wrap; padding: 8px 0 12px; }
.control { display: flex; align-items: center; gap: 8px; min-width: 0; }
.control-label { font-size: 12px; color: var(--muted); font-weight: 600; white-space: nowrap; }
.seg { display: inline-flex; padding: 3px; gap: 2px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border); }
.seg button { border: 0; background: transparent; color: var(--muted); font-size: 13px; font-weight: 600; padding: 5px 12px; border-radius: 999px; min-height: 30px; transition: background .15s, color .15s, box-shadow .15s; white-space: nowrap; }
.seg button:hover { color: var(--text); }
.seg button[aria-pressed="true"] { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(16, 24, 40, .12); }
.seg.boost button[aria-pressed="true"][data-mode="weighted"] { background: var(--boost); color: #fff; }
html[data-theme="dark"] .seg.boost button[aria-pressed="true"][data-mode="weighted"] { color: #160d2c; }
.pills { display: flex; gap: 6px; flex-wrap: wrap; }
.pill { border: 1px solid var(--border); background: var(--surface); color: var(--text-2); font-size: 12.5px; font-weight: 600; padding: 4px 11px; border-radius: 999px; min-height: 30px; display: inline-flex; align-items: center; gap: 6px; transition: all .15s; }
.pill:hover { border-color: var(--border-strong); }
.pill[aria-pressed="true"] { border-color: color-mix(in srgb, var(--accent) 45%, var(--border)); background: var(--accent-soft); color: var(--accent); }
.pill .dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; opacity: .7; }
.spacer { flex: 1; }

/* ---------- layout ---------- */
main { max-width: 1440px; margin: 0 auto; padding: 22px 28px 48px; }
.hero { display: flex; align-items: flex-end; justify-content: space-between; gap: 18px; flex-wrap: wrap; margin: 6px 0 18px; }
.hero h1 { font-size: clamp(22px, 2.4vw, 30px); letter-spacing: -.025em; line-height: 1.2; }
.hero .sub { margin-top: 6px; }
.chips { display: flex; gap: 6px; flex-wrap: wrap; }
.chip { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 600; color: var(--text-2); background: var(--surface); border: 1px solid var(--border); padding: 4px 10px; border-radius: 999px; white-space: nowrap; }
.chip.ok { color: var(--good); background: var(--good-soft); border-color: transparent; }
.chip.boost { color: var(--boost-ink); background: var(--boost-soft); border-color: transparent; }
.chip.warn { color: var(--warn); background: var(--warn-soft); border-color: transparent; }
.sub, .muted { color: var(--muted); font-size: 13px; }
.micro { color: var(--muted); font-size: 12px; }
.alert { display: flex; gap: 10px; align-items: flex-start; padding: 12px 16px; border-radius: var(--radius-sm); background: var(--warn-soft); color: var(--warn); font-size: 13px; margin-bottom: 16px; border: 1px solid color-mix(in srgb, var(--warn) 25%, transparent); }
section.block { margin-top: 34px; scroll-margin-top: 150px; }
.block-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px 20px; flex-wrap: wrap; margin-bottom: 14px; }
.block-head h2 { font-size: 19px; letter-spacing: -.015em; display: flex; align-items: baseline; gap: 8px; }
.block-head .sub { margin-top: 3px; max-width: 860px; }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow); padding: 18px 20px; min-width: 0; }
.card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 12px; flex-wrap: wrap; }
.card-head h3 { font-size: 15px; letter-spacing: -.01em; }
.grid { display: grid; gap: 16px; }
.g-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.g-main { grid-template-columns: minmax(0, 1.65fr) minmax(0, 1fr); }
.g-models { grid-template-columns: minmax(280px, .9fr) minmax(0, 1.4fr); }

/* ---------- KPI & Hero Comparison ---------- */
.mode-banner { display: flex; align-items: center; justify-content: space-between; gap: 10px 16px; flex-wrap: wrap; padding: 10px 14px; border-radius: var(--radius-sm); margin: 0 0 14px; font-size: 13px; border: 1px solid var(--border); background: var(--surface); }
.mode-banner.is-weighted { border-color: color-mix(in srgb, var(--boost) 35%, var(--border)); background: color-mix(in srgb, var(--boost-soft) 72%, var(--surface)); }
.mode-banner.is-raw { border-color: color-mix(in srgb, var(--raw) 45%, var(--border)); background: color-mix(in srgb, var(--surface-2) 82%, var(--surface)); }
.mode-banner-main { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; color: var(--text-2); }
.mode-banner-main strong { color: var(--text); }
.hero-compare { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
.hcard { position: relative; display: flex; flex-direction: column; gap: 8px; padding: 18px 20px; border-radius: var(--radius); border: 1px solid var(--border); background: var(--surface); box-shadow: var(--shadow); }
.hcard.primary { border-color: color-mix(in srgb, var(--boost) 42%, var(--border)); background: linear-gradient(155deg, color-mix(in srgb, var(--boost-soft) 92%, var(--surface)) 0%, var(--surface) 75%); }
.hcard.saving { border-color: color-mix(in srgb, var(--good) 32%, var(--border)); background: linear-gradient(155deg, color-mix(in srgb, var(--good-soft) 72%, var(--surface)) 0%, var(--surface) 78%); }
.hcard-tag { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; font-weight: 700; color: var(--text-2); }
.hcard-num { font-size: clamp(28px, 2.8vw, 36px); font-weight: 800; letter-spacing: -.03em; line-height: 1.08; color: var(--text); }
.hcard.primary .hcard-num { color: var(--boost-ink); }
.hcard.saving .hcard-num { color: var(--good); }
.hcard-num small { font-size: .44em; font-weight: 650; color: var(--muted); letter-spacing: 0; margin-left: 6px; }
.hcard-desc { font-size: 12.5px; color: var(--muted); line-height: 1.45; }
.hcard-quota { display: flex; flex-wrap: wrap; gap: 6px 12px; padding: 8px 10px; border-radius: 9px; background: color-mix(in srgb, var(--surface-2) 75%, transparent); font-size: 12.5px; color: var(--text-2); }
.hcard-quota b { color: var(--text); font-weight: 700; }
.pill-mode { display: inline-flex; align-items: center; gap: 5px; font-size: 11.5px; font-weight: 700; padding: 3px 9px; border-radius: 999px; background: var(--surface-2); color: var(--text-2); border: 1px solid var(--border); }
.pill-mode.weighted { background: var(--boost-soft); color: var(--boost-ink); border-color: color-mix(in srgb, var(--boost) 32%, transparent); }
.pill-mode.raw { background: var(--surface-2); color: var(--text-2); }
.kpis { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
@media (max-width: 960px) { .hero-compare { grid-template-columns: 1fr; } .kpis { grid-template-columns: 1fr; } }
.kpi { position: relative; overflow: hidden; display: flex; flex-direction: column; gap: 6px; padding: 18px 20px 16px; }
.kpi-label { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; color: var(--muted); font-weight: 600; }
.kpi-value { font-size: clamp(26px, 2.6vw, 34px); font-weight: 750; letter-spacing: -.03em; line-height: 1.1; }
.kpi-value small { font-size: .5em; font-weight: 600; color: var(--muted); letter-spacing: 0; margin-left: 4px; }
.kpi-foot { font-size: 12.5px; color: var(--muted); display: flex; flex-wrap: wrap; gap: 4px 12px; }
.kpi-foot b { color: var(--text-2); font-weight: 650; }
.kpi.boosted { background: linear-gradient(160deg, color-mix(in srgb, var(--boost-soft) 85%, var(--surface)) 0%, var(--surface) 70%); border-color: color-mix(in srgb, var(--boost) 28%, var(--border)); }
.badge { display: inline-flex; align-items: center; gap: 4px; font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px; background: var(--surface-2); color: var(--text-2); white-space: nowrap; }
.badge.boost { background: var(--boost); color: #fff; }
html[data-theme="dark"] .badge.boost { color: #160d2c; }
.badge.good { background: var(--good-soft); color: var(--good); }
.badge.warn { background: var(--warn-soft); color: var(--warn); }
.badge.soft-boost { background: var(--boost-soft); color: var(--boost-ink); }
.spark { width: 100%; height: 38px; display: block; margin-top: 2px; }
.compare { display: grid; gap: 6px; margin-top: 4px; }
.compare-row { display: grid; grid-template-columns: 56px 1fr auto; gap: 8px; align-items: center; font-size: 12px; color: var(--muted); }
.compare-track { height: 8px; border-radius: 999px; background: var(--surface-3); overflow: hidden; }
.compare-fill { height: 100%; border-radius: 999px; background: var(--raw); transition: width .5s var(--ease); }
.compare-fill.w { background: linear-gradient(90deg, var(--accent), var(--boost)); }
.stackbar { display: flex; height: 8px; border-radius: 999px; overflow: hidden; background: var(--surface-3); margin-top: 4px; }
.stackbar span { display: block; height: 100%; }
.legend-mini { display: flex; flex-wrap: wrap; gap: 4px 12px; font-size: 12px; color: var(--muted); }
.legend-mini i { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 5px; vertical-align: 0; }
.util { display: grid; gap: 5px; margin-top: 2px; }
.util-row { display: grid; grid-template-columns: minmax(42px, auto) 1fr 44px; gap: 8px; align-items: center; font-size: 12px; }
.util-row span:first-child { color: var(--text-2); font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.util-row span:last-child { text-align: right; color: var(--muted); }

/* ---------- charts ---------- */
.chart { position: relative; width: 100%; min-height: 120px; }
.chart svg { display: block; width: 100%; overflow: visible; font-family: var(--font); }
.chart .grid-line { stroke: var(--grid); stroke-width: 1; }
.chart .axis-text { fill: var(--muted); font-size: 11px; }
.chart .axis-title { fill: var(--faint); font-size: 11px; font-weight: 600; }
.chart .hover-col { fill: var(--accent); opacity: 0; transition: opacity .12s; }
.chart .hit { fill: transparent; cursor: crosshair; }
.chart .hit:focus { outline: none; }
.chart .quota-line { fill: none; stroke: var(--warn); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.chart .quota-dot { fill: var(--surface); stroke: var(--warn); stroke-width: 1.6; }
.chart .raw-line { fill: none; stroke: var(--raw); stroke-width: 1.6; stroke-dasharray: 4 3; }
.chart .ma-line { fill: none; stroke: var(--good); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; opacity: .9; }
.chart .raw-ghost { fill: color-mix(in srgb, var(--raw) 14%, transparent); stroke: var(--raw); stroke-width: 1.2; stroke-dasharray: 3 2.5; }
.chart .raw-tick { stroke: var(--raw); stroke-width: 1.5; }
.chart .seg-bar { transition: opacity .15s; }
.chart.dim .seg-bar { opacity: .35; }
.chart .seg-bar.active { opacity: 1; }
.bars-anim .seg-bar { transform-box: fill-box; transform-origin: 50% 100%; animation: grow .55s var(--ease) both; }
@keyframes grow { from { transform: scaleY(0); } to { transform: scaleY(1); } }
.donut-wrap { display: grid; grid-template-columns: 190px minmax(0, 1fr); gap: 18px; align-items: center; }
.donut-wrap svg { width: 190px; height: 190px; }
.donut-seg { transition: opacity .15s, stroke-width .15s; cursor: pointer; }
.donut-wrap.dim .donut-seg { opacity: .35; }
.donut-wrap .donut-seg.active { opacity: 1; }
.donut-center-value { font-size: 20px; font-weight: 750; fill: var(--text); letter-spacing: -.02em; }
.donut-center-label { font-size: 11px; fill: var(--muted); font-weight: 600; }
.legend { display: flex; flex-wrap: wrap; gap: 6px; }
.legend button { display: inline-flex; align-items: center; gap: 7px; border: 1px solid var(--border); background: var(--surface); color: var(--text-2); padding: 4px 10px 4px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; min-height: 28px; transition: opacity .15s, border-color .15s; }
.legend button:hover { border-color: var(--border-strong); }
.legend button[aria-pressed="false"] { opacity: .45; text-decoration: line-through; }
.legend .sw { width: 10px; height: 10px; border-radius: 3px; flex: none; }
.legend .sw.line { height: 3px; border-radius: 2px; }
.legend .sw.dash { height: 0; border-top: 2px dashed var(--raw); background: none !important; border-radius: 0; }
.legend-list { display: grid; gap: 2px; }
.legend-row { display: grid; grid-template-columns: 12px minmax(0, 1fr) auto 46px; gap: 8px; align-items: center; padding: 7px 8px; border-radius: 8px; border: 0; background: transparent; text-align: left; font-size: 13px; color: var(--text); width: 100%; }
.legend-row:hover { background: var(--surface-2); }
.legend-row[aria-pressed="false"] { opacity: .45; }
.legend-row[aria-pressed="false"] .lname { text-decoration: line-through; }
.legend-row .sw { width: 12px; height: 12px; border-radius: 4px; }
.legend-row .lname { overflow: hidden; white-space: nowrap; display: flex; align-items: center; gap: 6px; min-width: 0; }
.legend-row .lname > span:first-child { overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.legend-row .lname .badge { flex: none; }
.legend-row .lval { font-weight: 650; }
.legend-row .lpct { color: var(--muted); text-align: right; font-size: 12px; }
.chart-foot { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-top: 10px; }
.empty { display: grid; place-items: center; min-height: 160px; color: var(--muted); font-size: 13px; text-align: center; padding: 20px; border: 1px dashed var(--border); border-radius: var(--radius-sm); }

/* ---------- raw vs weighted model bars ---------- */
.wbars { display: grid; gap: 12px; }
.wbar { display: grid; grid-template-columns: minmax(140px, 220px) minmax(0, 1fr) 150px; gap: 14px; align-items: center; }
.wbar-name { display: flex; align-items: center; gap: 8px; min-width: 0; font-weight: 600; font-size: 13px; }
.wbar-name span.n { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.wbar-tracks { display: grid; gap: 5px; }
.wbar-line { display: grid; grid-template-columns: 58px 1fr; gap: 8px; align-items: center; font-size: 11px; color: var(--muted); }
.wbar-line b { color: var(--boost-ink); font-weight: 700; }
.wbar-track { position: relative; height: 10px; border-radius: 999px; background: var(--surface-2); overflow: hidden; }
.wbar-track i { position: absolute; inset: 0 auto 0 0; border-radius: 999px; transition: width .5s var(--ease); }
.wbar-track i.raw { background: color-mix(in srgb, var(--series) 32%, transparent); }
.wbar-track i.w { background: var(--series); }
.wbar-val { text-align: right; font-size: 12.5px; line-height: 1.35; }
.wbar-val b { font-size: 13.5px; }
.wbar-val .save { color: var(--good); font-weight: 650; }
.formula { margin-top: 14px; padding: 12px 14px; border-radius: var(--radius-sm); background: var(--surface-2); font-size: 12.5px; color: var(--text-2); display: grid; gap: 4px; }
.formula code { font-family: var(--mono); font-size: 12px; background: var(--surface); padding: 1px 6px; border-radius: 5px; border: 1px solid var(--border); }

/* ---------- accounts ---------- */
.acct-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 14px; }
.acct { display: grid; gap: 10px; }
.acct-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
.acct-name { font-weight: 700; font-size: 15px; display: flex; align-items: center; gap: 8px; }
.acct-pct { font-size: 24px; font-weight: 750; letter-spacing: -.02em; line-height: 1; }
.acct-pct small { font-size: 12px; color: var(--muted); font-weight: 600; margin-left: 2px; }
.meter { position: relative; height: 10px; border-radius: 999px; background: var(--surface-3); overflow: hidden; }
.meter i { position: absolute; inset: 0 auto 0 0; border-radius: 999px; background: linear-gradient(90deg, var(--accent), var(--accent-2)); transition: width .6s var(--ease); }
.meter.hot i { background: linear-gradient(90deg, #f59e0b, #ef4444); }
.meter.reset i { background: var(--raw); }
.acct dl { display: grid; grid-template-columns: 1fr 1fr; gap: 6px 14px; margin: 0; }
.acct dt { font-size: 11.5px; color: var(--muted); }
.acct dd { margin: 0; font-size: 13px; font-weight: 600; }
.acct.inactive { opacity: .62; }

/* ---------- tables ---------- */
.table-tools { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.search { position: relative; }
.search input { height: 34px; width: 240px; max-width: 70vw; padding: 0 12px 0 32px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); outline: none; font-size: 13px; transition: border-color .15s, box-shadow .15s; }
.search input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 18%, transparent); }
.search svg { position: absolute; left: 11px; top: 50%; transform: translateY(-50%); color: var(--faint); }
.table-scroll { overflow: auto; max-width: 100%; border: 1px solid var(--border); border-radius: var(--radius-sm); background: var(--surface); }
table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 13px; white-space: nowrap; }
caption { caption-side: top; text-align: left; padding: 10px 14px; font-size: 12px; color: var(--muted); background: var(--surface-2); border-bottom: 1px solid var(--border); }
th, td { padding: 10px 14px; text-align: right; border-bottom: 1px solid var(--border); }
th:first-child, td:first-child { text-align: left; }
thead th { position: sticky; top: 0; z-index: 1; background: var(--surface-2); font-size: 12px; font-weight: 650; color: var(--text-2); vertical-align: bottom; }
thead th .en { display: block; font-weight: 500; }
tbody tr:last-child > * { border-bottom: 0; }
tbody tr:hover > * { background: color-mix(in srgb, var(--accent-soft) 45%, transparent); }
tfoot th, tfoot td { background: var(--surface-2); font-weight: 650; border-top: 1px solid var(--border); border-bottom: 0; }
th.left, td.left { text-align: left; }
.sort-btn { all: unset; cursor: pointer; display: inline-flex; flex-direction: column; align-items: inherit; gap: 0; }
.sort-btn::after { content: '↕'; font-size: 10px; color: var(--faint); margin-top: 1px; }
th[aria-sort="ascending"] .sort-btn::after { content: '▲'; color: var(--accent); }
th[aria-sort="descending"] .sort-btn::after { content: '▼'; color: var(--accent); }
.num-strong { font-weight: 650; }
.cell-boost { color: var(--boost-ink); font-weight: 650; }
.cell-save { color: var(--good); }
.model-cell { display: inline-flex; align-items: center; gap: 7px; }
.model-cell .sw { width: 9px; height: 9px; border-radius: 3px; flex: none; }
.mchips { display: inline-flex; gap: 4px; flex-wrap: nowrap; }
.mchip { font-size: 11px; font-weight: 600; padding: 1px 7px; border-radius: 999px; background: var(--surface-2); color: var(--text-2); border-left: 3px solid var(--series, var(--raw)); }
.more-row { display: flex; justify-content: center; padding: 10px; }
.btn { border: 1px solid var(--border); background: var(--surface); color: var(--text-2); font-size: 13px; font-weight: 600; padding: 6px 14px; border-radius: 999px; min-height: 32px; }
.btn:hover { border-color: var(--border-strong); background: var(--surface-2); }
.bar-cell { display: inline-flex; align-items: center; gap: 8px; justify-content: flex-end; }
.bar-cell i { display: inline-block; height: 6px; border-radius: 999px; background: var(--accent); opacity: .65; }

/* ---------- details ---------- */
details.fold { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow); margin-top: 12px; }
details.fold > summary { list-style: none; cursor: pointer; display: flex; justify-content: flex-start; align-items: center; gap: 8px; padding: 15px 20px; font-weight: 650; font-size: 14.5px; }
details.fold > summary::-webkit-details-marker { display: none; }
details.fold > summary .sum-meta { color: var(--muted); font-weight: 500; font-size: 12.5px; margin-left: auto; }
details.fold > summary::after { content: ''; width: 8px; height: 8px; border-right: 2px solid var(--muted); border-bottom: 2px solid var(--muted); transform: rotate(45deg); transition: transform .2s var(--ease); flex: none; margin-left: auto; }
details.fold > summary:has(.sum-meta)::after { margin-left: 8px; }
details.fold[open] > summary::after { transform: rotate(225deg); }
details.fold > .fold-body { padding: 0 20px 20px; }
.caveats { font-size: 12.5px; color: var(--muted); line-height: 1.75; padding-left: 18px; margin: 0; }
.caveats li + li { margin-top: 4px; }

/* ---------- tooltip ---------- */
.tip { position: fixed; z-index: 60; pointer-events: none; min-width: 220px; max-width: min(360px, calc(100vw - 24px)); padding: 12px 14px; border-radius: 12px; background: color-mix(in srgb, var(--surface) 96%, transparent); border: 1px solid var(--border); box-shadow: var(--shadow-lg); font-size: 12.5px; backdrop-filter: blur(8px); -webkit-backdrop-filter: blur(8px); opacity: 0; transform: translateY(4px); transition: opacity .12s, transform .12s; }
.tip.show { opacity: 1; transform: none; }
.tip-title { font-weight: 700; font-size: 13px; margin-bottom: 6px; display: flex; justify-content: space-between; gap: 14px; }
.tip-row { display: grid; grid-template-columns: 10px minmax(0, 1fr) auto; gap: 8px; align-items: center; padding: 2px 0; }
.tip-row .sw { width: 9px; height: 9px; border-radius: 3px; }
.tip-row .k { color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tip-row .v { font-weight: 650; }
.tip-sep { height: 1px; background: var(--border); margin: 6px 0; }
.tip-note { color: var(--muted); font-size: 11.5px; margin-top: 4px; }

footer.foot { margin-top: 36px; padding-top: 16px; border-top: 1px solid var(--border); display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; font-size: 12px; color: var(--muted); }
noscript { display: block; padding: 32px; text-align: center; }

@media (max-width: 1180px) {
  .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .g-main, .g-models { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 760px) {
  .bar-inner, main { padding-left: 16px; padding-right: 16px; }
  .brand-text span { display: none; }
  .bar-row { gap: 10px; }
  .controls { gap: 8px 12px; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; padding-bottom: 10px; }
  .controls::-webkit-scrollbar { display: none; }
  .pills { flex-wrap: nowrap; }
  .control-label { display: none; }
  .kpis { grid-template-columns: minmax(0, 1fr); }
  .g-2 { grid-template-columns: minmax(0, 1fr); }
  .donut-wrap { grid-template-columns: minmax(0, 1fr); justify-items: center; }
  .donut-wrap .legend-list { width: 100%; }
  .wbar { grid-template-columns: minmax(0, 1fr) 120px; }
  .wbar-tracks { grid-column: 1 / -1; grid-row: 2; }
  .card { padding: 16px; }
  html { scroll-padding-top: 190px; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
}
@media print {
  .topbar, .tip, .table-tools .search, .more-row { display: none !important; }
  body { background: #fff; }
  .card, details.fold { box-shadow: none; break-inside: avoid; }
  details.fold > .fold-body { display: block; }
}
"""


JAVASCRIPT = r"""
'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const NS = 'http://www.w3.org/2000/svg';
  const config = JSON.parse($('report-config').textContent);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const STORE = 'usage-report:';

  // ---------- formatting ----------
  const fixed = (value, digits) => Number(value).toLocaleString('en-US', {minimumFractionDigits: digits, maximumFractionDigits: digits});
  const money = value => value == null || !Number.isFinite(Number(value)) ? '—' : (value < 0 ? '-$' : '$') + fixed(Math.abs(value), 2);
  const moneyShort = value => {
    if (value == null || !Number.isFinite(Number(value))) return '—';
    const abs = Math.abs(value), sign = value < 0 ? '-$' : '$';
    if (abs >= 1e6) return sign + fixed(abs / 1e6, 2) + 'M';
    if (abs >= 1e4) return sign + fixed(abs / 1e3, 1) + 'K';
    if (abs >= 100) return sign + fixed(abs, 0);
    return sign + fixed(abs, 2);
  };
  const number = value => value == null ? '—' : Number(value).toLocaleString('en-US', {maximumFractionDigits: 1});
  const whole = value => value == null ? '—' : Math.round(value).toLocaleString('en-US');
  const pct = value => value == null || !Number.isFinite(Number(value)) ? '—' : number(value) + '%';
  const tokens = value => {
    if (value == null || !Number.isFinite(Number(value))) return '—';
    const abs = Math.abs(value);
    const [divisor, suffix] = abs >= 1e12 ? [1e12, 'T'] : abs >= 1e9 ? [1e9, 'B'] : abs >= 1e6 ? [1e6, 'M'] : abs >= 1e3 ? [1e3, 'K'] : [1, ''];
    const scaled = value / divisor;
    return scaled.toLocaleString('en-US', {maximumFractionDigits: divisor === 1 ? 0 : Math.abs(scaled) < 10 ? 2 : Math.abs(scaled) < 100 ? 1 : 0}) + suffix;
  };
  const pad = n => String(n).padStart(2, '0');
  const asDate = value => {
    if (!value) return null;
    const date = new Date(/(?:Z|[+-]\d{2}:\d{2})$/.test(value) ? value : String(value).replace(' ', 'T') + 'Z');
    return Number.isFinite(date.getTime()) ? date : null;
  };
  const localTime = value => {
    const date = asDate(value);
    return date ? date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes()) : '—';
  };
  const shortTime = value => { const d = asDate(value); return d ? pad(d.getMonth() + 1) + '/' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) : '—'; };
  const localDay = value => { const d = new Date(value); return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); };
  const dayLabel = day => day.slice(5).replace('-', '/');
  const duration = hours => hours == null ? '—' : hours < 1 ? Math.round(hours * 60) + ' 分' : hours < 48 ? number(hours) + ' 小時' : number(hours / 24) + ' 天';
  const relative = (value, now) => {
    const date = asDate(value); if (!date) return '—';
    const minutes = Math.round((date.getTime() - now) / 60000), abs = Math.abs(minutes);
    const text = abs < 60 ? abs + ' 分鐘' : abs < 2880 ? Math.round(abs / 60) + ' 小時' : Math.round(abs / 1440) + ' 天';
    return minutes >= 0 ? text + '後' : text + '前';
  };

  // ---------- DOM helpers (setAttribute/append only, so they also run in a minimal DOM) ----------
  function el(tag, attrs = {}, text) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) if (value != null && value !== false) node.setAttribute(key, String(value));
    if (text != null) node.textContent = text;
    return node;
  }
  function h(tag, attrs, ...children) {
    const node = el(tag, attrs || {});
    for (const child of children.flat()) if (child != null && child !== false) node.append(typeof child === 'object' ? child : el('span', {}, String(child)));
    return node;
  }
  function svg(tag, attrs = {}, text) {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs)) if (value != null) node.setAttribute(key, String(value));
    if (text != null) node.textContent = text;
    return node;
  }
  function replace(id, ...nodes) { $(id).replaceChildren(...nodes); }
  const label2 = (zh, en) => { const node = el('span', {class: 'lbl'}); node.append(el('span', {}, zh)); if (en) node.append(el('span', {class: 'en'}, en)); return node; };
  const th = (text, attrs = {}) => el('th', {scope: 'col', ...attrs}, text);
  const thLabel = (zh, en, attrs = {}) => { const node = el('th', {scope: 'col', ...attrs}); node.append(label2(zh, en)); return node; };
  const td = (text, attrs = {}) => el('td', attrs, text);
  const tokenNode = (value, prefix = '', tag = 'span') =>
    el(tag, value == null ? {} : {title: Number(value).toLocaleString('en-US') + ' tokens'}, value == null ? '—' : prefix + tokens(value));
  function wrapTable(table, name) {
    const wrapper = el('div', {class: 'table-scroll', role: 'region', 'aria-label': name, tabindex: 0});
    wrapper.append(table); return wrapper;
  }

  // ---------- data helpers ----------
  const family = key => key.replace(/\[1m\]$/, '');
  const isLong = key => key.endsWith('[1m]');
  const entries = bucket => Object.entries(bucket || {}).filter(([key, value]) => !key.startsWith('_') && value && typeof value === 'object');
  const sum = (values, field) => values.reduce((total, v) => total + (Number(typeof field === 'function' ? field(v) : v[field]) || 0), 0);
  const median = values => {
    const list = values.filter(v => Number.isFinite(v)).sort((a, b) => a - b);
    if (!list.length) return null;
    const mid = Math.floor(list.length / 2);
    return list.length % 2 ? list[mid] : (list[mid - 1] + list[mid]) / 2;
  };
  const FIELDS = ['input', 'cached', 'output', 'requests', 'usd', 'wusd', 'credits', 'credits_fast', 'api_usd_from_credits', 'fast_requests'];
  const blank = () => Object.fromEntries(FIELDS.map(f => [f, 0]));
  function quotaTable() {
    return (data && data.meta && data.meta.quota_weights) || config.quotaWeights || {default_multiplier: 1, models: {}, prefix_rules: []};
  }
  function multiplierOf(model) {
    const table = quotaTable(), entry = (table.models || {})[model];
    if (entry && Number(entry.quota_multiplier) > 0) return Number(entry.quota_multiplier);
    const rule = (table.prefix_rules || []).filter(r => r.prefix && model.startsWith(r.prefix) && Number(r.quota_multiplier) > 0)
      .sort((a, b) => b.prefix.length - a.prefix.length)[0];
    return rule ? Number(rule.quota_multiplier) : Number(table.default_multiplier) || 1;
  }
  const boostLabel = model => {
    const entry = (quotaTable().models || {})[model];
    return entry && entry.label ? entry.label : multiplierOf(model) + '×';
  };
  // Quota-weighted USD: collector field when present, otherwise raw usd / multiplier (older usage JSON).
  const weightedOf = (bucket, model) => typeof bucket.usd_quota_weighted === 'number' ? bucket.usd_quota_weighted :
    (Number(bucket.usd) || 0) / multiplierOf(model);
  function addInto(dest, value, model) {
    for (const field of FIELDS) dest[field] += field === 'wusd' ? weightedOf(value, model) : Number(value[field]) || 0;
    return dest;
  }
  function mergeBucket(target, bucket) {
    for (const [key, value] of entries(bucket)) {
      if (!target.has(key)) target.set(key, blank());
      addInto(target.get(key), value, value.model || family(key));
    }
    return target;
  }
  const totalOf = models => { const t = blank(); for (const v of models.values()) for (const f of FIELDS) t[f] += v[f]; return t; };

  // ---------- palette ----------
  const FAMILY_HUES = [['astra', 262], ['sol', 221], ['terra', 168], ['luna', 36], ['auto-review', 205], ['claude', 18], ['cyber', 330], ['rosalind', 300]];
  let paletteIndex = new Map();
  function color(model) {
    const base = family(model), dark = document.documentElement && document.documentElement.getAttribute && document.documentElement.getAttribute('data-theme') === 'dark';
    const match = FAMILY_HUES.find(([name]) => base.includes(name));
    if (base === '其他') return dark ? 'hsl(220 10% 55%)' : 'hsl(220 9% 62%)';
    if (!match) return dark ? 'hsl(215 14% 62%)' : 'hsl(215 14% 52%)';
    const rank = paletteIndex.get(base) || 0, hue = match[1];
    const sat = match[0] === 'auto-review' ? 18 : 72 - rank * 6;
    const light = dark ? 72 - rank * 12 : 50 + rank * 13;
    return 'hsl(' + hue + ' ' + Math.max(30, sat) + '% ' + Math.max(28, Math.min(80, light)) + '%)';
  }
  function buildPalette(models) {
    paletteIndex = new Map();
    const groups = new Map();
    for (const model of models) {
      const match = FAMILY_HUES.find(([name]) => model.includes(name));
      const name = match ? match[0] : 'other';
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name).push(model);
    }
    // Newest version first in each family gets the strongest shade.
    const version = m => (m.match(/(\d+(?:\.\d+)?)/) || [0, 0])[1] * 1;
    for (const list of groups.values()) list.sort((a, b) => version(b) - version(a) || a.localeCompare(b)).forEach((m, i) => paletteIndex.set(m, i));
  }
  const swatch = (model, cls = 'sw') => { const node = el('i', {class: cls, 'aria-hidden': 'true'}); node.style.background = color(model); return node; };

  // ---------- validation ----------
  function validate(data) {
    const object = v => v && typeof v === 'object' && !Array.isArray(v);
    const finite = v => typeof v === 'number' && Number.isFinite(v) && v >= 0;
    const bucket = b => object(b) && Object.entries(b).every(([k, v]) => k.startsWith('_') ? (k !== '_usage_pct' || finite(v)) :
      object(v) && ['input', 'cached', 'output', 'requests', 'usd'].every(f => finite(v[f])));
    if (!object(data) || !object(data.meta) || !Array.isArray(data.meta.accounts) ||
        !data.meta.accounts.every(a => typeof a === 'string') || !object(data.daily) || !Array.isArray(data.cycles) ||
        !Object.entries(data.daily).every(([day, accounts]) => /^\d{4}-\d{2}-\d{2}$/.test(day) && object(accounts) && Object.values(accounts).every(bucket)) ||
        !data.cycles.every(c => object(c) && typeof c.account === 'string' && typeof c.start === 'string' && typeof c.end === 'string' &&
          typeof c.complete === 'boolean' && finite(c.usd) && bucket(c.by_model))) {
      throw new Error('Invalid usage JSON format');
    }
    const utc = v => typeof v === 'string' && /Z$/.test(v) && Number.isFinite(Date.parse(v));
    if (!object(data.hourly) || !Object.entries(data.hourly).every(([hour, accounts]) =>
        /^\d{4}-\d{2}-\d{2}T\d{2}:00Z$/.test(hour) && utc(hour) && object(accounts) && Object.values(accounts).every(bucket)) ||
        !data.cycles.every(c => utc(c.start_utc) && utc(c.end_utc) && utc(c.peak_at_utc))) {
      throw new Error('UTC hourly buckets and cycle timestamps are required; regenerate usage JSON');
    }
    if (data.weekly_windows != null && (!Array.isArray(data.weekly_windows) ||
        !Number.isInteger(data.meta.windows) || data.meta.windows < 1 || typeof data.meta.baseline_account !== 'string' ||
        (data.account_comparison != null && (!Array.isArray(data.account_comparison) ||
          !data.account_comparison.every(c => object(c) && typeof c.account === 'string' && finite(c.resets_at) &&
            object(c.ratios_to_baseline) && (c.ratios_to_baseline.usd == null || finite(c.ratios_to_baseline.usd))))) ||
        !data.weekly_windows.every(w => object(w) && typeof w.account === 'string' && typeof w.plan === 'string' &&
          finite(w.resets_at) && typeof w.resets_at_utc === 'string' &&
          /(?:Z|[+-]\d{2}:\d{2})$/.test(w.resets_at_utc) && Number.isFinite(Date.parse(w.resets_at_utc)) &&
          ([w.start_pct, w.peak_pct, w.end_pct, w.consumed_pct].every(finite) ||
            ([w.start_pct, w.peak_pct, w.end_pct, w.consumed_pct].every(v => v === null) &&
              w.partial === true && w.complete === false && Array.isArray(w.partial_reasons) &&
              w.partial_reasons.includes('no percentage samples'))) &&
          object(w.quota_funded) && object(w.over_limit) && object(w.per_1_percent) &&
          [w.quota_funded, w.over_limit].every(v => finite(v.input) && finite(v.usd)) &&
          (w.per_1_percent.usd == null || finite(w.per_1_percent.usd)) &&
          (w.purchased_credits_used == null || finite(w.purchased_credits_used)) &&
          (w.purchased_credits_reason == null || typeof w.purchased_credits_reason === 'string') &&
          Array.isArray(w.partial_reasons) && w.partial_reasons.every(v => typeof v === 'string')))) {
      throw new Error('Weekly window comparison data is invalid; regenerate usage JSON and reload the report');
    }
    if (data.sessions != null && (!Array.isArray(data.sessions) || !data.sessions.every(s => object(s) &&
        typeof s.account === 'string' && finite(s.usd) && utc(s.start_utc) && utc(s.end_utc)))) {
      throw new Error('Invalid sessions list; regenerate usage JSON');
    }
    const groups = data.summary && data.summary.per_model_full_window;
    if (groups != null && (!object(groups) || Object.values(groups).some(v => !object(v) ||
        !['windows', 'avg_hours_per_window', 'avg_input_per_window', 'avg_output_per_window',
          'avg_usd_per_window', 'usd_per_pct', 'input_per_pct', 'long_share_of_input'].every(f => finite(v[f])) ||
        !Array.isArray(v.accounts) || !v.accounts.every(a => typeof a === 'string')))) {
      throw new Error('Invalid full-window model summary format');
    }
    return data;
  }

  // ---------- state ----------
  let data, days = [], localDaily = new Map(), modelKeys = [], baseModels = [];
  const state = {range: '30', accounts: null, mode: 'weighted', metric: 'usd', hidden: new Set(), hiddenTypes: new Set(), animate: true};
  const isWeighted = () => state.mode === 'weighted';
  const valueOf = m => isWeighted() ? m.wusd : m.usd;
  const modeName = () => isWeighted() ? '實際扣抵額度（3× 額度加權）' : '原始 API 價值（官方牌價）';
  const modeShort = () => isWeighted() ? '實際扣抵（加權）' : '原始 API 牌價';
  const selectedAccounts = () => !data ? [] : state.accounts ? data.meta.accounts.filter(a => state.accounts.has(a)) : data.meta.accounts;
  const accountSelected = account => !state.accounts || state.accounts.has(account);
  const complete = c => c.peak_pct >= ((data.meta.complete_pct != null) ? data.meta.complete_pct : 95);

  function rebucketHourly() {
    localDaily = new Map();
    for (const [hour, accounts] of Object.entries(data.hourly)) {
      const day = localDay(hour);
      if (!localDaily.has(day)) localDaily.set(day, new Map());
      const daily = localDaily.get(day);
      for (const [account, bucket] of Object.entries(accounts)) {
        if (!daily.has(account)) daily.set(account, {models: new Map(), quota: null});
        const dest = daily.get(account);
        mergeBucket(dest.models, bucket);
        if (typeof bucket._usage_pct === 'number') dest.quota = (dest.quota || 0) + bucket._usage_pct;
      }
    }
  }
  function calendarDays() {
    const observed = [...localDaily.keys()].sort();
    const first = data.meta.since || observed[0], last = data.meta.until || observed[observed.length - 1];
    if (!first || !last) return observed;
    const start = Date.parse([first, ...observed].sort()[0] + 'T00:00:00Z');
    const end = Date.parse([last, ...observed].sort().slice(-1)[0] + 'T00:00:00Z'), result = [];
    for (let stamp = start; stamp <= end; stamp += 86400000) result.push(new Date(stamp).toISOString().slice(0, 10));
    return result;
  }
  const rangeDays = () => state.range === 'all' ? days : days.slice(-Number(state.range));
  function dayRows() {
    const accounts = selectedAccounts();
    return rangeDays().map(day => {
      const models = new Map(), perAccount = new Map();
      let quota = null, observed = false;
      for (const acc of accounts) {
        const bucket = localDaily.get(day) && localDaily.get(day).get(acc);
        if (!bucket) continue;
        observed = true;
        for (const [key, value] of bucket.models) {
          if (!models.has(key)) models.set(key, blank());
          const dest = models.get(key); for (const f of FIELDS) dest[f] += value[f];
        }
        const total = totalOf(bucket.models);
        perAccount.set(acc, {usd: total.usd, wusd: total.wusd, quota: bucket.quota});
        if (bucket.quota != null) quota = (quota || 0) + bucket.quota;
      }
      return {day, models, perAccount, quota, observed, total: totalOf(models)};
    });
  }
  // Charts group short and [1m] keys of one model; tables keep every key.
  function byModel(models) {
    const out = new Map();
    for (const [key, value] of models) {
      const base = family(key);
      if (!out.has(base)) out.set(base, blank());
      const dest = out.get(base); for (const f of FIELDS) dest[f] += value[f];
    }
    return out;
  }
  function seriesFor(rows) {
    const totals = new Map();
    for (const row of rows) for (const [base, v] of byModel(row.models)) totals.set(base, (totals.get(base) || 0) + v.usd + v.wusd);
    const ranked = [...totals].filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).map(([k]) => k);
    const top = ranked.slice(0, 7), rest = ranked.slice(7);
    return {series: rest.length ? [...top, '其他'] : top, rest: new Set(rest)};
  }
  const seriesValue = (models, name, rest, pick) => {
    if (name === '其他') { let total = 0; for (const [base, v] of models) if (rest.has(base)) total += pick(v); return total; }
    const v = models.get(name); return v ? pick(v) : 0;
  };

  // ---------- tooltip ----------
  let tipTimer = null;
  function tipShow(build, x, y) {
    const tip = $('tip'); clearTimeout(tipTimer);
    tip.replaceChildren(...build());
    tip.hidden = false; tip.classList.add('show');
    const box = tip.getBoundingClientRect();
    let left = x + 16, top = y + 14;
    if (left + box.width > innerWidth - 10) left = x - box.width - 16;
    if (top + box.height > innerHeight - 10) top = y - box.height - 14;
    tip.style.left = Math.max(10, left) + 'px'; tip.style.top = Math.max(10, top) + 'px';
  }
  function tipHide() {
    const tip = $('tip'); tip.classList.remove('show');
    clearTimeout(tipTimer); tipTimer = setTimeout(() => { tip.hidden = true; }, 140);
  }
  const tipTitle = (left, right) => h('div', {class: 'tip-title'}, el('span', {}, left), right != null ? el('span', {}, right) : null);
  const tipRow = (colorValue, key, value, extra) => {
    const row = el('div', {class: 'tip-row'}), sw = el('i', {class: 'sw'});
    if (colorValue) sw.style.background = colorValue;
    row.append(sw, el('span', {class: 'k'}, key), el('span', {class: 'v'}, value));
    if (extra) row.title = extra;
    return row;
  };
  const tipSep = () => el('div', {class: 'tip-sep'});
  const tipNote = text => el('div', {class: 'tip-note'}, text);
  function bindTip(node, build) {
    node.addEventListener('pointermove', event => tipShow(build, event.clientX, event.clientY));
    node.addEventListener('pointerleave', tipHide);
    node.addEventListener('focus', () => { const r = node.getBoundingClientRect(); tipShow(build, r.left + r.width / 2, r.top + r.height / 2); });
    node.addEventListener('blur', tipHide);
  }

  // ---------- generic sortable / searchable table ----------
  function dataTable(host, spec) {
    const {columns, rows, caption, pageSize = 30, search = true, footer, empty = '沒有資料。', name = caption} = spec;
    let sortKey = spec.sort ? spec.sort[0] : null, sortDir = spec.sort ? spec.sort[1] : 'desc', query = '', limit = pageSize;
    const tools = el('div', {class: 'table-tools'});
    const count = el('span', {class: 'micro'});
    let input = null;
    if (search) {
      const box = el('label', {class: 'search'});
      box.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
      input = el('input', {type: 'search', placeholder: spec.placeholder || '搜尋…', 'aria-label': '搜尋 ' + (name || '')});
      box.append(input); tools.append(box);
      input.addEventListener('input', () => { query = input.value.trim().toLowerCase(); limit = pageSize; draw(); });
    }
    tools.append(count);
    const table = el('table'), head = el('thead'), headRow = el('tr'), body = el('tbody');
    if (caption) table.append(el('caption', {}, caption));
    const headers = columns.map(col => {
      const cell = el('th', {scope: 'col', class: col.left ? 'left' : null});
      if (col.sortable === false) cell.append(label2(col.zh, col.en));
      else {
        const button = el('button', {type: 'button', class: 'sort-btn'}); button.append(label2(col.zh, col.en));
        button.addEventListener('click', () => {
          if (sortKey === col.key) sortDir = sortDir === 'desc' ? 'asc' : 'desc';
          else { sortKey = col.key; sortDir = col.left ? 'asc' : 'desc'; }
          draw();
        });
        cell.append(button);
      }
      headRow.append(cell); return cell;
    });
    head.append(headRow); table.append(head, body);
    if (footer) { const foot = el('tfoot'); foot.append(footer); table.append(foot); }
    const more = el('div', {class: 'more-row'}), moreButton = el('button', {type: 'button', class: 'btn'});
    more.append(moreButton);
    moreButton.addEventListener('click', () => { limit += pageSize * 2; draw(); });
    function draw() {
      const visible = rows.filter(row => !query || (row._search || '').toLowerCase().includes(query));
      const col = columns.find(c => c.key === sortKey);
      if (col) {
        const valueOfCol = col.sort || (r => r[col.key]);
        visible.sort((a, b) => {
          const x = valueOfCol(a), y = valueOfCol(b);
          const cmp = typeof x === 'string' || typeof y === 'string' ? String(x == null ? '' : x).localeCompare(String(y == null ? '' : y)) : (x == null ? -Infinity : x) - (y == null ? -Infinity : y);
          return sortDir === 'asc' ? cmp : -cmp;
        });
      }
      headers.forEach((cell, i) => cell.setAttribute('aria-sort', columns[i].key === sortKey ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'));
      const shown = visible.slice(0, limit);
      body.replaceChildren(...(shown.length ? shown.map(row => {
        const tr = el('tr');
        for (const c of columns) {
          const content = c.render ? c.render(row) : row[c.key];
          const cell = el(c.header ? 'th' : 'td', {class: [c.left ? 'left' : '', c.cls ? (typeof c.cls === 'function' ? c.cls(row) : c.cls) : ''].join(' ').trim() || null, scope: c.header ? 'row' : null});
          if (content != null && typeof content === 'object') cell.append(content); else cell.textContent = content == null ? '—' : String(content);
          if (c.title) { const t = c.title(row); if (t) cell.title = t; }
          tr.append(cell);
        }
        return tr;
      }) : [h('tr', {}, el('td', {colspan: columns.length, class: 'left muted'}, empty))]));
      count.textContent = (query ? visible.length + ' / ' : '') + rows.length + ' 筆';
      more.hidden = visible.length <= limit;
      moreButton.textContent = '顯示更多（尚有 ' + (visible.length - limit) + ' 筆）';
    }
    draw();
    host.replaceChildren(tools, wrapTable(table, name || ''), more);
  }

  // ---------- KPI ----------
  function sparkline(values, colorValue) {
    const width = 240, height = 38, max = Math.max(...values, 0) || 1;
    const node = svg('svg', {class: 'spark', viewBox: '0 0 ' + width + ' ' + height, preserveAspectRatio: 'none', 'aria-hidden': 'true'});
    if (values.length < 2) return node;
    const step = width / (values.length - 1);
    const points = values.map((v, i) => [i * step, height - 3 - v / max * (height - 6)]);
    const line = points.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join('');
    const id = 'spark-' + Math.random().toString(36).slice(2, 8);
    const defs = svg('defs'), gradient = svg('linearGradient', {id, x1: 0, x2: 0, y1: 0, y2: 1});
    gradient.append(svg('stop', {offset: '0%', 'stop-color': colorValue, 'stop-opacity': .28}), svg('stop', {offset: '100%', 'stop-color': colorValue, 'stop-opacity': 0}));
    defs.append(gradient);
    node.append(defs, svg('path', {d: line + 'L' + width + ' ' + height + 'L0 ' + height + 'Z', fill: 'url(#' + id + ')'}),
      svg('path', {d: line, fill: 'none', stroke: colorValue, 'stroke-width': 1.8, 'vector-effect': 'non-scaling-stroke', 'stroke-linejoin': 'round'}));
    return node;
  }
  function renderKpis(rows) {
    const total = totalOf(new Map(rows.map((r, i) => [i, r.total])));
    const observedDays = rows.filter(r => r.observed).length;
    const quotaPctTotal = sum(rows.filter(r => r.quota != null), r => r.quota);
    const hasQuotaObs = rows.some(r => r.quota != null);
    const boosted = new Map();
    for (const row of rows) for (const [base, v] of byModel(row.models)) {
      if (multiplierOf(base) === 1) continue;
      if (!boosted.has(base)) boosted.set(base, blank());
      const dest = boosted.get(base); for (const f of FIELDS) dest[f] += v[f];
    }
    const boostTotal = totalOf(boosted);
    const saved = total.usd - total.wusd;
    const boostedNames = [...boosted.keys()];

    // Live context banner explaining which metric the charts below plot.
    const banner = $('mode-banner');
    banner.className = 'mode-banner ' + (isWeighted() ? 'is-weighted' : 'is-raw');
    const bannerMain = el('div', {class: 'mode-banner-main'});
    bannerMain.append(
      el('span', {class: 'badge ' + (isWeighted() ? 'boost' : '')}, isWeighted() ? '目前圖表主軸：實際扣抵額度（加權 3×）' : '目前圖表主軸：原始 API 價值（未加權牌價）'),
      el('span', {}, isWeighted()
        ? '下方長條圖與甜甜圈圖以「實際扣抵訂閱額度」繪製（gpt-6.3-astra 按 1/3 折算），虛線框與灰柱為原始 API 牌價供對照；滑鼠移入任一圖表皆同時顯示兩組數字。'
        : '下方長條圖與甜甜圈圖以「官方 API 原始牌價」繪製（未折算 3× 促銷）；要看實際扣抵訂閱額度，請看紫色欄位或切換為「實際扣抵額度（3× 加權）」。')
    );
    const switchBtn = el('button', {type: 'button', class: 'btn', 'data-mode': isWeighted() ? 'raw' : 'weighted'},
      isWeighted() ? '切換看原始 API 牌價' : '切回實際扣抵額度（建議）');
    banner.replaceChildren(bannerMain, switchBtn);

    // 3-pillar unmistakable hero comparison (Weighted Quota Draw vs Raw API List Value vs 3x Savings).
    const cWeighted = h('article', {class: 'hcard primary'},
      h('div', {class: 'hcard-tag'}, label2('實際扣抵額度（額度加權）', 'Actual subscription quota draw'),
        boostedNames.length ? el('span', {class: 'badge boost'}, boostedNames.map(boostLabel).join(' · ')) : el('span', {class: 'badge'}, '1× 標準')),
      h('div', {class: 'hcard-num'}, moneyShort(total.wusd), el('small', {}, total.usd ? '佔原始牌價 ' + number(total.wusd / total.usd * 100) + '%' : '')),
      el('div', {class: 'hcard-desc'}, '這是真正消耗訂閱額度的等值金額：標準模型 1:1 計算，gpt-6.3-astra 因享 3 倍額度只以 1/3 扣抵。'),
      h('div', {class: 'hcard-quota'},
        hasQuotaObs
          ? h('span', {}, '實測消耗週額度 ', el('b', {}, number(quotaPctTotal) + '%'), '（約 ', el('b', {}, number(quotaPctTotal / 100) + ' 個'), ' 100% 滿額週期）')
          : el('span', {}, '此範圍無每週額度百分比樣本'),
        h('span', {}, '日均實扣 ', el('b', {}, moneyShort(observedDays ? total.wusd / observedDays : 0)))));
    cWeighted.title = '額度加權 = 原始 API 價值 ÷ 額度倍率。實扣 ' + money(total.wusd) + ' USD（原始 ' + money(total.usd) + ' USD）';

    const cRaw = h('article', {class: 'hcard'},
      h('div', {class: 'hcard-tag'}, label2('原始 API 價值（官方牌價）', 'Raw official API list value'), el('span', {class: 'badge'}, '未加權參考')),
      h('div', {class: 'hcard-num'}, moneyShort(total.usd), el('small', {}, 'API 等值')),
      el('div', {class: 'hcard-desc'}, '若全部用量直接按官方 API 定價計費的總價；僅供衡量工作量與對比，非實際帳單金額也非實際扣抵額度。'),
      h('div', {class: 'hcard-quota'},
        h('span', {}, '日均牌價 ', el('b', {}, moneyShort(observedDays ? total.usd / observedDays : 0))),
        h('span', {}, '請求數 ', el('b', {}, whole(total.requests))),
        h('span', {}, '有紀錄天數 ', el('b', {}, observedDays + ' 天'))));
    cRaw.title = money(total.usd) + ' USD（官方 API 等值，非實際支付金額）';

    const cSaved = h('article', {class: 'hcard saving'},
      h('div', {class: 'hcard-tag'}, label2('3× 額度優惠省下', 'Saved by 3× quota boost'), el('span', {class: 'badge good'}, saved > 0 ? '少扣 ' + number(total.usd ? saved / total.usd * 100 : 0) + '%' : '無加權差異')),
      h('div', {class: 'hcard-num'}, moneyShort(saved), el('small', {}, saved > 0 ? '額度折抵' : '')),
      h('div', {class: 'compare'},
        h('div', {class: 'compare-row'}, el('span', {}, '原始牌價'), h('div', {class: 'compare-track'}, (() => { const f = el('div', {class: 'compare-fill'}); f.style.width = '100%'; return f; })()), el('span', {}, moneyShort(total.usd))),
        h('div', {class: 'compare-row'}, el('span', {}, '實際扣抵'), h('div', {class: 'compare-track'}, (() => { const f = el('div', {class: 'compare-fill w'}); f.style.width = (total.usd ? total.wusd / total.usd * 100 : 0) + '%'; return f; })()), el('span', {}, moneyShort(total.wusd)))),
      h('div', {class: 'hcard-quota'},
        boostTotal.usd
          ? h('span', {}, boostedNames.map(m => m.replace(/^gpt-/, '')).join(' + ') + '：原始 ', el('b', {}, moneyShort(boostTotal.usd)), ' → 實扣 ', el('b', {}, moneyShort(boostTotal.wusd)), '（', whole(boostTotal.requests), ' 次請求）')
          : el('span', {}, '所選範圍尚無使用 3× 加權模型')));
    replace('hero-compare', cWeighted, cRaw, cSaved);

    const uncached = Math.max(0, total.input - total.cached), allTokens = total.input + total.output;
    const hit = total.input ? total.cached / total.input * 100 : 0;
    const tokenParts = [['未快取輸入', uncached, 'var(--accent)'], ['快取輸入', total.cached, 'color-mix(in srgb, var(--accent) 35%, var(--surface-3))'], ['輸出', total.output, 'var(--boost)']];
    const stack = el('div', {class: 'stackbar', 'aria-hidden': 'true'});
    for (const [, value, c] of tokenParts) { const s = el('span'); s.style.width = (allTokens ? value / allTokens * 100 : 0) + '%'; s.style.background = c; stack.append(s); }
    const legend = el('div', {class: 'legend-mini'});
    for (const [name, value, c] of tokenParts) { const item = el('span', {title: Number(value).toLocaleString('en-US') + ' tokens'}); const i = el('i'); i.style.background = c; item.append(i, el('span', {}, name + ' ' + tokens(value))); legend.append(item); }
    const tokenCard = h('article', {class: 'card kpi'},
      h('div', {class: 'kpi-label'}, label2('Token 總量', 'Tokens'), el('span', {class: 'badge ' + (hit >= 80 ? 'good' : hit >= 50 ? '' : 'warn'), title: '快取命中率 = 快取輸入 ÷ 輸入'}, '快取命中 ' + number(hit) + '%')),
      el('div', {class: 'kpi-value', title: Number(allTokens).toLocaleString('en-US') + ' tokens'}, tokens(allTokens)),
      stack, legend);

    const now = Date.parse(data.meta.generated_utc || '') || Date.now();
    const accounts = selectedAccounts();
    const active = accounts.filter(acc => rows.some(r => r.perAccount.has(acc)));
    const util = el('div', {class: 'util'});
    const current = data.current || {};
    const ranked = accounts.map(acc => [acc, current[acc] || {}]).sort((a, b) => (b[1].weekly_used_percent || -1) - (a[1].weekly_used_percent || -1));
    for (const [acc, value] of ranked.slice(0, 5)) {
      const reset = Date.parse(value.weekly_resets_at_utc || ''), stale = Number.isFinite(reset) && reset < now;
      const used = value.weekly_used_percent == null || stale ? null : Math.min(100, Math.max(0, value.weekly_used_percent));
      const meter = el('div', {class: 'meter' + (used != null && used >= 85 ? ' hot' : '') + (stale ? ' reset' : '')}), fill = el('i');
      fill.style.width = (used || 0) + '%'; meter.append(fill);
      util.append(h('div', {class: 'util-row', title: stale ? '上次紀錄後已重置' : '最新觀測的每週額度使用率'}, el('span', {}, acc), meter, el('span', {}, stale ? '已重置' : pct(used))));
    }
    const weeklyValues = accounts.map(acc => current[acc] && current[acc].weekly_used_percent).filter(v => v != null);
    const accountsCard = h('article', {class: 'card kpi'},
      h('div', {class: 'kpi-label'}, label2('各帳號最新實際週額度', 'Live weekly quota'), el('span', {class: 'badge'}, active.length + ' / ' + accounts.length + ' 活躍')),
      h('div', {class: 'kpi-value'}, String(active.length), el('small', {}, '個活躍帳號')),
      weeklyValues.length ? util : el('p', {class: 'micro'}, '此資料沒有每週額度樣本。'),
      el('div', {class: 'kpi-foot'}, data.current ? '平均已用每週額度 ' + pct(weeklyValues.length ? weeklyValues.reduce((a, b) => a + b, 0) / weeklyValues.length : null) : ''));
    replace('kpis', tokenCard, accountsCard);

    // Sync section mode badges so charts never look ambiguous after scrolling.
    document.querySelectorAll('[data-mode-badge]').forEach(node => {
      node.className = 'pill-mode ' + (isWeighted() ? 'weighted' : 'raw');
      node.textContent = '目前主軸：' + modeShort();
    });
  }

  // ---------- monthly breakdown (all observed months for selected accounts) ----------
  function renderMonthly() {
    const accounts = selectedAccounts();
    const months = new Map();
    for (const day of days) {
      const month = day.slice(0, 7);
      const dayMap = localDaily.get(day);
      if (!dayMap) continue;
      let observedDay = false;
      for (const acc of accounts) {
        const bucket = dayMap.get(acc);
        if (!bucket) continue;
        if (!months.has(month)) months.set(month, {month, usd: 0, wusd: 0, requests: 0, input: 0, cached: 0, output: 0, credits: 0, quota: 0, hasQuota: false, days: new Set(), accounts: new Set(), models: new Map()});
        const m = months.get(month);
        observedDay = true;
        m.accounts.add(acc);
        if (bucket.quota != null) { m.quota += bucket.quota; m.hasQuota = true; }
        for (const [key, v] of bucket.models) {
          m.usd += v.usd; m.wusd += v.wusd; m.requests += v.requests; m.input += v.input; m.cached += v.cached; m.output += v.output; m.credits += v.credits;
          const base = family(key);
          m.models.set(base, (m.models.get(base) || 0) + v.usd);
        }
      }
      if (observedDay) months.get(month).days.add(day);
    }
    const list = [...months.values()].sort((a, b) => a.month.localeCompare(b.month)).map(m => {
      const lead = [...m.models.entries()].sort((a, b) => b[1] - a[1])[0];
      return {month: m.month, daysCount: m.days.size, acctCount: m.accounts.size, quota: m.hasQuota ? m.quota : null,
        cyclesEq: m.hasQuota ? m.quota / 100 : null, usd: m.usd, wusd: m.wusd, save: m.usd - m.wusd,
        requests: m.requests, tokensAll: m.input + m.output, lead: lead ? lead[0] : null, _search: m.month + ' ' + (lead ? lead[0] : '')};
    });
    const host = $('monthly-chart');
    if (!list.length) {
      host.replaceChildren(el('div', {class: 'empty'}, '沒有可彙整的月資料。'));
      $('monthly-table').replaceChildren();
      return;
    }
    const width = chartWidth(host), height = 270, left = 60, right = width - 54, top = 16, bottom = height - 32, plotH = bottom - top;
    const maxUsd = niceMax(Math.max(...list.map(m => m.usd)) * 1.06);
    const hasQ = list.some(m => m.quota != null);
    const maxQ = niceMax(Math.max(100, ...list.map(m => m.quota || 0)) * 1.06);
    const slot = (right - left) / list.length, groupW = Math.min(54, slot * .70), barW = groupW / 2 - 1.5;
    const chart = svg('svg', {viewBox: '0 0 ' + width + ' ' + height, height, role: 'img', 'aria-label': '各月原始 API 價值與實際扣抵額度比較'});
    for (let i = 0; i <= 4; i++) {
      const y = bottom - i / 4 * plotH;
      chart.append(svg('line', {x1: left, x2: right, y1: y, y2: y, class: 'grid-line'}),
        svg('text', {x: left - 8, y: y + 4, class: 'axis-text', 'text-anchor': 'end'}, moneyShort(maxUsd * i / 4)));
      if (hasQ) chart.append(svg('text', {x: right + 8, y: y + 4, class: 'axis-text'}, Math.round(maxQ * i / 4) + '%'));
    }
    const g = svg('g', {class: state.animate && !reduced.matches ? 'bars-anim' : ''}), hitLayer = svg('g');
    let qPath = '', joined = false; const qDots = svg('g');
    list.forEach((m, i) => {
      const x = left + slot * i + (slot - groupW) / 2;
      const rawH = m.usd / maxUsd * plotH, wH = m.wusd / maxUsd * plotH;
      g.append(svg('rect', {class: 'seg-bar', x, y: bottom - rawH, width: Math.max(2, barW), height: Math.max(.5, rawH), rx: 2, fill: 'var(--raw)', opacity: .52}),
        svg('rect', {class: 'seg-bar', x: x + barW + 3, y: bottom - wH, width: Math.max(2, barW), height: Math.max(.5, wH), rx: 2, fill: 'var(--boost)'}));
      chart.append(svg('text', {x: left + slot * (i + .5), y: bottom + 18, class: 'axis-text', 'text-anchor': 'middle'}, m.month.slice(2)));
      if (hasQ && m.quota != null) {
        const cx = left + slot * (i + .5), cy = bottom - m.quota / maxQ * plotH;
        qPath += (joined ? 'L' : 'M') + cx.toFixed(1) + ' ' + cy.toFixed(1); joined = true;
        qDots.append(svg('circle', {cx, cy, r: 3.2, class: 'quota-dot'}));
      } else joined = false;
      const hit = svg('rect', {class: 'hit', x: left + slot * i, y: top, width: slot, height: plotH});
      bindTip(hit, () => [
        tipTitle(m.month, m.daysCount + ' 天 · ' + m.acctCount + ' 個帳號'),
        tipRow('var(--boost)', '實際扣抵額度（加權）', money(m.wusd)),
        tipRow('var(--raw)', '原始 API 價值（牌價）', money(m.usd)),
        ...(m.save > 0.005 ? [tipRow('var(--good)', '3× 優惠省下', money(m.save))] : []),
        ...(m.quota != null ? [tipRow('var(--warn)', '實測消耗每週額度', number(m.quota) + '%（約 ' + number(m.cyclesEq) + ' 個滿額週期）')] : []),
        tipSep(),
        tipRow(null, '請求數 / Token', whole(m.requests) + ' · ' + tokens(m.tokensAll)),
        ...(m.lead ? [tipRow(color(m.lead), '主要模型', m.lead)] : [])
      ]);
      hitLayer.append(hit);
    });
    chart.append(g);
    if (hasQ && qPath) chart.append(svg('path', {d: qPath, class: 'quota-line'}), qDots);
    chart.append(hitLayer);
    host.replaceChildren(chart);

    const tUsd = sum(list, 'usd'), tWusd = sum(list, 'wusd'), tReq = sum(list, 'requests'), tTok = sum(list, 'tokensAll');
    const tQuota = list.some(m => m.quota != null) ? sum(list, m => m.quota || 0) : null;
    $('monthly-summary').textContent = '共 ' + list.length + ' 個月份（不受 7/14/30 天篩選限制，隨帳號篩選聯動）· 累計實際扣抵 ' + money(tWusd) + '（原始 API 牌價 ' + money(tUsd) + '）' + (tQuota != null ? ' · 累計實測消耗 ' + number(tQuota) + '% 週額度（約 ' + number(tQuota / 100) + ' 個 100% 滿額週期）' : '');
    const foot = el('tr');
    foot.append(el('th', {scope: 'row', class: 'left'}, '全期合計'), td(sum(list, 'daysCount') + ' 天'), td(accounts.length + ' 帳號'),
      td(tQuota == null ? '—' : number(tQuota) + '%'), td(tQuota == null ? '—' : number(tQuota / 100) + ' 週期'),
      td(money(tWusd), {class: 'cell-boost'}), td(money(tUsd), {class: 'num-strong'}), td(money(tUsd - tWusd), {class: 'cell-save'}),
      td(whole(tReq)), tokenNode(tTok, '', 'td'), td(''));
    dataTable($('monthly-table'), {name: '各月額度消耗明細', caption: '各月額度消耗（依所選帳號，含全歷史與 12/13 整天）', rows: list, sort: ['month', 'desc'], pageSize: 24, search: false, footer: foot,
      columns: [
        {key: 'month', zh: '月份', en: 'month', left: true, header: true},
        {key: 'daysCount', zh: '活躍天數', en: 'days', render: r => r.daysCount + ' 天'},
        {key: 'acctCount', zh: '活躍帳號', en: 'accounts', render: r => r.acctCount + ' 個'},
        {key: 'quota', zh: '實測消耗週額度', en: 'quota % sum', render: r => r.quota == null ? '—' : number(r.quota) + '%'},
        {key: 'cyclesEq', zh: '約當滿額週期', en: '100% cycles', render: r => r.cyclesEq == null ? '—' : number(r.cyclesEq) + ' 個'},
        {key: 'wusd', zh: '實際扣抵額度（加權）', en: 'weighted USD', render: r => money(r.wusd), cls: 'cell-boost'},
        {key: 'usd', zh: '原始 API 價值', en: 'raw USD', render: r => money(r.usd), cls: 'num-strong'},
        {key: 'save', zh: '3× 折算節省', en: 'saved', render: r => r.save > 0.005 ? money(r.save) : '—', cls: 'cell-save'},
        {key: 'requests', zh: '請求', en: 'requests', render: r => whole(r.requests)},
        {key: 'tokensAll', zh: 'Token', en: 'in + out', render: r => tokenNode(r.tokensAll)},
        {key: 'lead', zh: '主要模型', en: 'top model', left: true, sortable: false, render: r => { if (!r.lead) return '—'; const n = el('span', {class: 'model-cell'}); n.append(swatch(r.lead), el('span', {}, r.lead)); return n; }}
      ]});
  }

  // ---------- charts ----------
  const niceMax = value => {
    if (!(value > 0)) return 1;
    const rough = value / 4, magnitude = 10 ** Math.floor(Math.log10(rough));
    return [1, 2, 2.5, 5, 10].find(n => n * magnitude >= rough) * magnitude * 4;
  };
  function legendButton(name, colorValue, pressed, onToggle, kind) {
    const button = el('button', {type: 'button', 'aria-pressed': pressed ? 'true' : 'false', title: pressed ? '點擊隱藏' : '點擊顯示'});
    const sw = el('i', {class: 'sw' + (kind ? ' ' + kind : '')}); if (colorValue) sw.style.background = colorValue;
    button.append(sw, el('span', {}, name));
    if (onToggle) button.addEventListener('click', onToggle); else button.disabled = true;
    return button;
  }
  function chartWidth(host) { return Math.max(300, Math.floor(host.getBoundingClientRect().width || host.clientWidth || 800)); }

  function renderTrend(rows) {
    const host = $('trend-chart'), legendHost = $('trend-legend');
    const tokenMode = state.metric === 'tokens';
    const {series, rest} = seriesFor(rows);
    const types = [['未快取輸入', v => Math.max(0, v.input - v.cached), 'var(--accent)'], ['快取輸入', v => v.cached, 'color-mix(in srgb, var(--accent) 35%, var(--surface-3))'], ['輸出', v => v.output, 'var(--boost)']];
    const layers = tokenMode ? types.filter(t => !state.hiddenTypes.has(t[0])).map(([name, pick, c]) => ({name, color: c, value: row => pick(row.total)})) :
      series.filter(s => !state.hidden.has(s)).map(name => ({name, color: color(name), value: row => seriesValue(byModel(row.models), name, rest, valueOf)}));
    const quotaRows = rows.filter(r => r.quota != null);
    const showQuota = quotaRows.length > 0 && !state.hidden.has('__quota');
    const showRaw = !tokenMode && isWeighted() && !state.hidden.has('__raw');

    const items = tokenMode ? types.map(([name, , c]) => legendButton(name, c, !state.hiddenTypes.has(name), () => { toggle(state.hiddenTypes, name); refresh(false); })) :
      series.map(name => legendButton(name === '其他' ? '其他模型' : name + (multiplierOf(name) !== 1 ? ' · ' + multiplierOf(name) + '×' : ''), color(name), !state.hidden.has(name), () => { toggle(state.hidden, name); refresh(false); }));
    if (showRaw || (!tokenMode && isWeighted())) items.push(legendButton('原始 API 價值（參考）', null, showRaw, () => { toggle(state.hidden, '__raw'); refresh(false); }, 'dash'));
    if (quotaRows.length) items.push(legendButton('每週額度 %（右軸）', 'var(--warn)', showQuota, () => { toggle(state.hidden, '__quota'); refresh(false); }, 'line'));
    const showMa = rows.length >= 10 && !state.hidden.has('__ma');
    if (rows.length >= 10) items.push(legendButton('7 日移動平均', 'var(--good)', showMa, () => { toggle(state.hidden, '__ma'); refresh(false); }, 'line'));
    legendHost.replaceChildren(...items);

    if (!rows.some(r => r.observed)) { host.replaceChildren(el('div', {class: 'empty'}, '所選範圍與帳號沒有本機用量紀錄。')); return; }
    const width = chartWidth(host), height = width < 600 ? 250 : 320;
    const left = 58, right = width - (showQuota ? 48 : 14), top = 18, bottom = height - 30, plotH = bottom - top;
    const stackTotals = rows.map(row => layers.reduce((t, l) => t + l.value(row), 0));
    const rawTotals = rows.map(r => r.total.usd);
    const maxValue = niceMax(Math.max(...stackTotals, ...(showRaw ? rawTotals : [0])) * 1.04);
    const quotaMax = niceMax(Math.max(100, ...quotaRows.map(r => r.quota)));
    const n = rows.length, slot = (right - left) / n, barW = Math.max(1, Math.min(34, slot * (n > 60 ? .82 : .66)));
    const chart = svg('svg', {viewBox: '0 0 ' + width + ' ' + height, height, role: 'img', 'aria-label': (tokenMode ? '每日 Token' : '每日' + modeName()) + '堆疊長條圖'});
    const fmtAxis = tokenMode ? tokens : moneyShort;
    for (let i = 0; i <= 4; i++) {
      const y = bottom - i / 4 * plotH;
      chart.append(svg('line', {x1: left, x2: right, y1: y, y2: y, class: 'grid-line'}),
        svg('text', {x: left - 8, y: y + 4, class: 'axis-text', 'text-anchor': 'end'}, fmtAxis(maxValue * i / 4)));
      if (showQuota) chart.append(svg('text', {x: right + 8, y: y + 4, class: 'axis-text'}, number(quotaMax * i / 4) + '%'));
    }
    const hover = svg('rect', {class: 'hover-col', y: top, height: plotH, width: slot, rx: 4});
    chart.append(hover);
    const bars = svg('g', {class: state.animate && !reduced.matches ? 'bars-anim' : ''});
    const labelEvery = Math.max(1, Math.ceil(n / Math.max(2, Math.floor((right - left) / 54))));
    const showLabel = i => i % labelEvery === 0 ? (n - 1 - i >= labelEvery * .6 || i === n - 1) : i === n - 1;
    rows.forEach((row, i) => {
      const x = left + slot * i + (slot - barW) / 2;
      let acc = 0;
      layers.forEach(layer => {
        const v = layer.value(row); if (!(v > 0)) return;
        const hgt = v / maxValue * plotH;
        const rect = svg('rect', {class: 'seg-bar', x: x.toFixed(2), y: (bottom - acc - hgt).toFixed(2), width: barW.toFixed(2), height: Math.max(.5, hgt).toFixed(2), fill: layer.color, rx: barW > 6 ? 1.5 : 0});
        if (state.animate) rect.style.animationDelay = Math.min(i * 6, 300) + 'ms';
        bars.append(rect); acc += hgt;
      });
      if (showLabel(i)) chart.append(svg('text', {x: left + slot * (i + .5), y: bottom + 18, class: 'axis-text', 'text-anchor': 'middle'}, dayLabel(row.day)));
    });
    chart.append(bars);
    if (showRaw) {
      // Ghost outline of the raw (unweighted) total behind each weighted stack.
      const ghosts = svg('g');
      rows.forEach((row, i) => {
        if (!(row.total.usd > 0)) return;
        const hgt = row.total.usd / maxValue * plotH, x = left + slot * i + (slot - barW) / 2;
        if (barW < 6) ghosts.append(svg('line', {x1: (x - 1).toFixed(2), x2: (x + barW + 1).toFixed(2), y1: (bottom - hgt).toFixed(2), y2: (bottom - hgt).toFixed(2), class: 'raw-tick'}));
        else ghosts.append(svg('rect', {x: (x - .75).toFixed(2), y: (bottom - hgt).toFixed(2), width: (barW + 1.5).toFixed(2), height: hgt.toFixed(2), class: 'raw-ghost', rx: 2}));
      });
      chart.insertBefore(ghosts, bars);
    }
    if (showMa) {
      let d = '';
      stackTotals.forEach((_, i) => {
        const span = stackTotals.slice(Math.max(0, i - 6), i + 1), avg = span.reduce((a, b) => a + b, 0) / span.length;
        d += (i ? 'L' : 'M') + (left + slot * (i + .5)).toFixed(1) + ' ' + (bottom - avg / maxValue * plotH).toFixed(1);
      });
      chart.append(svg('path', {d, class: 'ma-line'}));
    }
    if (showQuota) {
      let d = '', joined = false; const dots = svg('g');
      rows.forEach((row, i) => {
        if (row.quota == null) { joined = false; return; }
        const x = left + slot * (i + .5), y = bottom - row.quota / quotaMax * plotH;
        d += (joined ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1); joined = true;
        if (n <= 62) dots.append(svg('circle', {cx: x, cy: y, r: 2.6, class: 'quota-dot'}));
      });
      chart.append(svg('path', {d, class: 'quota-line'}), dots);
    }
    const hits = svg('g');
    rows.forEach((row, i) => {
      const hit = svg('rect', {class: 'hit', x: left + slot * i, y: top, width: slot, height: plotH, tabindex: i === n - 1 ? 0 : -1, 'data-index': i,
        'aria-label': row.day + ' ' + (tokenMode ? tokens(row.total.input + row.total.output) : money(valueOf(row.total)))});
      const build = () => {
        const out = [tipTitle(row.day, row.observed ? (tokenMode ? tokens(row.total.input + row.total.output) + ' tokens' : money(valueOf(row.total))) : '無紀錄')];
        if (!row.observed) { out.push(tipNote('此日期 / 帳號沒有本機紀錄（不代表用量為零）。')); return out; }
        if (tokenMode) {
          for (const [name, pick, c] of types) out.push(tipRow(c, name, tokens(pick(row.total))));
          out.push(tipRow(null, '快取命中', pct(row.total.input ? row.total.cached / row.total.input * 100 : 0)));
        } else {
          const models = byModel(row.models);
          [...models].filter(([, v]) => v.usd > 0).sort((a, b) => valueOf(b[1]) - valueOf(a[1])).slice(0, 9).forEach(([base, v]) =>
            out.push(tipRow(color(base), base + (multiplierOf(base) !== 1 ? ' (' + multiplierOf(base) + '×)' : ''), money(valueOf(v)),
              isWeighted() ? '原始 ' + money(v.usd) : '加權 ' + money(v.wusd))));
          out.push(tipSep(), tipRow(null, '原始 API 價值', money(row.total.usd)), tipRow('var(--boost)', '額度加權消耗', money(row.total.wusd)));
          if (row.total.usd - row.total.wusd > 0.005) out.push(tipRow('var(--good)', '3× 折算節省', money(row.total.usd - row.total.wusd)));
        }
        if (row.quota != null) out.push(tipRow('var(--warn)', '每週額度消耗', pct(row.quota)));
        if (row.perAccount.size > 1) out.push(tipNote([...row.perAccount].sort((a, b) => valueOf(b[1]) - valueOf(a[1])).slice(0, 6).map(([acc, v]) => acc + ' ' + moneyShort(valueOf(v))).join(' · ')));
        return out;
      };
      bindTip(hit, build);
      hit.addEventListener('pointerenter', () => { hover.setAttribute('x', left + slot * i); hover.style.opacity = .07; });
      hit.addEventListener('pointerleave', () => { hover.style.opacity = 0; });
      hit.addEventListener('focus', () => { hover.setAttribute('x', left + slot * i); hover.style.opacity = .09; });
      hit.addEventListener('blur', () => { hover.style.opacity = 0; });
      hit.addEventListener('keydown', event => {
        const next = event.key === 'ArrowRight' ? Math.min(n - 1, i + 1) : event.key === 'ArrowLeft' ? Math.max(0, i - 1) : event.key === 'Home' ? 0 : event.key === 'End' ? n - 1 : null;
        if (next == null) return;
        event.preventDefault(); const target = hits.children[next]; [...hits.children].forEach(c => c.setAttribute('tabindex', -1)); target.setAttribute('tabindex', 0); target.focus();
      });
      hits.append(hit);
    });
    chart.append(hits);
    host.replaceChildren(chart);
    const total = sum(rows, r => tokenMode ? r.total.input + r.total.output : valueOf(r.total));
    const peak = rows.reduce((best, r) => (tokenMode ? r.total.input + r.total.output : valueOf(r.total)) > (best ? (tokenMode ? best.total.input + best.total.output : valueOf(best.total)) : -1) ? r : best, null);
    $('trend-summary').textContent = (tokenMode ? 'Token 合計 ' + tokens(total) : modeName() + '合計 ' + money(total)) +
      (peak && peak.observed ? ' · 峰值 ' + dayLabel(peak.day) + ' ' + (tokenMode ? tokens(peak.total.input + peak.total.output) : moneyShort(valueOf(peak.total))) : '');
  }

  const weekStart = day => { const t = Date.parse(day + 'T00:00:00Z'), dow = (new Date(t).getUTCDay() + 6) % 7; return new Date(t - dow * 86400000).toISOString().slice(0, 10); };
  function renderWeeklyChart(rows) {
    const host = $('weekly-chart');
    const weeks = new Map();
    for (const row of rows) {
      const key = weekStart(row.day);
      if (!weeks.has(key)) weeks.set(key, {week: key, usd: 0, wusd: 0, days: 0, observed: 0, quota: 0});
      const w = weeks.get(key); w.usd += row.total.usd; w.wusd += row.total.wusd; w.days++; if (row.observed) w.observed++; if (row.quota != null) w.quota += row.quota;
    }
    const list = [...weeks.values()];
    if (!list.some(w => w.usd > 0)) { host.replaceChildren(el('div', {class: 'empty'}, '沒有可彙整的週資料。')); return; }
    const width = chartWidth(host), height = 250, left = 58, right = width - 10, top = 14, bottom = height - 30, plotH = bottom - top;
    const maxValue = niceMax(Math.max(...list.map(w => w.usd)) * 1.05);
    const slot = (right - left) / list.length, groupW = Math.min(64, slot * .72), barW = groupW / 2 - 1;
    const chart = svg('svg', {viewBox: '0 0 ' + width + ' ' + height, height, role: 'img', 'aria-label': '每週原始與額度加權比較'});
    for (let i = 0; i <= 4; i++) {
      const y = bottom - i / 4 * plotH;
      chart.append(svg('line', {x1: left, x2: right, y1: y, y2: y, class: 'grid-line'}), svg('text', {x: left - 8, y: y + 4, class: 'axis-text', 'text-anchor': 'end'}, moneyShort(maxValue * i / 4)));
    }
    const g = svg('g', {class: state.animate && !reduced.matches ? 'bars-anim' : ''}), hitLayer = svg('g');
    const every = Math.max(1, Math.ceil(list.length / Math.floor((right - left) / 62)));
    list.forEach((w, i) => {
      const x = left + slot * i + (slot - groupW) / 2;
      const rawH = w.usd / maxValue * plotH, wH = w.wusd / maxValue * plotH;
      g.append(svg('rect', {class: 'seg-bar', x, y: bottom - rawH, width: barW, height: Math.max(.5, rawH), rx: 2, fill: 'var(--raw)', opacity: .55}),
        svg('rect', {class: 'seg-bar', x: x + barW + 2, y: bottom - wH, width: barW, height: Math.max(.5, wH), rx: 2, fill: 'var(--boost)'}));
      if ((i % every === 0 && (list.length - 1 - i >= every * .6)) || i === list.length - 1) chart.append(svg('text', {x: left + slot * (i + .5), y: bottom + 18, class: 'axis-text', 'text-anchor': 'middle'}, dayLabel(w.week)));
      const hit = svg('rect', {class: 'hit', x: left + slot * i, y: top, width: slot, height: plotH});
      bindTip(hit, () => [tipTitle('週 ' + w.week, w.observed + ' / ' + w.days + ' 天有紀錄'),
        tipRow('var(--raw)', '原始 API 價值', money(w.usd)), tipRow('var(--boost)', '額度加權消耗', money(w.wusd)),
        tipRow('var(--good)', '3× 折算節省', money(w.usd - w.wusd)), tipRow(null, '加權 / 原始', pct(w.usd ? w.wusd / w.usd * 100 : null)),
        ...(w.quota ? [tipRow('var(--warn)', '每週額度消耗（加總）', pct(w.quota))] : [])]);
      hitLayer.append(hit);
    });
    chart.append(g, hitLayer);
    host.replaceChildren(chart);
  }

  function arcPath(cx, cy, r0, r1, a0, a1) {
    const large = a1 - a0 > Math.PI ? 1 : 0, p = (r, a) => [cx + r * Math.sin(a), cy - r * Math.cos(a)];
    const [x0, y0] = p(r1, a0), [x1, y1] = p(r1, a1), [x2, y2] = p(r0, a1), [x3, y3] = p(r0, a0);
    return 'M' + x0 + ' ' + y0 + 'A' + r1 + ' ' + r1 + ' 0 ' + large + ' 1 ' + x1 + ' ' + y1 + 'L' + x2 + ' ' + y2 + 'A' + r0 + ' ' + r0 + ' 0 ' + large + ' 0 ' + x3 + ' ' + y3 + 'Z';
  }
  function modelTotals(rows) {
    const models = new Map();
    for (const row of rows) for (const [key, v] of row.models) { if (!models.has(key)) models.set(key, blank()); const d = models.get(key); for (const f of FIELDS) d[f] += v[f]; }
    return models;
  }
  function renderDonut(rows) {
    const wrap = $('mix-donut');
    const bases = [...byModel(modelTotals(rows))].filter(([, v]) => v.usd > 0).sort((a, b) => valueOf(b[1]) - valueOf(a[1]));
    if (!bases.length) { wrap.replaceChildren(el('div', {class: 'empty'}, '此範圍沒有模型用量。')); return; }
    const visible = bases.filter(([name]) => !state.hidden.has(name));
    const total = sum(visible, ([, v]) => valueOf(v));
    const size = 210, cx = size / 2, cy = size / 2, r1 = 100, r0 = 68;
    const chart = svg('svg', {viewBox: '0 0 ' + size + ' ' + size, role: 'img', 'aria-label': '模型組成甜甜圈圖（' + modeName() + '）'});
    chart.append(svg('circle', {cx, cy, r: (r0 + r1) / 2, fill: 'none', stroke: 'var(--surface-2)', 'stroke-width': r1 - r0}));
    let angle = 0; const segs = new Map();
    const container = el('div', {class: 'donut-wrap'});
    visible.forEach(([name, v]) => {
      const value = valueOf(v); if (!(value > 0) || !total) return;
      const a1 = angle + value / total * Math.PI * 2;
      const seg = svg('path', {d: arcPath(cx, cy, r0, r1, angle, Math.min(a1, angle + Math.PI * 2 - 1e-4)), fill: color(name), class: 'donut-seg', stroke: 'var(--surface)', 'stroke-width': 1.5});
      bindTip(seg, () => [tipTitle(name, pct(value / total * 100)), tipRow(null, '原始 API 價值', money(v.usd)), tipRow('var(--boost)', '額度加權', money(v.wusd)), tipRow(null, '額度倍率', multiplierOf(name) + '×'), tipRow(null, '請求', whole(v.requests))]);
      seg.addEventListener('pointerenter', () => highlight(name)); seg.addEventListener('pointerleave', () => highlight(null));
      chart.append(seg); segs.set(name, seg); angle = a1;
    });
    chart.append(svg('text', {x: cx, y: cy - 4, 'text-anchor': 'middle', class: 'donut-center-value'}, moneyShort(total)),
      svg('text', {x: cx, y: cy + 16, 'text-anchor': 'middle', class: 'donut-center-label'}, isWeighted() ? '額度加權' : '原始 API 價值'));
    const list = el('div', {class: 'legend-list'});
    const rowsByName = new Map();
    for (const [name, v] of bases) {
      const hidden = state.hidden.has(name), button = el('button', {type: 'button', class: 'legend-row', 'aria-pressed': hidden ? 'false' : 'true'});
      const nameNode = el('span', {class: 'lname'}); nameNode.append(el('span', {}, name));
      if (multiplierOf(name) !== 1) nameNode.append(el('span', {class: 'badge boost'}, multiplierOf(name) + '×'));
      button.append(swatch(name), nameNode, el('span', {class: 'lval'}, moneyShort(valueOf(v))), el('span', {class: 'lpct'}, hidden || !total ? '—' : pct(valueOf(v) / total * 100)));
      button.addEventListener('click', () => { toggle(state.hidden, name); refresh(false); });
      button.addEventListener('pointerenter', () => highlight(name)); button.addEventListener('pointerleave', () => highlight(null));
      list.append(button); rowsByName.set(name, button);
    }
    function highlight(name) {
      container.classList.toggle('dim', !!name);
      for (const [key, seg] of segs) seg.classList.toggle('active', key === name);
    }
    container.append(chart, list);
    wrap.replaceChildren(container);
  }

  function renderWeightBars(rows) {
    const host = $('weight-bars');
    const bases = [...byModel(modelTotals(rows))].filter(([, v]) => v.usd > 0).sort((a, b) => b[1].usd - a[1].usd).slice(0, 10);
    if (!bases.length) { host.replaceChildren(el('div', {class: 'empty'}, '此範圍沒有模型用量。')); return; }
    const max = Math.max(...bases.map(([, v]) => v.usd)) || 1;
    const list = el('div', {class: 'wbars'});
    for (const [name, v] of bases) {
      const m = multiplierOf(name), row = el('div', {class: 'wbar'});
      row.style.setProperty('--series', color(name));
      const nameNode = el('div', {class: 'wbar-name'}); nameNode.append(swatch(name), el('span', {class: 'n', title: name}, name));
      nameNode.append(el('span', {class: 'badge ' + (m !== 1 ? 'boost' : '')}, m + '×'));
      const tracks = el('div', {class: 'wbar-tracks'});
      const rawTrack = el('div', {class: 'wbar-track', title: '原始 API 牌價 ' + money(v.usd)}), rawFill = el('i', {class: 'raw'}); rawFill.style.width = (v.usd / max * 100) + '%'; rawTrack.append(rawFill);
      const wTrack = el('div', {class: 'wbar-track', title: '實際扣抵額度（加權） ' + money(v.wusd)}), wFill = el('i', {class: 'w'}); wFill.style.width = (v.wusd / max * 100) + '%'; wTrack.append(wFill);
      tracks.append(h('div', {class: 'wbar-line'}, el('span', {}, '原始牌價'), rawTrack), h('div', {class: 'wbar-line'}, el('b', {}, '實際扣抵'), wTrack));
      const val = el('div', {class: 'wbar-val'});
      val.append(h('div', {}, el('span', {class: 'muted'}, '實扣 '), el('b', {class: 'cell-boost'}, moneyShort(v.wusd))));
      val.append(h('div', {}, el('span', {class: 'muted'}, '原價 ' + moneyShort(v.usd) + ' · '), el('span', {class: m !== 1 ? 'save' : 'muted'}, m !== 1 ? '省 ' + moneyShort(v.usd - v.wusd) : '1×')));
      row.append(nameNode, tracks, val); list.append(row);
    }
    host.replaceChildren(list);
    const table = quotaTable();
    const configured = Object.entries(table.models || {}).map(([model, e]) => model + ' = ' + e.quota_multiplier + '×' + (e.effective_from ? '（自 ' + e.effective_from + '）' : ''));
    (table.prefix_rules || []).forEach(r => configured.push(r.prefix + '* = ' + r.quota_multiplier + '×'));
    replace('weight-formula',
      h('div', {}, el('strong', {}, '計算方式 '), el('code', {}, '額度加權 = 原始 API 價值 ÷ 額度倍率'), el('span', {class: 'muted'}, '（quota weight = 1 / multiplier）')),
      h('div', {}, '設定：', el('span', {class: 'mono'}, configured.join('，') || '全部 1×'), el('span', {class: 'muted'}, '；其他模型 ' + (table.default_multiplier || 1) + '×。來源 ' + (table.file || 'prices.quota.json'))),
      el('div', {class: 'muted'}, '原始 API 價值為 API 等值（非實際支付）；加權值代表佔用標準 1× 訂閱額度的程度。'));
  }

  function renderModelTable(rows) {
    const models = modelTotals(rows);
    const grand = sum([...models.values()], valueOf);
    const list = [...models].filter(([, v]) => v.requests || v.usd).map(([key, v]) => ({key, model: family(key), long: isLong(key), m: multiplierOf(family(key)), ...v,
      hit: v.input ? v.cached / v.input * 100 : null, save: v.usd - v.wusd, share: grand ? valueOf(v) / grand * 100 : 0, _search: key}));
    const modelCell = row => { const node = el('span', {class: 'model-cell'}); node.append(swatch(row.model), el('span', {}, row.model)); if (row.long) node.append(el('span', {class: 'badge', title: '請求輸入超過長上下文門檻，以長上下文費率計價'}, '1M ctx')); return node; };
    const t = totalOf(models);
    const foot = el('tr');
    foot.append(el('th', {scope: 'row', class: 'left'}, '合計'), td(''), td(whole(t.requests)), tokenNode(t.input, '', 'td'), tokenNode(t.cached, '', 'td'), tokenNode(t.output, '', 'td'),
      td(pct(t.input ? t.cached / t.input * 100 : null)), td(money(t.usd)), td(money(t.wusd), {class: 'cell-boost'}), td(money(t.usd - t.wusd), {class: 'cell-save'}), td('100%'));
    dataTable($('model-table'), {name: '模型明細', caption: '模型明細 · ' + modeName() + '排序 · 輸入含快取', sort: [isWeighted() ? 'wusd' : 'usd', 'desc'], pageSize: 40, footer: foot,
      columns: [
        {key: 'key', zh: '模型', en: 'model key', left: true, header: true, render: modelCell, sort: r => r.key},
        {key: 'm', zh: '額度倍率', en: 'quota ×', render: r => { const b = el('span', {class: 'badge ' + (r.m !== 1 ? 'boost' : '')}, r.m + '×'); return b; }},
        {key: 'requests', zh: '請求', en: 'requests', render: r => whole(r.requests)},
        {key: 'input', zh: '輸入', en: 'input', render: r => tokenNode(r.input)},
        {key: 'cached', zh: '快取輸入', en: 'cached', render: r => tokenNode(r.cached)},
        {key: 'output', zh: '輸出', en: 'output', render: r => tokenNode(r.output)},
        {key: 'hit', zh: '快取命中', en: 'cache hit', render: r => pct(r.hit)},
        {key: 'usd', zh: '原始 API 價值', en: 'raw USD', render: r => money(r.usd), cls: 'num-strong'},
        {key: 'wusd', zh: '額度加權', en: 'weighted USD', render: r => money(r.wusd), cls: 'cell-boost'},
        {key: 'save', zh: '3× 折算節省', en: 'saved', render: r => r.save > 0.0005 ? money(r.save) : '—', cls: 'cell-save'},
        {key: 'share', zh: '佔比', en: 'share', render: r => { const node = el('span', {class: 'bar-cell'}); const bar = el('i'); bar.style.width = Math.max(2, r.share * .6) + 'px'; bar.style.background = color(r.model); node.append(bar, el('span', {}, pct(r.share))); return node; }}
      ], rows: list, placeholder: '搜尋模型…'});
  }

  // ---------- accounts ----------
  function renderAccounts(rows) {
    const now = Date.parse(data.meta.generated_utc || '') || Date.now();
    const current = data.current || {};
    const cards = data.meta.accounts.filter(accountSelected).map(acc => {
      const value = current[acc] || {};
      const accRows = rows.map(r => r.perAccount.get(acc));
      const usd = sum(accRows.filter(Boolean), 'usd'), wusd = sum(accRows.filter(Boolean), 'wusd');
      const reset = Date.parse(value.weekly_resets_at_utc || ''), resetPassed = Number.isFinite(reset) && reset < now;
      const used = value.weekly_used_percent;
      const meter = el('div', {class: 'meter' + (used >= 85 && !resetPassed ? ' hot' : '') + (resetPassed ? ' reset' : ''), role: 'meter', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': used == null || resetPassed ? 0 : Math.min(100, used), 'aria-label': acc + ' 每週額度使用率'});
      const fill = el('i'); fill.style.width = (used == null || resetPassed ? 0 : Math.min(100, Math.max(0, used))) + '%'; meter.append(fill);
      const last = Date.parse(value.last_record_utc || ''), ageDays = Number.isFinite(last) ? (now - last) / 86400000 : null;
      const top = h('div', {class: 'acct-top'},
        h('div', {}, h('div', {class: 'acct-name'}, acc, el('span', {class: 'badge'}, (data.meta.plans || {})[acc] || '—')),
          el('div', {class: 'micro'}, ageDays != null && ageDays > 1 ? '最後紀錄 ' + Math.floor(ageDays) + ' 天前' : '最近有活動')),
        h('div', {class: 'acct-pct'}, resetPassed ? '已重置' : used == null ? '—' : number(used), resetPassed || used == null ? null : el('small', {}, '%')));
      const dl = el('dl');
      for (const [k, v, title] of [['實際扣抵（加權）', moneyShort(wusd), '額度加權後實際扣抵：' + money(wusd)], ['原始 API 牌價', moneyShort(usd), '未加權官方 API 等值：' + money(usd)],
        ['重置時間', Number.isFinite(reset) ? shortTime(value.weekly_resets_at_utc) : '—', Number.isFinite(reset) ? relative(value.weekly_resets_at_utc, now) : ''],
        ['觀測累計額度', accRows.some(r => r && r.quota != null) ? number(sum(accRows.filter(r => r && r.quota != null), 'quota')) + '%' : '—', '範圍內實測消耗週額度加總']]) {
        const item = el('div'); item.append(el('dt', {}, k), el('dd', {title}, v)); dl.append(item);
      }
      const lineColor = getComputedStyle(document.documentElement).getPropertyValue(isWeighted() ? '--boost' : '--accent').trim() || '#4f46e5';
      const card = h('article', {class: 'card acct' + (usd ? '' : ' inactive')}, top, meter, sparkline(accRows.map(v => v ? (isWeighted() ? v.wusd : v.usd) : 0), lineColor), dl);
      return card;
    });
    replace('account-cards', ...(cards.length ? cards : [el('div', {class: 'empty'}, '沒有選取的帳號。')]));
    $('account-note').hidden = !!data.current;
  }

  function renderWeeklyWindows() {
    const panel = $('weekly-windows');
    panel.hidden = data.weekly_windows == null;
    if (panel.hidden) return;
    $('weekly-windows-heading').textContent = '每週額度窗口 · 最近 ' + data.meta.windows + ' 個';
    const baseline = data.meta.baseline_account;
    $('weekly-windows-note').textContent = '基準帳號：' + baseline + '。每 1% 數值只計入額度內（quota-funded）用量；加權欄 = 原始 ÷ 額度倍率。';
    const windows = data.weekly_windows.filter(w => accountSelected(w.account));
    if (!windows.length) {
      replace('weekly-windows-table', el('p', {class: 'empty'}, '沒有可顯示的每週窗口。')); return;
    }
    const comparisons = new Map((data.account_comparison || []).map(c => [JSON.stringify([c.account, c.resets_at]), c]));
    const table = el('table'), head = el('thead'), header = el('tr'), body = el('tbody');
    table.append(el('caption', {}, '每週窗口 · Token 以 K/M/B 顯示（滑過可看原始數值）'));
    [['帳號', 'Account'], ['方案', 'Plan'], ['重置時間', 'Reset (local)'], ['使用率 起→峰', 'Used % (start→peak)'], ['額度內輸入', 'Quota-funded input tokens'],
      ['額度內 API 價值', 'Quota-funded USD'], ['額度加權', 'Quota-weighted USD'], ['每 1% 價值', 'USD per 1 %'], ['對基準比', 'Ratio to baseline (per 1 %)'],
      ['超額輸入', 'Over-limit input tokens'], ['超額 API 價值', 'Over-limit USD'], ['購買 credits', 'Purchased credits used'], ['部分窗口', 'Partial']]
      .forEach(([zh, en], i) => header.append(thLabel(zh, en, i === 0 ? {class: 'left'} : {})));
    head.append(header);
    const sorted = [...windows].sort((a, b) => a.account.localeCompare(b.account) || b.resets_at - a.resets_at);
    for (const w of sorted) {
      const comparison = comparisons.get(JSON.stringify([w.account, w.resets_at]));
      const ratio = comparison && comparison.ratios_to_baseline ? comparison.ratios_to_baseline.usd : null;
      const row = el('tr'), purchased = td(w.purchased_credits_used == null ? '—' : number(w.purchased_credits_used));
      if (w.purchased_credits_used == null) purchased.setAttribute('title', w.purchased_credits_reason || 'Credit balance evidence unavailable');
      const weightedUsd = typeof w.quota_funded.usd_quota_weighted === 'number' ? w.quota_funded.usd_quota_weighted : null;
      row.append(el('th', {scope: 'row', class: 'left'}, w.account), td(w.plan), td(localTime(w.resets_at_utc)),
        el('td', w.start_pct == null ? {title: 'no percentage samples'} : {}, w.start_pct == null ? '—' : pct(w.start_pct) + ' → ' + pct(w.peak_pct)),
        tokenNode(w.quota_funded.input, '', 'td'), td(money(w.quota_funded.usd)), td(weightedUsd == null ? '—' : money(weightedUsd), {class: 'cell-boost'}),
        td(w.per_1_percent.usd == null ? '—' : money(w.per_1_percent.usd)), td(ratio == null ? '—' : number(ratio)),
        tokenNode(w.over_limit.input, '', 'td'), td(money(w.over_limit.usd)), purchased, td(w.partial_reasons.join(', ')));
      body.append(row);
    }
    table.append(head, body); replace('weekly-windows-table', wrapTable(table, '每週額度窗口'));
  }

  function renderCycles() {
    const cycles = data.cycles.filter(c => accountSelected(c.account));
    $('cycle-count').textContent = cycles.length + ' 個週期 · ' + cycles.filter(complete).length + ' 個完整';
    const list = cycles.map(c => ({...c, wusd: typeof c.usd_quota_weighted === 'number' ? c.usd_quota_weighted : sum(entries(c.by_model), ([key, v]) => weightedOf(v, v.model || family(key))),
      done: complete(c), _search: c.account + ' ' + c.start + ' ' + Object.keys(c.by_model).join(' ')}));
    list.forEach(c => { c.wpp = c.consumed_pct ? c.wusd / c.consumed_pct : null; });
    dataTable($('cycle-table'), {name: '額度週期', caption: '額度週期（每週窗口）· 原始與加權 API 價值', sort: ['start_utc', 'desc'], pageSize: 20, rows: list,
      columns: [
        {key: 'account', zh: '帳號', en: 'account', left: true, header: true},
        {key: 'start_utc', zh: '開始', en: 'start', render: c => localTime(c.start_utc), left: true},
        {key: 'hours', zh: '時長', en: 'hours', render: c => duration(c.hours)},
        {key: 'peak_pct', zh: '起 → 峰', en: 'start → peak', render: c => pct(c.start_pct) + ' → ' + pct(c.peak_pct)},
        {key: 'consumed_pct', zh: '消耗', en: 'consumed', render: c => pct(c.consumed_pct)},
        {key: 'done', zh: '完整', en: 'complete', render: c => c.done ? el('span', {class: 'badge good'}, '完整') : el('span', {class: 'badge'}, '部分'), sort: c => c.done ? 1 : 0},
        {key: 'usd', zh: '原始 API 價值', en: 'raw USD', render: c => money(c.usd), cls: 'num-strong'},
        {key: 'wusd', zh: '額度加權', en: 'weighted USD', render: c => money(c.wusd), cls: 'cell-boost'},
        {key: 'usd_per_pct', zh: '每 1% 原始', en: 'USD / 1%', render: c => c.usd_per_pct == null ? '—' : money(c.usd_per_pct)},
        {key: 'wpp', zh: '每 1% 加權', en: 'weighted / 1%', render: c => c.wpp == null ? '—' : money(c.wpp), cls: 'cell-boost'},
        {key: 'credits', zh: '訂閱 credits', en: 'credits', render: c => whole(c.credits)}
      ]});
  }

  let capacityKind = 'weekly';
  function renderCapacity() {
    const capacity = data.capacity;
    $('capacity-fold').hidden = !capacity;
    if (!capacity) return;
    const tabs = $('capacity-tabs');
    tabs.replaceChildren(...[['weekly', '每週'], ['five_hour', '五小時']].map(([kind, name]) => {
      const button = el('button', {type: 'button', 'aria-pressed': kind === capacityKind ? 'true' : 'false'}, name);
      button.addEventListener('click', () => { capacityKind = kind; renderCapacity(); });
      return button;
    }));
    const list = []; let mixed = 0;
    for (const account of data.meta.accounts.filter(accountSelected)) {
      const groups = new Map();
      for (const w of capacity[account] || []) {
        if (w.kind !== capacityKind || w.partial || w.consumed_percent <= 0) continue;
        const items = w.by_model_effort || [], totalInput = sum(items, 'input');
        const qualifying = items.filter(item => totalInput > 0 && Number(item.input) / totalInput >= .75 && item.per_1_percent && Number.isFinite(item.per_1_percent.input));
        if (totalInput > 0 && !qualifying.length) mixed++;
        for (const item of qualifying) {
          const key = JSON.stringify([item.model, item.effort]);
          if (!groups.has(key)) groups.set(key, []);
          groups.get(key).push({values: item.per_1_percent, start: w.first_sample_time});
        }
      }
      for (const [key, values] of groups) {
        const [model, effort] = JSON.parse(key), mid = f => median(values.map(e => f(e.values)));
        const dates = values.map(e => e.start).sort();
        list.push({account, model, effort, windows: values.length, first: dates[0], last: dates[dates.length - 1], input: mid(v => v.input), output: mid(v => v.output),
          bin: mid(v => Number(v.billable_uncached) + Number(v.billable_cached)), bout: mid(v => v.billable_output), _search: account + ' ' + model + ' ' + effort});
      }
    }
    dataTable($('capacity-table'), {name: '方案容量', caption: (capacityKind === 'weekly' ? '每週' : '五小時') + '窗口 · 每 1% 額度的 Token 中位數（僅完整且單一模型 ≥75% 的窗口）', rows: list, sort: ['account', 'asc'], pageSize: 30, search: list.length > 8,
      empty: '沒有符合條件的窗口。',
      columns: [
        {key: 'account', zh: '帳號', en: 'account', left: true, header: true},
        {key: 'model', zh: '模型 · 推理強度', en: 'model · effort', left: true, render: r => { const node = el('span', {class: 'model-cell'}); node.append(swatch(r.model), el('span', {}, r.model + ' · ' + r.effort)); return node; }},
        {key: 'windows', zh: '窗口數', en: 'windows'},
        {key: 'first', zh: '觀測期間', en: 'window starts', render: r => localDay(r.first) + ' → ' + localDay(r.last)},
        {key: 'input', zh: '輸入 / 1%', en: 'input / 1%', render: r => tokenNode(r.input)},
        {key: 'output', zh: '輸出 / 1%', en: 'output / 1%', render: r => tokenNode(r.output)},
        {key: 'bin', zh: '計費輸入 / 1%', en: 'billable input', render: r => tokenNode(r.bin)},
        {key: 'bout', zh: '計費輸出 / 1%', en: 'billable output', render: r => tokenNode(r.bout)}
      ]});
    $('capacity-mixed').textContent = mixed + ' 個完整窗口因混用多個模型而排除。';
  }

  // ---------- sessions / top runs ----------
  function renderSessions(rows) {
    const range = rangeDays(), first = range[0], last = range[range.length - 1];
    const has = Array.isArray(data.sessions);
    $('sessions-missing').hidden = has;
    if (has) {
      const list = data.sessions.filter(s => accountSelected(s.account)).filter(s => { const d = localDay(s.start_utc); return (!first || d >= first) && (!last || d <= last); })
        .map(s => ({...s, wusd: typeof s.usd_quota_weighted === 'number' ? s.usd_quota_weighted : sum(Object.entries(s.models || {}), ([k, v]) => weightedOf(v, family(k))),
          tokensAll: (s.input || 0) + (s.output || 0), _search: [s.account, s.session_id, s.rollout, ...Object.keys(s.models || {})].join(' ')}));
      const listed = data.meta.sessions_listed, totalSessions = data.meta.sessions_total;
      $('sessions-sub').textContent = '依原始 API 價值排名的工作階段（rollout）。收集時共 ' + (totalSessions != null ? whole(totalSessions) : '—') + ' 個，保留前 ' + (listed != null ? whole(listed) : list.length) + ' 個；此處依日期範圍與帳號篩選。';
      dataTable($('sessions-table'), {name: '工作階段', caption: '前段工作階段 · ' + modeName() + '排序', rows: list, sort: [isWeighted() ? 'wusd' : 'usd', 'desc'], pageSize: 15, placeholder: '搜尋帳號、模型或 session id…',
        empty: '此範圍沒有列入的工作階段。',
        columns: [
          {key: 'account', zh: '帳號', en: 'account', left: true, header: true},
          {key: 'start_utc', zh: '開始', en: 'start', left: true, render: s => shortTime(s.start_utc), title: s => localTime(s.start_utc) + ' → ' + localTime(s.end_utc)},
          {key: 'hours', zh: '時長', en: 'span', render: s => duration(s.hours)},
          {key: 'models', zh: '模型', en: 'models', left: true, sortable: false, render: s => {
            const node = el('span', {class: 'mchips'});
            Object.entries(s.models || {}).sort((a, b) => b[1].usd - a[1].usd).slice(0, 3).forEach(([k, v]) => { const chip = el('span', {class: 'mchip', title: k + ' · ' + money(v.usd)}, family(k).replace(/^gpt-/, '') + (isLong(k) ? ' 1M' : '')); chip.style.setProperty('--series', color(family(k))); node.append(chip); });
            return node;
          }},
          {key: 'requests', zh: '請求', en: 'requests', render: s => whole(s.requests)},
          {key: 'tokensAll', zh: 'Token', en: 'in + out', render: s => tokenNode(s.tokensAll)},
          {key: 'usd', zh: '原始 API 價值', en: 'raw USD', render: s => money(s.usd), cls: 'num-strong'},
          {key: 'wusd', zh: '額度加權', en: 'weighted USD', render: s => money(s.wusd), cls: 'cell-boost'},
          {key: 'rollout', zh: 'Rollout', en: 'session', left: true, render: s => { const node = el('span', {class: 'mono', title: (s.rollout || '') + (s.session_id ? '\nsession ' + s.session_id : '')}, (s.session_id || s.rollout || '—').slice(0, 13)); return s.archived ? h('span', {}, node, ' ', el('span', {class: 'badge'}, '封存')) : node; }}
        ]});
    } else {
      $('sessions-table').replaceChildren();
    }
    const top = rows.filter(r => r.observed && (r.total.requests > 0 || r.total.usd > 0)).map(r => ({day: r.day, usd: r.total.usd, wusd: r.total.wusd, requests: r.total.requests, tokensAll: r.total.input + r.total.output, quota: r.quota,
      lead: [...byModel(r.models)].sort((a, b) => b[1].usd - a[1].usd)[0], _search: r.day}));
    dataTable($('topdays-table'), {name: '高用量日', caption: '高用量日 · ' + modeName(), rows: top, sort: [isWeighted() ? 'wusd' : 'usd', 'desc'], pageSize: 10, search: false,
      columns: [
        {key: 'day', zh: '日期', en: 'date', left: true, header: true},
        {key: 'lead', zh: '主要模型', en: 'top model', left: true, sortable: false, render: r => { if (!r.lead) return '—'; const node = el('span', {class: 'model-cell'}); node.append(swatch(r.lead[0]), el('span', {}, r.lead[0])); return node; }},
        {key: 'requests', zh: '請求', en: 'requests', render: r => whole(r.requests)},
        {key: 'tokensAll', zh: 'Token', en: 'in + out', render: r => tokenNode(r.tokensAll)},
        {key: 'quota', zh: '額度消耗', en: 'quota %', render: r => pct(r.quota)},
        {key: 'usd', zh: '原始', en: 'raw USD', render: r => money(r.usd), cls: 'num-strong'},
        {key: 'wusd', zh: '加權', en: 'weighted', render: r => money(r.wusd), cls: 'cell-boost'}
      ]});
  }

  // ---------- details ----------
  function renderDailyTable(rows) {
    const list = rows.map(r => ({day: r.day, observed: r.observed, ...r.total, uncached: r.total.input - r.total.cached, hit: r.total.input ? r.total.cached / r.total.input * 100 : null,
      save: r.total.usd - r.total.wusd, quota: r.quota, _search: r.day}));
    const t = totalOf(new Map(rows.map((r, i) => [i, r.total])));
    const foot = el('tr');
    foot.append(el('th', {scope: 'row', class: 'left'}, '合計'), td(whole(t.requests)), tokenNode(t.input - t.cached, '', 'td'), tokenNode(t.cached, '', 'td'), tokenNode(t.output, '', 'td'),
      td(pct(t.input ? t.cached / t.input * 100 : null)), td(money(t.usd)), td(money(t.wusd), {class: 'cell-boost'}), td(money(t.usd - t.wusd), {class: 'cell-save'}), td(whole(t.credits)), td(''));
    dataTable($('daily-table'), {name: '每日明細', caption: '每日明細 · 依目前的帳號與日期範圍', rows: list, sort: ['day', 'desc'], pageSize: 31, footer: foot, search: false,
      columns: [
        {key: 'day', zh: '日期', en: 'date', left: true, header: true},
        {key: 'requests', zh: '請求', en: 'requests', render: r => r.observed ? whole(r.requests) : '—'},
        {key: 'uncached', zh: '未快取輸入', en: 'uncached', render: r => r.observed ? tokenNode(r.uncached) : '—'},
        {key: 'cached', zh: '快取輸入', en: 'cached', render: r => r.observed ? tokenNode(r.cached) : '—'},
        {key: 'output', zh: '輸出', en: 'output', render: r => r.observed ? tokenNode(r.output) : '—'},
        {key: 'hit', zh: '快取命中', en: 'cache hit', render: r => pct(r.hit)},
        {key: 'usd', zh: '原始 API 價值', en: 'raw USD', render: r => r.observed ? money(r.usd) : '—', cls: 'num-strong'},
        {key: 'wusd', zh: '額度加權', en: 'weighted USD', render: r => r.observed ? money(r.wusd) : '—', cls: 'cell-boost'},
        {key: 'save', zh: '3× 折算節省', en: 'saved', render: r => r.save > 0.0005 ? money(r.save) : '—', cls: 'cell-save'},
        {key: 'credits', zh: '訂閱 credits', en: 'credits', render: r => r.observed ? whole(r.credits) : '—'},
        {key: 'quota', zh: '每週額度消耗', en: 'quota %', render: r => pct(r.quota)}
      ]});
  }
  function renderPrices() {
    const exact = value => value == null ? '—' : Number(value).toLocaleString('en-US', {maximumFractionDigits: 10});
    const triple = rates => rates ? ['input', 'cached', 'output'].map(f => exact(rates[f])).join(' / ') : '—';
    const present = [...new Set(modelKeys.map(family))];
    const list = present.map(model => {
      const prices = (data.meta.prices || {})[model] || {}, sub = (data.meta.subscription_prices || {})[model];
      const alias = (data.meta.price_aliases || {})[model];
      return {model, short: triple(prices.short), long: prices.long ? triple(prices.long) : '—', m: multiplierOf(model), credits: sub ? triple(sub.standard) : '後援 fallback',
        fast: sub && sub.fast_multiplier != null ? sub.fast_multiplier + '×' : '—', note: (data.meta.unpriced_models || {})[model] ? '未定價，以 ' + data.meta.unpriced_models[model].priced_as + ' 計' : alias ? '別名 → ' + alias : '', _search: model};
    });
    dataTable($('price-table'), {name: '價格表', caption: 'API 價格（USD / 1M tokens：輸入 / 快取 / 輸出）與訂閱 credits', rows: list, sort: ['model', 'asc'], pageSize: 40, search: false,
      columns: [
        {key: 'model', zh: '模型', en: 'model', left: true, header: true, render: r => { const node = el('span', {class: 'model-cell'}); node.append(swatch(r.model), el('span', {}, r.model)); return node; }},
        {key: 'short', zh: '標準上下文', en: 'short ctx', sortable: false},
        {key: 'long', zh: '長上下文', en: '> threshold', sortable: false},
        {key: 'm', zh: '額度倍率', en: 'quota ×', render: r => el('span', {class: 'badge ' + (r.m !== 1 ? 'boost' : '')}, r.m + '×')},
        {key: 'credits', zh: '訂閱 credits', en: 'credits / 1M', sortable: false},
        {key: 'fast', zh: 'Fast 倍率', en: 'fast ×', sortable: false},
        {key: 'note', zh: '備註', en: 'note', left: true, sortable: false}
      ]});
    $('price-note').textContent = 'API 價格來源 ' + (data.meta.prices_source || '—') + '（擷取 ' + localTime(data.meta.prices_fetched_at) + '）；補充 ' + (data.meta.prices_overrides || '—') + '。長上下文 = 請求輸入超過 ' + tokens(data.meta.long_context_threshold || 272000) + ' tokens。';
  }
  function renderCaveats() {
    const meta = data.meta, notes = [
      '只計入本機的 rollout 檔案；其他機器上的用量看不到。USD 為 API 等值，不是實際支付金額。',
      '額度加權 = 原始 API 價值 ÷ 額度倍率。gpt-6.3-astra 提供標準模型 3 倍的 Codex 訂閱額度，因此每 1 美元原始價值只佔 1/3 的標準額度；倍率表在 prices.quota.json，可隨時調整。',
      '輸入包含快取輸入；輸出包含推理 token。檔案沒有快取寫入的計數，因此不計。',
      '每日額度 % 為當日消耗的百分點，跨帳號加總，重置後可能超過 100%。破折號代表沒有資料，不代表零。',
      '日期以瀏覽器時區由 UTC 小時桶重組；第一天與最後一天可能不完整。',
      '封存（archive）中的 rollout 若同時存在於即時目錄，只讀取一次（即時檔優先）；跨檔重複的 response_id 也只計一次。',
      '訂閱 credits 為依公開費率表的估算；未知服務層級以 Standard 計價。'
    ];
    const unpriced = Object.entries(meta.unpriced_models || {});
    if (unpriced.length) notes.unshift('警告：下列模型不在價格表中，暫以 ' + unpriced[0][1].priced_as + ' 計價：' + unpriced.map(([m, u]) => m + '（' + whole(u.requests) + ' 次請求）').join('、') + '。');
    const roots = meta.extra_session_roots || {};
    if (Object.keys(roots).length) notes.push('額外 session 根目錄（封存）：' + Object.entries(roots).map(([a, n]) => a + ' ' + n).join('、') + (meta.auto_archive ? '（自動偵測）' : '') + '。');
    if (meta.service_tier_counts) notes.push('服務層級：' + Object.entries(meta.service_tier_counts).map(([t, c]) => t + ' ' + whole(c)).join(' · ') + '。');
    replace('caveat-list', ...notes.map(n => el('li', {}, n)));
  }

  // ---------- controls ----------
  function toggle(set, key) { if (set.has(key)) set.delete(key); else set.add(key); }
  function save() { try { localStorage.setItem(STORE + 'view', JSON.stringify({range: state.range, mode: state.mode, metric: state.metric})); } catch (error) { /* storage unavailable */ } }
  function syncControls() {
    document.querySelectorAll('[data-range]').forEach(b => b.setAttribute('aria-pressed', b.dataset.range === state.range ? 'true' : 'false'));
    document.querySelectorAll('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === state.mode ? 'true' : 'false'));
    document.querySelectorAll('[data-metric]').forEach(b => b.setAttribute('aria-pressed', b.dataset.metric === state.metric ? 'true' : 'false'));
    const pills = [h('button', {type: 'button', class: 'pill', 'aria-pressed': state.accounts ? 'false' : 'true', 'data-account': '*'}, '全部帳號')];
    for (const acc of data.meta.accounts) {
      const node = el('button', {type: 'button', class: 'pill', 'aria-pressed': state.accounts && state.accounts.has(acc) ? 'true' : 'false', 'data-account': acc});
      node.append(el('i', {class: 'dot'}), el('span', {}, acc)); pills.push(node);
    }
    replace('account-pills', ...pills);
    $('account-control').hidden = data.meta.accounts.length < 2;
  }
  function refresh(animate = true) {
    state.animate = animate;
    const rows = dayRows();
    syncControls();
    const range = rangeDays();
    $('range-text').textContent = (range[0] || '—') + ' → ' + (range[range.length - 1] || '—') + ' · ' + range.length + ' 天 · ' + selectedAccounts().length + ' 個帳號 · ' + modeName();
    renderKpis(rows); renderMonthly(); renderTrend(rows); renderWeeklyChart(rows); renderDonut(rows); renderWeightBars(rows); renderModelTable(rows);
    renderAccounts(rows); renderWeeklyWindows(); renderCycles(); renderCapacity(); renderSessions(rows); renderDailyTable(rows);
    state.animate = false;
  }
  function initialize(next) {
    data = validate(next);
    rebucketHourly();
    const found = new Set();
    for (const accounts of Object.values(data.hourly)) for (const bucket of Object.values(accounts)) for (const [key] of entries(bucket)) found.add(key);
    data.cycles.forEach(c => entries(c.by_model).forEach(([key]) => found.add(key)));
    modelKeys = [...found].sort();
    baseModels = [...new Set(modelKeys.map(family))];
    buildPalette(baseModels);
    days = calendarDays();
    if (state.range !== 'all' && days.length && Number(state.range) >= days.length) state.range = 'all';
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone, offset = -new Date().getTimezoneOffset() / 60;
    const generated = data.meta.generated_utc || (data.meta.generated ? data.meta.generated.replace(' ', 'T') + 'Z' : null);
    $('hero-sub').textContent = '資料期間 ' + (days[0] || '—') + ' → ' + (days[days.length - 1] || '—') + ' · 快照 ' + localTime(generated) + ' · 時區 ' + zone + '（UTC' + (offset >= 0 ? '+' : '') + offset + '）';
    const chips = [el('span', {class: 'chip'}, data.meta.accounts.length + ' 個帳號')];
    const roots = Object.values(data.meta.extra_session_roots || {}).reduce((a, b) => a + b, 0);
    if (roots) chips.push(el('span', {class: 'chip ok', title: '已納入封存 rollout；重複的 rollout 只讀一次'}, '含封存 · ' + roots + ' 個根目錄'));
    const boosted = Object.keys((quotaTable().models || {})).filter(m => baseModels.includes(m));
    if (boosted.length) chips.push(el('span', {class: 'chip boost'}, boosted.map(m => m + ' ' + multiplierOf(m) + '× 額度').join(' · ')));
    if (data.meta.sessions_total != null) chips.push(el('span', {class: 'chip'}, whole(data.meta.sessions_total) + ' 個工作階段'));
    replace('hero-chips', ...chips);
    const unpriced = Object.keys(data.meta.unpriced_models || {});
    $('unpriced').hidden = !unpriced.length;
    $('unpriced').textContent = unpriced.length ? '⚠ 有模型不在價格表中，暫以後援模型計價：' + unpriced.join('、') + '。請以 scripts/fetch_prices.py 更新價格或在 prices.overrides.json 加入別名。' : '';
    renderPrices(); renderCaveats(); refresh(true);
  }

  let embedded;
  // Theme: system preference unless the viewer picked one (persisted in localStorage).
  const THEMES = ['auto', 'light', 'dark'];
  let themeChoice = 'auto';
  try { themeChoice = localStorage.getItem(STORE + 'theme') || config.theme || 'auto'; } catch (error) { themeChoice = config.theme || 'auto'; }
  if (!THEMES.includes(themeChoice)) themeChoice = 'auto';
  const systemDark = matchMedia('(prefers-color-scheme: dark)');
  function applyTheme() {
    const dark = themeChoice === 'dark' || (themeChoice === 'auto' && systemDark.matches);
    document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
    const names = {auto: '自動', light: '淺色', dark: '深色'};
    $('theme-label').textContent = names[themeChoice];
    $('theme-toggle').setAttribute('title', '主題：' + names[themeChoice] + '（點擊切換 自動 / 淺色 / 深色）');
  }
  applyTheme();
  systemDark.addEventListener('change', () => { if (themeChoice === 'auto') { applyTheme(); if (data) refresh(false); } });
  $('theme-toggle').addEventListener('click', () => {
    themeChoice = THEMES[(THEMES.indexOf(themeChoice) + 1) % THEMES.length];
    try { localStorage.setItem(STORE + 'theme', themeChoice); } catch (error) { /* storage unavailable */ }
    applyTheme(); if (data) refresh(false);
  });
  try {
    const saved = JSON.parse(localStorage.getItem(STORE + 'view') || '{}');
    if (['7', '14', '30', 'all'].includes(saved.range)) state.range = saved.range;
    if (['raw', 'weighted'].includes(saved.mode)) state.mode = saved.mode;
    if (['usd', 'tokens'].includes(saved.metric)) state.metric = saved.metric;
  } catch (error) { /* ignore */ }
  document.addEventListener('click', event => {
    const target = event.target.closest ? event.target.closest('[data-range],[data-mode],[data-metric],[data-account]') : null;
    if (!target || !data) return;
    if (target.dataset.range) state.range = target.dataset.range;
    else if (target.dataset.mode) state.mode = target.dataset.mode;
    else if (target.dataset.metric) state.metric = target.dataset.metric;
    else if (target.dataset.account) {
      const acc = target.dataset.account;
      if (acc === '*') state.accounts = null;
      else {
        if (!state.accounts) state.accounts = new Set([acc]);
        else { toggle(state.accounts, acc); if (!state.accounts.size || state.accounts.size === data.meta.accounts.length) state.accounts = null; }
      }
    }
    save(); tipHide(); refresh(true);
  });
  // Scroll-spy for the section tabs.
  const links = [...document.querySelectorAll('.nav a')];
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(items => {
      for (const item of items) if (item.isIntersecting) links.forEach(a => a.setAttribute('aria-current', a.getAttribute('href') === '#' + item.target.id ? 'true' : 'false'));
    }, {rootMargin: '-40% 0px -55% 0px'});
    links.forEach(a => { const section = document.querySelector(a.getAttribute('href')); if (section) observer.observe(section); });
  }
  let resizeFrame = 0, lastWidth = innerWidth;
  addEventListener('resize', () => {
    if (Math.abs(innerWidth - lastWidth) < 8) return;
    lastWidth = innerWidth; cancelAnimationFrame(resizeFrame);
    resizeFrame = requestAnimationFrame(() => { if (data) { const rows = dayRows(); renderMonthly(); renderTrend(rows); renderWeeklyChart(rows); } });
  });
  addEventListener('scroll', tipHide, {passive: true});
  try { embedded = validate(JSON.parse($('usage-data').textContent)); initialize(embedded); }
  catch (error) {
    $('source-status').textContent = '無法讀取用量資料：' + error.message + '。請重新產生報表。';
    console.error(error);
    return;
  }
  async function fetchData() {
    if (!config.dataUrl) return;
    $('source-status').textContent = '正在更新資料；目前顯示內嵌快照。';
    const controller = new AbortController(), timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch(config.dataUrl, {signal: controller.signal, credentials: 'omit', cache: 'no-store'});
      if (!response.ok) throw new Error('HTTP ' + response.status);
      initialize(validate(await response.json()));
      $('source-status').textContent = '已載入最新資料 · ' + config.dataUrl;
    } catch (error) {
      initialize(embedded);
      $('source-status').textContent = '更新失敗，使用內嵌快照（請檢查網址、伺服器與 CORS 設定）。';
    } finally { clearTimeout(timeout); }
  }
  if (config.dataUrl) fetchData();
  else $('source-status').textContent = '內嵌資料 · 可離線開啟 · 無外部相依';
})();
"""

THEME_BOOT = r"""(function(){try{var c=localStorage.getItem('usage-report:theme')||document.documentElement.getAttribute('data-default-theme')||'auto';var d=c==='dark'||(c!=='light'&&matchMedia('(prefers-color-scheme: dark)').matches);document.documentElement.setAttribute('data-theme',d?'dark':'light');}catch(e){}})();"""

# Fields the dashboard reads from each model bucket; everything else is dropped from the embedded copy.
EMBED_FIELDS = ('model', 'context', 'input', 'cached', 'output', 'requests', 'usd', 'usd_quota_weighted',
                'credits', 'credits_fast', 'api_usd_from_credits', 'fast_requests', 'quota_boosted_requests')


def _round(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            return value
        return round(value, 6)
    return value


def _slim_bucket(bucket):
    """Keep the model metrics the page uses; drop per-tier copies (they are in usage.json)."""
    out = {}
    for key, value in (bucket or {}).items():
        if key == '_usage_pct':
            out[key] = value
        elif key.startswith('_'):
            continue
        elif isinstance(value, dict):
            out[key] = {f: _round(value[f]) for f in EMBED_FIELDS if f in value}
        else:
            out[key] = value
    return out


def slim(data):
    """A smaller copy for embedding: same schema, fewer per-bucket fields (usage.json stays complete)."""
    data = dict(data)
    for section in ('daily', 'hourly'):
        if isinstance(data.get(section), dict):
            data[section] = {stamp: {acc: _slim_bucket(b) for acc, b in accounts.items()}
                             for stamp, accounts in data[section].items()}
    if isinstance(data.get('cycles'), list):
        data['cycles'] = [dict(c, by_model=_slim_bucket(c.get('by_model'))) for c in data['cycles']]
    if isinstance(data.get('weekly_windows'), list):
        windows = []
        for w in data['weekly_windows']:
            w = dict(w)
            for part in ('quota_funded', 'over_limit'):
                if isinstance(w.get(part), dict):
                    w[part] = {k: _round(v) for k, v in w[part].items() if k != 'by_model'}
            windows.append(w)
        data['weekly_windows'] = windows
    return data


def script_json(value):
    """Escape HTML raw-text terminators without changing the decoded JSON."""
    return (json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            .replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
            .replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))


def load_quota_weights(path=None):
    """Fallback multiplier table for older usage JSON without meta.quota_weights."""
    path = Path(path) if path else ROOT / 'prices.quota.json'
    try:
        table = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return {'default_multiplier': table.get('default_multiplier', 1), 'file': path.name,
            'models': {m: {k: v for k, v in e.items() if not k.startswith('_')} for m, e in table.get('models', {}).items()},
            'prefix_rules': [{k: v for k, v in r.items() if not k.startswith('_')} for r in table.get('prefix_rules', [])]}


ICON_LOGO = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M5 19V12M12 19V5M19 19V9"/></svg>'
ICON_THEME = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17" /><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor" stroke="none"/></svg>'


def render(data, title='Codex 用量報告 · API 價值與 3× 額度加權', theme='auto', data_url=None, quota_weights=None):
    """Package data only: all report calculations and DOM rendering live in JS."""
    if theme not in ('auto', 'light', 'dark'):
        raise ValueError('theme must be auto, light or dark')
    title = html.escape(title, quote=True)
    initial = 'dark' if theme == 'dark' else 'light'
    report_config = {'dataUrl': data_url, 'theme': theme,
                     'quotaWeights': quota_weights if quota_weights is not None else load_quota_weights()}
    return f'''<!doctype html>
<html lang="zh-Hant-TW" data-theme="{initial}" data-default-theme="{theme}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{title}</title>
<script id="theme-boot">{THEME_BOOT}</script>
<style>{CSS}</style>
</head>
<body>
<a class="skip" href="#overview">跳到總覽</a>
<noscript>此報表需要 JavaScript，請啟用後重新開啟。</noscript>
<header class="topbar">
  <div class="bar-inner">
    <div class="bar-row">
      <div class="brand"><span class="logo">{ICON_LOGO}</span><div class="brand-text"><strong>Codex 用量報告</strong><span>Usage report · 本機 rollout</span></div></div>
      <nav class="nav" aria-label="報表區段">
        <a href="#overview" aria-current="true">總覽</a>
        <a href="#monthly">各月額度</a>
        <a href="#trends">每日 / 每週趨勢</a>
        <a href="#models">模型與 3× 加權</a>
        <a href="#accounts">帳號</a>
        <a href="#sessions">工作階段</a>
        <a href="#details">明細</a>
      </nav>
      <button type="button" class="icon-btn" id="theme-toggle">{ICON_THEME}<span id="theme-label">自動</span></button>
    </div>
    <div class="controls" role="toolbar" aria-label="篩選">
      <div class="control"><span class="control-label">期間</span>
        <div class="seg" role="group" aria-label="日期範圍">
          <button type="button" data-range="7" aria-pressed="false">7 天</button><button type="button" data-range="14" aria-pressed="false">14 天</button><button type="button" data-range="30" aria-pressed="true">30 天</button><button type="button" data-range="all" aria-pressed="false">全部</button>
        </div></div>
      <div class="control"><span class="control-label">圖表主軸</span>
        <div class="seg boost" role="group" aria-label="實際扣抵或原始 API 價值">
          <button type="button" data-mode="weighted" aria-pressed="true">實際扣抵額度（3× 加權）</button><button type="button" data-mode="raw" aria-pressed="false">原始 API 價值（牌價）</button>
        </div></div>
      <div class="control" id="account-control"><span class="control-label">帳號</span><div class="pills" id="account-pills" role="group" aria-label="帳號篩選"></div></div>
    </div>
  </div>
</header>
<main>
  <div class="alert" id="unpriced" role="alert" hidden></div>
  <section id="overview" class="block" style="margin-top:0" aria-labelledby="hero-title">
    <div class="hero">
      <div><h1 id="hero-title">{title}</h1><p class="sub" id="hero-sub"></p><p class="micro" id="range-text"></p></div>
      <div class="chips" id="hero-chips"></div>
    </div>
    <div class="mode-banner" id="mode-banner" role="status"></div>
    <div class="hero-compare" id="hero-compare"></div>
    <div class="kpis" id="kpis"></div>
  </section>

  <section id="monthly" class="block" aria-labelledby="monthly-title">
    <div class="block-head"><div><h2 id="monthly-title">各月額度消耗 <span class="en">Monthly quota &amp; API value</span></h2><p class="sub" id="monthly-summary"></p></div>
      <div class="legend"><button type="button" aria-pressed="true" disabled><i class="sw" style="background:var(--raw)"></i><span>原始 API 牌價</span></button><button type="button" aria-pressed="true" disabled><i class="sw" style="background:var(--boost)"></i><span>實際扣抵額度（加權）</span></button><button type="button" aria-pressed="true" disabled><i class="sw line" style="background:var(--warn)"></i><span>實測消耗週額度 %（右軸）</span></button></div></div>
    <article class="card"><div class="chart" id="monthly-chart"></div>
      <div class="chart-foot"><span class="micro">灰柱 = 官方 API 牌價 · 紫柱 = 實際扣抵訂閱額度（gpt-6.3-astra 按 1/3 計算）· 橘線 = 各月實測消耗每週額度加總（每 100% = 1 個滿額週期）</span></div></article>
    <article class="card" style="margin-top:16px"><div id="monthly-table"></div></article>
  </section>

  <section id="trends" class="block" aria-labelledby="trends-title">
    <div class="block-head"><div><h2 id="trends-title">每日 / 每週趨勢 <span class="en">Trends</span> <span class="pill-mode" data-mode-badge></span></h2><p class="sub" id="trend-summary"></p></div>
      <div class="seg" role="group" aria-label="圖表指標"><button type="button" data-metric="usd" aria-pressed="true">金額</button><button type="button" data-metric="tokens" aria-pressed="false">Token</button></div></div>
    <div class="grid g-main">
      <article class="card"><div class="card-head"><h3>每日用量（依模型堆疊）</h3><div class="legend" id="trend-legend" aria-label="圖例（點擊切換顯示）"></div></div><div class="chart" id="trend-chart"></div>
        <div class="chart-foot"><span class="micro">滑過或以方向鍵瀏覽每日明細（同時顯示實際扣抵與原始牌價）· 點擊圖例可隱藏 / 顯示系列 · 加權模式下虛線框為原始 API 牌價</span></div></article>
      <article class="card"><div class="card-head"><h3>每週：原始 API 牌價 vs 實際扣抵額度</h3><div class="legend"><button type="button" aria-pressed="true" disabled><i class="sw" style="background:var(--raw)"></i><span>原始牌價</span></button><button type="button" aria-pressed="true" disabled><i class="sw" style="background:var(--boost)"></i><span>實際扣抵</span></button></div></div><div class="chart" id="weekly-chart"></div>
        <div class="chart-foot"><span class="micro">週一起算 · 兩柱差距即 3× 額度折算省下的訂閱額度</span></div></article>
    </div>
  </section>

  <section id="models" class="block" aria-labelledby="models-title">
    <div class="block-head"><div><h2 id="models-title">模型與 3× 額度加權 <span class="en">Models &amp; quota weighting</span></h2><p class="sub">gpt-6.3-astra 提供標準模型 3 倍的 Codex 訂閱額度：同樣的原始 API 價值，實際只扣 1/3 的標準訂閱額度。</p></div></div>
    <div class="grid g-models">
      <article class="card"><div class="card-head"><h3>模型組成</h3><span class="pill-mode" data-mode-badge></span></div><div id="mix-donut"></div></article>
      <article class="card"><div class="card-head"><h3>原始牌價 vs 實際扣抵（每個模型）</h3><span class="micro">上條 = 官方 API 牌價 · 下條 = 實際扣抵額度</span></div><div id="weight-bars"></div><div class="formula" id="weight-formula"></div></article>
    </div>
    <article class="card" style="margin-top:16px"><div class="card-head"><h3>模型明細</h3><span class="micro">可排序、可搜尋 · 1M ctx = 長上下文計價</span></div><div id="model-table"></div></article>
  </section>

  <section id="accounts" class="block" aria-labelledby="accounts-title">
    <div class="block-head"><div><h2 id="accounts-title">帳號 <span class="en">Accounts</span></h2><p class="sub">每週額度為最新觀測值（不受日期範圍影響）；金額依目前範圍與計價模式。</p><p class="sub" id="account-note" hidden>此舊版資料沒有帳號即時狀態。</p></div></div>
    <div class="acct-grid" id="account-cards"></div>
    <details class="fold" id="weekly-windows" hidden open><summary><span id="weekly-windows-heading">每週額度窗口</span></summary><div class="fold-body"><div id="weekly-windows-table"></div><p class="micro" id="weekly-windows-note" style="margin-top:8px"></p></div></details>
    <details class="fold"><summary>額度週期 <span class="en">Quota cycles</span><span class="sum-meta" id="cycle-count"></span></summary><div class="fold-body"><div id="cycle-table"></div></div></details>
    <details class="fold" id="capacity-fold"><summary>方案容量 <span class="en">Plan capacity</span></summary><div class="fold-body"><div class="seg" id="capacity-tabs" role="group" aria-label="窗口種類" style="margin-bottom:10px"></div><div id="capacity-table"></div><p class="micro" id="capacity-mixed"></p></div></details>
  </section>

  <section id="sessions" class="block" aria-labelledby="sessions-title">
    <div class="block-head"><div><h2 id="sessions-title">工作階段與高用量 <span class="en">Sessions · top runs</span></h2><p class="sub" id="sessions-sub"></p></div></div>
    <div class="grid">
      <article class="card"><p class="sub" id="sessions-missing" hidden>此資料沒有工作階段統計；請以新版 scripts/collect.py 重新收集。</p><div id="sessions-table"></div></article>
      <article class="card"><div class="card-head"><h3>高用量日</h3><span class="micro">依目前範圍</span></div><div id="topdays-table"></div></article>
    </div>
  </section>

  <section id="details" class="block" aria-labelledby="details-title">
    <div class="block-head"><div><h2 id="details-title">明細 <span class="en">Details</span></h2></div></div>
    <details class="fold"><summary>每日明細 <span class="en">Daily</span></summary><div class="fold-body"><div id="daily-table"></div></div></details>
    <details class="fold"><summary>價格與倍率 <span class="en">Pricing</span></summary><div class="fold-body"><div id="price-table"></div><p class="micro" id="price-note" style="margin-top:8px"></p></div></details>
    <details class="fold"><summary>注意事項與方法 <span class="en">Caveats</span></summary><div class="fold-body"><ul class="caveats" id="caveat-list"></ul></div></details>
  </section>
  <footer class="foot"><span id="source-status" role="status" aria-live="polite"></span><span>usage-report · 自包含 HTML（無 CDN）</span></footer>
</main>
<div class="tip" id="tip" role="tooltip" hidden></div>
<script type="application/json" id="usage-data">{script_json(slim(data))}</script>
<script type="application/json" id="report-config">{script_json(report_config)}</script>
<script>{JAVASCRIPT}</script>
</body>
</html>
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--in', dest='inp', default=ROOT / 'out' / 'usage.json')
    parser.add_argument('--out', default=ROOT / 'out' / 'report.html')
    parser.add_argument('--title', default='Codex 用量報告 · API 價值與 3× 額度加權')
    parser.add_argument('--theme', choices=('auto', 'light', 'dark'), default='auto',
                        help='default theme when the viewer has not chosen one (auto follows the system)')
    parser.add_argument('--data-url', metavar='URL', help='Fetch this JSON URL at page load; use the embedded snapshot if fetching fails')
    parser.add_argument('--quota-weights', metavar='JSON', help='fallback quota multiplier table for usage JSON without meta.quota_weights (default prices.quota.json)')
    args = parser.parse_args()
    with open(args.inp, encoding='utf-8') as source:
        data = json.load(source)
    output = Path(args.out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(data, args.title, args.theme, args.data_url, load_quota_weights(args.quota_weights)), encoding='utf-8')
    print('wrote', output, f'({output.stat().st_size / 1e6:.1f} MB)')


if __name__ == '__main__':
    main()
