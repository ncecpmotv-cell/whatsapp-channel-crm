"""Server-rendered Arabic UI — one process, one port, zero JS build.

Pages: dashboard, content board, contacts, deals, metrics.
Every mutating action is a plain HTML form POST (works on any phone browser).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import re
import threading
from urllib.parse import parse_qs

STAGES_AR = {
    "draft": "مسودة",
    "scheduled": "معتمد ومجدول",
    "publishing": "جارٍ النشر",
    "published": "منشور",
    "failed": "ملغى",
}
TYPE_AR = {
    "text": "نص", "image": "صورة", "video": "فيديو", "audio": "صوت",
    "file": "ملف", "link": "رابط", "poll": "استبيان", "none": "نص",
}
CONTACT_STAGES_AR = {
    "lead": "مهتم",
    "qualified": "مؤهل",
    "customer": "عميل",
    "partner": "شريك",
    "cold": "بارد",
}
INTENT_AR = {
    "استفسار": "استفسار",
    "تعاون": "تعاون",
    "دعم": "دعم",
    "فرصة": "فرصة",
    "شكوى": "شكوى",
    "أخرى": "أخرى",
}
PRIORITY_AR = {0: "عادي", 1: "مهم", 2: "عاجل", 3: "حرج"}
WA_FORMAT_HINT = ("صيغ واتساب: *عريض* · _مائل_ · - قائمة · 1. ترقيم · رابط كامل في سطر. "
                  "لا تستخدم ** أو # أو [نص](رابط).")
DEAL_STAGES_AR = {
    "new": "جديد",
    "contacted": "تواصل",
    "proposal": "عرض",
    "negotiation": "تفاوض",
    "won": "فاز",
    "lost": "خسر",
}

CSS = """
/* ---- tokens ---------------------------------------------------------- */
:root{
  --pico-font-family:"IBM Plex Sans Arabic",system-ui,-apple-system,"Segoe UI",sans-serif;
  --surface-0:#0f1512; --surface-1:#18211c; --surface-2:#0b110e;
  --line:#2a3a31; --ink:#eef3ee; --ink-2:#9db0a3;
  --accent:#c5a059; --accent-ink:#10160f; --ok:#4caf7d; --warn:#d9a04a; --bad:#d97474;
  --fs-1:13px; --fs-2:15px; --fs-3:17px; --fs-4:20px; --fs-5:22px;
  --sp-1:6px; --sp-2:10px; --sp-3:14px; --sp-4:20px;
  --r-1:10px; --r-2:14px;

  /* Pico mapping: one accent for every interactive element */
  --pico-primary:var(--accent); --pico-primary-hover:#d8b56f;
  --pico-primary-focus:rgba(197,160,89,.25);
  --pico-primary-background:var(--accent); --pico-primary-border:var(--accent);
  --pico-primary-hover-background:#d8b56f; --pico-primary-hover-border:#d8b56f;
  --pico-primary-inverse:var(--accent-ink);
  --pico-background-color:var(--surface-0); --pico-card-background-color:var(--surface-1);
  --pico-card-border-color:var(--line); --pico-border-color:var(--line);
  --pico-color:var(--ink); --pico-muted-color:var(--ink-2);
  --pico-form-element-background-color:#0d1411; --pico-form-element-border-color:var(--line);
  --pico-form-element-color:var(--ink); --pico-form-element-focus-color:var(--accent);
  --pico-h1-color:var(--ink); --pico-h2-color:var(--ink); --pico-h3-color:var(--ink);
  --pico-border-radius:var(--r-1); --pico-spacing:12px;
}
/* ---- base ------------------------------------------------------------ */
html{font-size:100%}
body{background:var(--surface-0);font-size:var(--fs-3);line-height:1.6;
  -webkit-text-size-adjust:100%;text-size-adjust:100%}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:var(--r-1)}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
h1{font-size:var(--fs-5);line-height:1.35;margin:4px 0 var(--sp-3)}
h2{font-size:var(--fs-2);font-weight:700;color:var(--ink);display:flex;align-items:center;
  gap:8px;margin:var(--sp-4) 0 var(--sp-2);text-align:start}
h2::before{content:"";width:3px;height:16px;border-radius:2px;background:var(--accent);flex:0 0 3px}
/* ---- header ---------------------------------------------------------- */
header.top{display:flex;gap:var(--sp-2);align-items:center;flex-wrap:wrap;
  padding:10px 16px;border-bottom:1px solid var(--line);background:var(--surface-2);
  position:sticky;top:0;z-index:30}
header.top .brand{font-weight:700;color:var(--accent);margin-inline-end:auto;font-size:var(--fs-2)}
header.top nav{display:flex;gap:6px;flex-wrap:wrap}
header.top nav a{display:inline-flex;align-items:center;gap:6px;padding:8px 10px;
  border-radius:var(--r-1);border:1px solid var(--line);background:var(--surface-1);
  font-size:var(--fs-1);color:var(--ink-2);text-decoration:none;min-height:44px}
header.top nav a.on{color:var(--ink);border-color:var(--accent)}
header.top nav a svg{width:16px;height:16px;flex:0 0 16px}
.bell{display:inline-flex;align-items:center;justify-content:center;gap:4px;
  min-width:44px;min-height:44px;border-radius:var(--r-1);border:1px solid var(--line);
  background:var(--surface-1);color:var(--ink-2);font-size:var(--fs-1);text-decoration:none}
.bell.hot{color:var(--accent);border-color:var(--accent);font-weight:700}
/* ---- structure ------------------------------------------------------- */
main{padding-bottom:var(--sp-4)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
  gap:var(--sp-2);margin:var(--sp-2) 0}
.stat{background:var(--surface-1);border:1px solid var(--line);border-radius:var(--r-2);
  padding:var(--sp-3);display:flex;flex-direction:column;gap:2px;min-height:78px;justify-content:center}
.stat.zero b{color:var(--ink-2)}
.stat b{font-size:var(--fs-4);line-height:1.2;color:var(--accent);
  font-variant-numeric:tabular-nums;font-feature-settings:"tnum";font-weight:700}
.stat span{font-size:var(--fs-1);color:var(--ink-2);line-height:1.4}
.card{background:var(--surface-1);border:1px solid var(--line);border-radius:var(--r-2);
  padding:var(--sp-3);margin:var(--sp-2) 0}
.card pre{white-space:pre-wrap;margin:6px 0;font-family:inherit;font-size:var(--fs-2);color:var(--ink)}
.badge{display:inline-block;font-size:var(--fs-1);line-height:1.6;padding:2px 10px;
  border-radius:999px;border:1px solid var(--line);color:var(--ink-2);white-space:nowrap}
.badge.published{color:var(--ok);border-color:var(--ok)}
.badge.failed{color:var(--bad);border-color:var(--bad)}
.badge.scheduled{color:var(--warn);border-color:var(--warn)}
.badge.review{color:var(--accent);border-color:var(--accent)}
.muted{color:var(--ink-2);font-size:var(--fs-1);font-variant-numeric:tabular-nums}
.row{display:flex;justify-content:space-between;gap:var(--sp-2);align-items:flex-start;flex-wrap:wrap}
.stack{display:flex;flex-direction:column;gap:4px;min-width:0}
.chart{display:flex;align-items:flex-end;gap:4px;height:90px;margin-top:6px}
.chart .bar{flex:1;background:#0d1411;border-radius:4px;display:flex;align-items:flex-end;min-width:6px}
.chart .bar i{display:block;width:100%;background:linear-gradient(180deg,var(--accent),#3e4d42);border-radius:4px}
.notif{display:flex;gap:10px;align-items:flex-start}
.notif .dot{width:8px;height:8px;border-radius:50%;background:var(--accent);margin-top:8px;flex:0 0 8px}
.notif.read{opacity:.6}
table{width:100%}
table td{padding:8px 4px;border-bottom:1px solid var(--line);font-size:var(--fs-1)}
button,input,select,textarea{font-size:var(--fs-2)}
button{min-height:44px;padding-inline:16px;font-weight:600}
/* ---- compact screens ------------------------------------------------- */
@media (max-width:640px){
  header.top{padding:8px 12px}
  header.top .brand{font-size:var(--fs-1);color:var(--ink-2);font-weight:600}
  header.top nav{position:fixed;inset-inline:0;bottom:0;display:flex;justify-content:space-between;
    background:var(--surface-2);border-top:1px solid var(--line);padding:2px 4px;
    padding-bottom:calc(2px + env(safe-area-inset-bottom));z-index:40;gap:0}
  header.top nav a{flex:1;flex-direction:column;gap:1px;border:none;background:transparent;
    font-size:9.5px;color:var(--ink-2);padding:2px 1px;min-height:42px;justify-content:center;
    border-top:2px solid transparent;border-radius:0}
  header.top nav a svg{width:16px;height:16px;flex:0 0 16px}
  header.top nav a.on{color:var(--accent);border-top-color:var(--accent);font-weight:700}
  main{padding-bottom:calc(150px + env(safe-area-inset-bottom)) !important}
  h1{font-size:var(--fs-4)}
  .grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
  .stat{min-height:74px;padding:10px 12px}
  .card{padding:12px}
  .row{flex-direction:column;align-items:flex-start}
  form{flex-direction:column;align-items:stretch}
  form button{width:100%}
  .row form{flex-direction:row}
  .row form button{width:auto}
}
/* ---- progressive disclosure ------------------------------------------ */
details.panel{background:var(--surface-1);border:1px solid var(--line);border-radius:var(--r-2);
  margin:var(--sp-2) 0;overflow:hidden}
details.panel>summary{list-style:none;cursor:pointer;padding:14px;display:flex;align-items:center;
  gap:8px;font-size:var(--fs-2);font-weight:600;min-height:52px}
details.panel>summary::-webkit-details-marker{display:none}
details.panel>summary::after{content:"›";margin-inline-start:auto;color:var(--ink-2);
  transition:transform .18s ease;display:inline-block;font-size:20px;line-height:1}
details.panel[open]>summary::after{transform:rotate(90deg)}
details.panel>.body{padding:0 14px 14px}
details.panel[open]>summary{border-bottom:1px solid var(--line)}
/* ---- filter chips ----------------------------------------------------- */
.chips{display:flex;flex-wrap:wrap;gap:8px;padding:2px 0 10px}
.chips a{display:inline-flex;align-items:center;min-height:29px;padding:0 9px;
  border-radius:999px;border:1px solid var(--line);background:var(--surface-1);color:var(--ink-2);
  font-size:11.5px;text-decoration:none;white-space:nowrap;
  transition:background .15s ease,color .15s ease,border-color .15s ease,transform .12s ease}
.chips a.on{background:rgba(197,160,89,.12);border-color:var(--accent);color:var(--accent);font-weight:700}
.chips a:active{transform:scale(.97)}
/* ---- header primary action (replaces the floating button) --------------- */
.head-act{display:none;align-items:center;justify-content:center;width:44px;height:44px;
  border-radius:12px;border:1px solid var(--accent);color:var(--accent);
  font-size:24px;line-height:1;text-decoration:none;background:rgba(197,160,89,.10);
  padding:0 0 2px}
.head-act:hover{background:rgba(197,160,89,.18)}
@media (max-width:640px){.head-act{display:inline-flex}}
@media (min-width:641px){.head-act{display:inline-flex;width:40px;height:40px;font-size:22px}}
/* ---- toast ------------------------------------------------------------ */
.toast{position:fixed;inset-inline:12px;bottom:calc(132px + env(safe-area-inset-bottom));z-index:60;
  display:flex;align-items:center;gap:10px;max-width:520px;margin-inline:auto;padding:12px 14px;
  border-radius:var(--r-2);background:#1d2a23;border:1px solid var(--accent);color:var(--ink);
  font-size:var(--fs-2);box-shadow:0 10px 30px rgba(0,0,0,.5);
  transition:opacity .2s ease,transform .2s ease}
.toast.out{opacity:0;transform:translateY(8px)}
@media (min-width:641px){.toast{bottom:24px}}
/* ---- skeleton --------------------------------------------------------- */
.skel{position:fixed;inset:0;z-index:70;background:rgba(11,17,14,.94);padding:76px 16px 16px;
  display:flex;flex-direction:column;gap:10px}
.skel .bar{height:14px;border-radius:8px;background:linear-gradient(90deg,#1b2620 25%,#24332b 37%,#1b2620 63%);
  background-size:400% 100%;animation:sh 1.2s ease-in-out infinite}
.skel .card-s{height:86px;border-radius:var(--r-2);border:1px solid var(--line);
  background:linear-gradient(90deg,#1b2620 25%,#24332b 37%,#1b2620 63%);
  background-size:400% 100%;animation:sh 1.2s ease-in-out infinite}
@keyframes sh{0%{background-position:100% 0}100%{background-position:0 0}}
/* ---- pull to refresh -------------------------------------------------- */
.ptr{position:fixed;top:0;inset-inline:0;height:var(--pull,0px);overflow:hidden;display:flex;
  align-items:center;justify-content:center;background:var(--surface-2);color:var(--accent);
  z-index:50;transition:height .1s linear;font-size:18px}
.ptr.on{transition:none}
/* ---- empty state ------------------------------------------------------ */
.empty{text-align:center;padding:28px 16px;border:1px dashed var(--line);
  border-radius:var(--r-2);color:var(--ink-2)}
.empty b{display:block;color:var(--ink);font-size:var(--fs-3);margin-bottom:6px}
.empty [role=button]{margin-top:12px}
/* ---- content card ----------------------------------------------------- */
.post{display:flex;flex-direction:column;gap:0}
.post-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;margin-bottom:4px}
.post-head .badge{flex:0 0 auto;margin-top:2px;order:2}
.thumb{width:56px;height:56px;flex:0 0 56px;object-fit:cover;border-radius:10px;
  border:1px solid var(--line);background:#0b110e}
.post-title{flex:1;min-width:0;font-size:var(--fs-2);font-weight:700;color:var(--ink);
  text-decoration:none;line-height:1.5}
.post-title:hover{color:var(--accent)}
.post .meta{margin:0 0 6px;padding-inline-start:0}
.post-body{margin:0 0 10px;font-size:var(--fs-2);line-height:1.6;color:var(--ink-2);
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.post-error{margin:0 0 8px;font-size:var(--fs-1);color:var(--bad)}
.post-actions{display:grid;grid-template-columns:repeat(auto-fit,minmax(86px,1fr));
  gap:8px;margin-top:2px}
.post-actions form{display:flex;flex-direction:column;gap:6px;margin:0;min-width:0}
.post-schedule{display:flex;flex-direction:row;gap:8px;align-items:center;margin:0 0 8px}
.post-schedule input[type=datetime-local]{flex:1;min-width:0;font-size:12px;min-height:38px;
  padding:4px 8px;margin:0}
.post-schedule input[type=datetime-local]{width:auto}
.post-schedule button{flex:0 0 auto;width:auto;min-height:38px;padding-inline:14px;font-size:12.5px}
.post-actions button{width:100%;font-size:12px;padding-inline:4px;min-height:38px;white-space:nowrap}
/* ---- buttons ---------------------------------------------------------- */
button.ghost,a.ghost{background:transparent;border:1px solid var(--line);color:var(--ink)}
button.ghost:hover,a.ghost:hover{background:var(--surface-2);border-color:var(--accent)}
button.subtle,a.subtle{background:transparent;border:1px solid var(--line);color:var(--ink-2);font-weight:500}
button.subtle:hover{color:var(--ink);border-color:var(--ink-2)}
button.subtle.danger{color:#c98b8b;border-color:#4a2f2f}
button.subtle.danger:hover{color:#e8a0a0;border-color:#7a4444}
/* ---- media preview ---------------------------------------------------- */
.media{display:block;width:100%;max-height:360px;height:auto;object-fit:contain;
  border-radius:var(--r-2);border:1px solid var(--line);background:#0b110e;margin:0 0 12px}
.media:not([width]){aspect-ratio:4 / 3}
.media-audio{width:100%;margin:0 0 12px}
/* ---- editor (post detail) -------------------------------------------- */
.notice{border-color:var(--accent);background:rgba(197,160,89,.08);margin-bottom:10px}
.notice b{color:var(--accent);font-size:var(--fs-2)}
.editor label{display:block;margin:0 0 10px}
.editor input,.editor textarea{width:100%;margin:0}
.editor textarea{min-height:140px;line-height:1.6}
.editor > button,.editor button[type=submit]{width:100%}
/* ---- pagination ------------------------------------------------------- */
.pager{display:flex;align-items:center;justify-content:center;gap:6px;flex-wrap:wrap;
  margin:18px 0 6px}
.pager .pg{min-width:38px;height:38px;display:inline-flex;align-items:center;justify-content:center;
  border:1px solid var(--line);border-radius:11px;color:var(--ink-2);text-decoration:none;
  font-size:14px;font-variant-numeric:tabular-nums;background:var(--surface-1)}
.pager a.pg,.pager a.pg:link,.pager a.pg:visited{color:var(--ink-2);text-decoration:none}
.pager span.pg.on{border-color:var(--accent);color:var(--accent);background:rgba(197,160,89,.14);font-weight:700}
.pager a.pg:hover{border-color:var(--accent);color:var(--ink)}
.pager .pg.on{background:rgba(197,160,89,.14);border-color:var(--accent);color:var(--accent);font-weight:700}
.pager .pg.nav{font-size:20px;line-height:1}
.pager .pg.off{opacity:.35}
.pager .pg.gap{border:none;background:transparent;min-width:20px;color:var(--ink-2)}
.pager-info{text-align:center;margin:0 0 var(--sp-2)}
/* ---- micro-interactions ----------------------------------------------- */
.card,header.top nav a,.stat,button{transition:border-color .15s ease,transform .15s ease,opacity .15s ease}
.card:active{transform:scale(.997)}
button[disabled]{opacity:.6}
"""


def esc(value) -> str:
    return html.escape(str(value if value is not None else ""))


TZ_OFFSET = 3  # hours; app.py sets this from config at startup


def fmt_ts(ts) -> str:
    if not ts:
        return "—"
    local = dt.datetime.utcfromtimestamp(int(ts)) + dt.timedelta(hours=TZ_OFFSET)
    return local.strftime("%Y-%m-%d %H:%M")


def write_stylesheet(directory: str) -> str:
    """Publish the CSS as a cacheable static file (and its .gz twin)."""
    import gzip
    import os

    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "app.css")
    data = CSS.encode("utf-8")
    current = b""
    if os.path.exists(path):
        with open(path, "rb") as fh:
            current = fh.read()
    if current != data:
        with open(path, "wb") as fh:
            fh.write(data)
        with open(path + ".gz", "wb") as fh:
            fh.write(gzip.compress(data, 9))
    return path


_UNREAD = 0
_CSRF = ""
_FLASH = threading.local()


def set_csrf(token: str) -> None:
    global _CSRF
    _CSRF = token


def csrf_field() -> str:
    return f'<input type="hidden" name="csrf" value="{esc(_CSRF)}">' if _CSRF else ""
_JS_VERSION: str | None = None


def css_version() -> str:
    return hashlib.sha1(CSS.encode("utf-8")).hexdigest()[:8]


def js_version() -> str:
    global _JS_VERSION
    if _JS_VERSION is None:
        try:
            with open(os.path.join(os.path.dirname(__file__), "static", "app.js"), "rb") as fh:
                _JS_VERSION = hashlib.sha1(fh.read()).hexdigest()[:8]
        except OSError:
            _JS_VERSION = "0"
    return _JS_VERSION


def set_flash(message: str) -> None:
    _FLASH.msg = message


def flash_text() -> str:
    return getattr(_FLASH, "msg", "")


_HEADER = threading.local()


def set_header_action(markup: str) -> None:
    _HEADER.action = markup


def header_action() -> str:
    return getattr(_HEADER, "action", "")


def set_unread(count: int) -> None:
    global _UNREAD
    _UNREAD = max(0, int(count or 0))


def page(title: str, body: str, active: str = "") -> bytes:
    icons = {
        "today": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 11h18"/></svg>',
        "content": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/><path d="M10 13h6M10 17h6"/></svg>',
        "contacts": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="12" cy="8" r="3.2"/><path d="M5 20c1.5-3.5 4-5 7-5s5.5 1.5 7 5"/></svg>',
        "deals": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.4"/><path d="M12 4v3M12 17v3M4 12h3M17 12h3"/></svg>',
        "channel": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 10v4a2 2 0 0 0 2 2h2l6 4V4L8 8H6a2 2 0 0 0-2 2z"/><path d="M18 9a4 4 0 0 1 0 6"/></svg>',
    }
    nav = [
        ("/ui", "اليوم", "today"),
        ("/ui/content", "المحتوى", "content"),
        ("/ui/contacts", "العملاء", "contacts"),
        ("/ui/deals", "الفرص", "deals"),
        ("/ui/channel", "القناة", "channel"),
    ]
    links = "".join(
        f'<a href="{href}" class="{"on" if key == active else ""}"'
        f'{" aria-current=\"page\"" if key == active else ""}>'
        f'{icons.get(key, "")}<span>{label}</span></a>'
        for href, label, key in nav
    )
    bell = (f'<a class="bell{" hot" if _UNREAD else ""}" href="/ui/notifications" '
            f'aria-label="🔔 الإشعارات {_UNREAD if _UNREAD else ""}">🔔'
            f'{_UNREAD if _UNREAD else ""}</a>')
    flash = flash_text()
    head_act = header_action()
    doc = f"""<!doctype html>
<html lang="ar" dir="rtl" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{esc(title)} · CRM</title>
<meta name="theme-color" content="#0f1512">
<meta name="description" content="إدارة محتوى قناة واتساب والعملاء والفرص من الجوال: مسودة → معتمد ومجدول → منشور، مع قياسات القناة.">
<link rel="manifest" href="/ui/manifest.webmanifest">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%230f1512'/%3E%3Ccircle cx='16' cy='16' r='7' fill='none' stroke='%23c5a059' stroke-width='2.5'/%3E%3C/svg%3E">
<link rel="stylesheet" href="/static/pico.min.css">
<link rel="stylesheet" href="/static/app.css?v={css_version()}"></head>
<body dir="rtl">
<div class="ptr" id="ptr" aria-hidden="true">↻</div>
<div class="toast" id="toast" role="status" aria-live="polite" data-msg="{esc(flash)}"{" hidden" if not flash else ""}>
  <span aria-hidden="true">✓</span><span>{esc(flash)}</span></div>
<div class="skel" id="skel" hidden aria-hidden="true">
  <div class="bar" style="width:45%"></div><div class="card-s"></div><div class="card-s"></div><div class="card-s"></div>
  <div class="bar" style="width:65%"></div><div class="bar" style="width:35%"></div>
</div>
<header class="top"><span class="brand">CRM · قناة واتساب</span>{head_act}<a class="bell" href="/ui/settings" aria-label="الإعدادات">⚙</a>{bell}<nav>{links}</nav></header>
<main class="container">{body}</main>
<script src="/static/app.js?v={js_version()}" defer></script></body></html>"""
    if _CSRF:
        doc = re.sub(r'<form method="post"([^>]*)>',
                     lambda m: f'<form method="post"{m.group(1)}>{csrf_field()}', doc)
    return doc.encode("utf-8")


def badge(status: str) -> str:
    return f'<span class="badge {esc(status)}">{esc(STAGES_AR.get(status, status))}</span>'


# ------------------------------------------------------------------ dashboard
def reports_block(reports: dict | None) -> str:
    """The board's reporting half: every feature that produces numbers gets a section here."""
    if not reports:
        return ""
    insights = reports.get("insights") or {}
    total = insights.get("total") or {}
    posts = int(insights.get("posts") or 0)
    views = int(total.get("views") or 0)
    reactions = int(total.get("reactions") or 0)
    avg_views = round(views / posts, 1) if posts else 0
    engagement = round((reactions / views) * 100, 2) if views else 0
    growth = reports.get("growth") or {}
    delta = growth.get("subscribers_delta")
    delta_txt = f"{delta:+d}" if isinstance(delta, int) else "—"

    times = "".join(
        f'<span class="chip">{esc(slot.get("weekday"))} {int(slot.get("hour") or 0):02d}:00'
        f' · {esc(slot.get("avg_views"))} ({esc(slot.get("posts"))})</span>'
        for slot in (reports.get("times") or [])[:3]) or '<span class="muted">لا بيانات كافية بعد</span>'

    gaps = "".join(
        f'<div class="row"><span>{esc(gap.get("term"))}</span>'
        f'<span class="muted">{esc(gap.get("avg_views"))} مشاهدة · {esc(gap.get("posts"))} منشور</span></div>'
        for gap in (reports.get("gaps") or [])[:3]) or '<p class="muted">لا فجوات واضحة في هذه المدة.</p>'

    angles = "".join(
        f'<a class="card" href="/ui/radar"><div class="stack"><b>{esc(a.get("title") or "")[:80]}</b>'
        f'<span class="muted">{esc(a.get("angle") or a.get("source") or "")[:90]}</span></div></a>'
        for a in (reports.get("angles") or [])[:3]) or '<p class="muted">لا زوايا جديدة — اضغط «امسح الرادار».</p>'

    ops = reports.get("ops") or {}
    customers = reports.get("customers") or {}
    return f"""
<h2>مؤشرات الأداء <span class="muted">آخر 30 يومًا</span></h2>
<div class="grid">
  <div class="stat"><b>{avg_views}</b><span>متوسط المشاهدات</span></div>
  <div class="stat"><b>{engagement}%</b><span>معدل التفاعل</span></div>
  <div class="stat"><b>{esc(insights.get("cadence_per_week", 0))}</b><span>منشور/أسبوع</span></div>
  <div class="stat"><b>{delta_txt}</b><span>نمو المشتركين</span></div>
</div>
<h2>العملاء <span class="badge draft">{esc(customers.get("unread_messages", 0))} غير مقروء</span></h2>
<div class="grid">
  <div class="stat"><b>{esc(customers.get("new_contacts", 0))}</b><span>عملاء جدد</span></div>
  <div class="stat"><b>{esc(customers.get("unread_contacts", 0))}</b><span>ينتظرون ردًا</span></div>
  <div class="stat"><b>{esc(_fmt_seconds(customers.get("avg_response_seconds")))}</b><span>متوسط أول رد</span></div>
  <div class="stat"><b>{esc(customers.get("deals_won", 0))}</b><span>فرص فازت</span></div>
</div>
<div class="row" style="justify-content:flex-start;gap:10px">
  <a class="chip" href="/ui/inbox">صندوق الوارد</a>
  <a class="chip" href="/ui/contacts">كل العملاء</a>
</div>
<h2>أفضل أوقات النشر</h2>
<div class="card">{times}</div>
<h2>فجوات المحتوى — أين الفرصة</h2>
<div class="card">{gaps}</div>
<h2>زوايا الرادار <span class="badge draft">{esc(reports.get("angle_count", 0))}</span></h2>
{angles}
<div class="row" style="justify-content:flex-end;gap:6px">
  <a class="chip" href="/ui/radar">كل الزوايا</a>
</div>
<h2>الجودة والتشغيل</h2>
<div class="grid">
  <div class="stat"><b>{esc(ops.get("failed", 0))}</b><span>إخفاقات 24 ساعة</span></div>
  <div class="stat"><b>{esc(ops.get("drafts", 0))}</b><span>مسودات</span></div>
  <div class="stat"><b>{esc(ops.get("backup", "—"))}</b><span>آخر نسخة</span></div>
  <div class="stat"><b>{esc(ops.get("heartbeat", "—"))}</b><span>آخر نبضة</span></div>
</div>
"""


def capabilities_page(data: dict) -> bytes:
    skills = data.get("skills") or {}
    mcp = data.get("mcp") or {}
    cron = data.get("cron") or []
    guards = data.get("guards") or []
    runs = data.get("runs") or []
    cost = data.get("cost") or {}

    models = data.get("models") or {}
    health = models.get("health") or {}
    if health:
        model_health = (f"الفحص الأخير: {'سليم' if health.get('healthy') else 'متعطل'} · "
                        f"النشط {health.get('active') or '—'} · السبب {health.get('reason') or '—'}")
    else:
        model_health = "لم يُفحص بعد — يفحص كل ٣٠ دقيقة بلا توكنات."
    model_rows = "".join(
        f'<div class="row"><span>{esc(item.get("name") or "")}</span>'
        f'<span class="muted">{esc(item.get("model") or "")}</span>'
        f'<span class="badge {"scheduled" if item.get("name") == models.get("current") else "draft"}">'
        f'{"الحالي" if item.get("name") == models.get("current") else "بديل"}</span></div>'
        for item in (models.get("list") or [])) or '<p class="muted">لا نماذج.</p>'
    skill_chips = "".join(f'<span class="chip">{esc(name)}</span>'
                          for name in (skills.get("names") or [])) or '<span class="muted">—</span>'
    mcp_rows = "".join(
        f'<div class="row"><span>{esc(name)}</span>'
        f'<span class="muted">{esc(cfg.get("url") or "")}</span>'
        f'<span class="badge {"scheduled" if cfg.get("enabled") else "failed"}">'
        f'{"مفعّل" if cfg.get("enabled") else "متوقف"}</span></div>'
        for name, cfg in mcp.items()) or '<p class="muted">لا سيرفرات.</p>'
    cron_rows = "".join(
        f'<div class="row"><span>{esc(job.get("name") or "")}</span>'
        f'<code dir="ltr">{esc(job.get("schedule") or "")}</code></div>'
        for job in cron) or '<p class="muted">لا مهام مجدولة.</p>'
    run_rows = "".join(
        f'<div class="row"><span>{esc(row.get("mode") or "")}</span>'
        f'<span class="muted">{esc((row.get("idea") or "")[:60])}</span>'
        f'<span class="muted">{fmt_ts(row.get("at"))}</span></div>'
        for row in runs) or '<p class="muted">لا تشغيلات بعد.</p>'
    guard_rows = "".join(f"<li>{esc(item)}</li>" for item in guards)
    body = f"""
<h1>القدرات</h1>
<p class="muted">ما يستطيع الوكيل استخدامه الآن — ومعه بوابات المنع.</p>
<div class="grid">
  <div class="stat"><b>{esc(skills.get("count", 0))}</b><span>مهارة</span></div>
  <div class="stat"><b>{esc((data.get("tools") or {}).get("count", 0))}</b><span>أداة MCP</span></div>
  <div class="stat"><b>{esc(len(mcp))}</b><span>سيرفر</span></div>
  <div class="stat"><b>{esc(len(cron))}</b><span>مهمة مجدولة</span></div>
</div>
<h2>المهارات</h2><div class="card">{skill_chips}</div>
<h2>النماذج</h2><div class="card">{model_rows}
<p class="muted">{model_health}</p></div>
<h2>سيرفرات MCP</h2><div class="card">{mcp_rows}</div>
<h2>المهام المجدولة</h2><div class="card">{cron_rows}</div>
<h2>بوابات المنع</h2><div class="card"><ul>{guard_rows}</ul></div>
<h2>آخر تشغيلات التنسيق</h2><div class="card">{run_rows}</div>
<h2>سقوف التكلفة</h2>
<div class="card"><span class="muted">ذكاء يوميًا {esc(cost.get("ai_daily_limit"))} ·
وسائط {esc(cost.get("media_cap_mb"))}MB · نسخ {esc(cost.get("backup_cap_mb"))}MB</span></div>
"""
    return page("القدرات", body, "channel")


def radar_page(angles: list[dict], last_scan: str = "", notice: str = "") -> bytes:
    cards = "".join(
        f'<div class="card"><div class="stack"><b>{esc(a.get("title") or "")}</b>'
        f'<span class="muted">{esc(a.get("angle") or "بلا زاوية مقترحة")}</span>'
        f'<span class="muted">{esc(a.get("source") or "")} · جِدّة {esc(a.get("novelty"))}'
        f' · {fmt_ts(a.get("created_at"))}</span></div>'
        f'<div class="row" style="gap:6px;margin-top:8px">'
        f'<form method="post" action="/ui/radar/use"><input type="hidden" name="id" value="{esc(a["id"])}">'
        f'<button>مسودة</button></form>'
        f'<a class="chip" href="{esc(a.get("url") or "#")}" target="_blank" rel="noopener">المصدر</a>'
        f'<form method="post" action="/ui/radar/dismiss"><input type="hidden" name="id" value="{esc(a["id"])}">'
        f'<button class="ghost">تجاهل</button></form></div></div>'
        for a in angles)
    body = f"""
<h1>زوايا الرادار</h1>
<p class="muted">قُرئت من مصادر مجانية، وقُيّمت مقابل أرشيفك — الزاوية الجديدة هي ما لم تقله بعد.
{esc(last_scan)}</p>
<form method="post" action="/ui/radar/scan" class="row" style="gap:8px;margin:10px 0">
  <button>امسح الرادار الآن</button>
  <span class="muted">مسح واحد = استدعاء ذكاء واحد (من سقف 40 يوميًا)</span>
</form>
{cards or '<p class="muted">لا زوايا جديدة. امسح الرادار أو وسّع المصادر.</p>'}
"""
    return page("الزوايا", body, "channel")


def dashboard(stats: dict, scheduled: list[dict], followups: list[dict],
              unread: int, metrics: dict, plan: dict | None = None,
              reports: dict | None = None) -> bytes:
    def stat(k, v) -> str:
        zero = " zero" if str(v) in ("0", "") else ""
        return f'<div class="stat{zero}"><b>{esc(v)}</b><span>{esc(k)}</span></div>'

    cards = "".join(
        stat(k, v)
        for k, v in [
            ("منشور", stats.get("published", 0)),
            ("مجدول", stats.get("scheduled", 0)),
            ("عملاء", stats.get("contacts", 0)),
            ("فرص", stats.get("deals", 0)),
        ]
    )
    sched_rows = "".join(
        f'<div class="card"><div class="row"><div class="stack">'
        f'<b>{esc(p["title"] or (p["body"] or "")[:60])}</b>'
        f'<span class="muted">🕒 {fmt_ts(p["scheduled_at"])}</span></div>'
        f'{badge(p["status"])}</div></div>'
        for p in scheduled
    ) or '<p class="muted">لا شيء مجدول.</p>'
    follow_rows = "".join(
        f'<div class="card"><div class="row"><div class="stack">'
        f'<b>{esc(f["body"] or "متابعة")}</b>'
        f'<span class="muted">{esc(f.get("contact_name") or f.get("contact_phone") or "")} · {fmt_ts(f["due_at"])}</span>'
        f'</div><form method="post" action="/ui/followup/done">'
        f'<input type="hidden" name="id" value="{esc(f["id"])}">'
        f'<button class="ghost">تم</button></form></div></div>'
        for f in followups
    ) or '<p class="muted">لا متابعات مستحقة.</p>'
    total = metrics.get("total", {})
    plan_card = ""
    if plan:
        count = len(plan.get("items") or [])
        state = "معتمدة" if plan.get("status") == "approved" else "مقترحة"
        plan_card = (
            f'<a class="card plan-card" href="/ui/plan">'
            f'<div class="row"><div class="stack"><b>خطة الأسبوع {esc(plan["week_start"])}</b>'
            f'<span class="muted">{count} عناصر · {state}</span></div>'
            f'<span class="badge {"scheduled" if plan.get("status") == "approved" else "draft"}">{state}</span>'
            f'</div></a>')
    body = f"""
<h1>لوحة القيادة</h1>
<div class="grid">{cards}</div>
{plan_card}
<h2>أرقام القناة — {esc(total.get("posts", 0))} منشورًا</h2>
<div class="grid">
  {stat("مشاهدات", total.get("views", 0))}
  {stat("تفاعل", total.get("reactions", 0))}
  {stat("رسائل غير مقروءة", unread)}
</div>
<details class="panel"{' open' if scheduled else ''}>
  <summary>مجدول <span class="badge scheduled">{len(scheduled)}</span></summary>
  <div class="body">{sched_rows}</div>
</details>
<details class="panel"{' open' if followups else ''}>
  <summary>متابعات مستحقة <span class="badge review">{len(followups)}</span></summary>
  <div class="body">{follow_rows}</div>
</details>
{reports_block(reports)}
"""
    return page("اليوم", body, "today")


# -------------------------------------------------------------------- content
def content_page(posts: list[dict], status: str = "", error: str = "",
                 page_no: int = 1, pages: int = 1) -> bytes:
    set_header_action('<a class="head-act" href="#newContent" data-composer '
                      'aria-label="محتوى جديد" aria-controls="newContent">+</a>')
    query = f"status={status}&" if status else ""
    chip_items = [("", "الكل")] + [(k, v) for k, v in STAGES_AR.items() if k != "publishing"]
    filters = "".join(
        f'<a href="/ui/content{"?status=" + key if key else ""}" class="{"on" if status == key else ""}"'
        f'{" aria-current=\"true\"" if status == key else ""}>{esc(label)}</a>'
        for key, label in chip_items
    )
    errors = {
        "poll_options": "الاستبيان يحتاج سؤالًا وخيارين على الأقل (سطر لكل خيار).",
        "link": "أدخل رابطًا يبدأ بـ http:// أو https://",
        "media_required": "اختر ملفًا للنوع المحدد.",
        "media_too_big": "الملف أكبر من 20 ميغابايت.",
        "media_type": "نوع الملف غير مدعوم لهذا النوع (صور: jpg/png/webp · فيديو: mp4/mov · صوت: mp3/ogg · ملفات: pdf/office/zip).",
    }
    banner = ""
    if error:
        banner = (f'<div class="card" style="border-color:var(--bad)">'
                  f'<b style="color:var(--bad)">تعذّر الإنشاء</b>'
                  f'<p class="muted">{esc(errors.get(error, error))}</p></div>')

    rows = []
    for p in posts:
        pid = esc(p["id"])
        when = fmt_ts(p.get("scheduled_at") or p.get("published_at"))
        kind = p.get("media_type") or "text"
        st = p["status"]
        text = (p.get("body") or "").strip()
        actions = []
        schedule_html = ""
        if st == "draft":
            schedule_html = (
                f'<form method="post" action="/ui/content/schedule" class="post-schedule">'
                f'<input type="hidden" name="id" value="{pid}">'
                f'<input type="datetime-local" name="at" required aria-label="موعد النشر">'
                f'<button class="ghost">جدولة</button></form>')
        if st in ("draft", "scheduled"):
            actions.append(
                f'<form method="post" action="/ui/content/publish" '
                f"onsubmit=\"return confirm('النشر إلى القناة لا يمكن التراجع عنه. أرسِل الآن؟')\">"
                f'<input type="hidden" name="id" value="{pid}">'
                f'<button aria-label="نشر الآن">نشر</button></form>')
        if st == "scheduled":
            actions.append(
                f'<form method="post" action="/ui/content/status">'
                f'<input type="hidden" name="id" value="{pid}">'
                f'<input type="hidden" name="status" value="draft">'
                f'<button class="ghost" aria-label="إرجاع إلى مسودة">لمسودة</button></form>')
        if st in ("draft", "scheduled", "publishing"):
            actions.append(
                f'<form method="post" action="/ui/content/cancel" '
                f'data-confirm="إلغاء هذا العنصر؟ سيبقى في الأرشيف بحالة ملغى.">'
                f'<input type="hidden" name="id" value="{pid}">'
                f'<button class="subtle">إلغاء</button></form>')
        if st == "failed":
            actions.append(
                f'<form method="post" action="/ui/content/restore">'
                f'<input type="hidden" name="id" value="{pid}">'
                f'<button class="ghost">استعادة كمسودة</button></form>')
        if st in ("draft", "failed"):
            actions.append(
                f'<form method="post" action="/ui/content/delete" '
                f'data-confirm="حذف نهائي؟ لا يمكن التراجع.">'
                f'<input type="hidden" name="id" value="{pid}">'
                f'<button class="subtle danger">حذف</button></form>')
        thumb = ""
        if kind == "image" and p.get("media_path"):
            thumb = (f'<img class="thumb" src="/ui/media/{os.path.basename(p["media_path"])}" alt="" '
                     f'width="56" height="56" loading="lazy" decoding="async">')
        actions_html = ("" if not actions
                        else '<div class="post-actions">' + "".join(actions) + "</div>")
        rows.append(f"""
<article class="card post">
  <div class="post-head">
    {thumb}
    <a class="post-title" href="/ui/post/{pid}">{esc(p["title"] or text[:70] or "بدون عنوان")}</a>
    {badge(st)}
  </div>
  <p class="muted meta">{esc(TYPE_AR.get(kind, kind))} · {'🕒 يُنشر ' if st == 'scheduled' else ''}{when}</p>
  {"" if not text else f'<p class="post-body">{esc(text[:160])}</p>'}
  {schedule_html}
  {"" if not p.get("last_error") else f'<p class="post-error">{esc(p["last_error"])}</p>'}
  {actions_html}
</article>""")

    def page_link(n: int) -> str:
        if n == page_no:
            return f'<span class="pg on" aria-current="page">{n}</span>'
        return f'<a class="pg" href="/ui/content?{query}page={n}">{n}</a>'

    pager = ""
    if pages > 1:
        nums, last = [], 0
        for n in sorted({1, pages, *range(max(1, page_no - 2), min(pages, page_no + 2) + 1)}):
            if n - last > 1:
                nums.append('<span class="pg gap">…</span>')
            nums.append(page_link(n))
            last = n
        prev_a = (f'<a class="pg nav" href="/ui/content?{query}page={page_no - 1}" aria-label="الصفحة السابقة">›</a>'
                  if page_no > 1 else '<span class="pg nav off" aria-hidden="true">›</span>')
        next_a = (f'<a class="pg nav" href="/ui/content?{query}page={page_no + 1}" aria-label="الصفحة التالية">‹</a>'
                  if page_no < pages else '<span class="pg nav off" aria-hidden="true">‹</span>')
        pager = (f'<p class="muted pager-info">صفحة {page_no} من {pages}</p>'
                 f'<nav class="pager" aria-label="ترقيم الصفحات">{prev_a}{"".join(nums)}{next_a}</nav>')

    empty_state = ('<div class="empty"><b>لا محتوى بعد</b>'
                   '<p>ابدأ بأول فكرة أو مسودة، وسيظهر هنا.</p>'
                   '<a role="button" href="#newContent" data-composer>إنشاء محتوى</a></div>')
    body = f"""
<h1>المحتوى</h1>
<div class="row" style="justify-content:flex-end"><a class="chip" href="/ui/search">بحث في المحتوى</a></div>
{banner}
<div class="chips" role="navigation" aria-label="تصفية حسب الحالة">{filters}</div>
<details class="panel" id="newContent">
<summary>محتوى جديد</summary>
<div class="body">
<form method="post" action="/ui/content/new" enctype="multipart/form-data" class="composer">
  <label>النوع
    <select name="type" id="ctype">
      <option value="text">نص</option>
      <option value="image">صورة</option>
      <option value="video">فيديو</option>
      <option value="audio">صوت</option>
      <option value="file">ملف</option>
      <option value="link">رابط</option>
      <option value="poll">استبيان (غير مدعوم في القنوات)</option>
    </select>
  </label>
  <label>عنوان <input name="title" placeholder="عنوان مختصر"></label>
  <label>النص <textarea name="body" placeholder="نص المنشور"></textarea></label>
  <p class="muted" style="margin:-4px 0 8px">{WA_FORMAT_HINT}</p>
  <label id="mediaRow" hidden>الملف <input type="file" name="media" accept="image/*,video/*,audio/*,application/pdf"></label>
  <label id="linkRow" hidden>الرابط <input name="url" inputmode="url" placeholder="https://..."></label>
  <label id="pollRow" hidden>خيارات الاستبيان <textarea name="options" placeholder="سطر لكل خيار"></textarea></label>
  <label>موعد النشر (اختياري) <input type="datetime-local" name="at"></label>
  <button>إنشاء</button>
</form>
</div>
</details>
<p class="muted">النشر النهائي قرار بشري: «نشر الآن» أو «جدولة». الاستبيانات لا تدعمها قنوات واتساب (خطأ 479) وتُرسل في المحادثات فقط.</p>
<h2>العناصر <span class="muted">— صفحة {page_no}</span></h2>
{''.join(rows) or empty_state}
{pager}
"""
    return page("المحتوى", body, "content")

PLAN_KIND_AR = {"text": "نص", "image": "صورة", "video": "فيديو", "audio": "صوت",
                "file": "ملف", "link": "رابط"}
PLAN_GOAL_AR = {"awareness": "وعي", "engagement": "تفاعل", "conversion": "تحويل"}


def plan_page(plan: dict | None, notice: str = "", draft_ids: set | None = None) -> bytes:
    if not plan:
        body = ("<h1>خطة الأسبوع</h1>"
                '<p class="muted">لا خطة بعد — اطلب من الوكيل «خطة الأسبوع القادم».</p>')
        return page("الخطة", body, "today")
    rows = []
    for item in plan.get("items") or []:
        post = item.get("post_id")
        if post:
            link = f'<a class="muted" href="/ui/post/{esc(post)}">فتح المسودة ←</a>'
            waiting = draft_ids is None or post in draft_ids
            if waiting and item.get("kind") in ("image", "video", "audio", "file"):
                link += '<span class="muted"> · بانتظار الوسائط</span>'
        else:
            link = '<span class="muted">لم تُنشأ بعد</span>'
        slot = fmt_ts(item.get("slot_at")) if item.get("slot_at") else "بلا وقت"
        rows.append(
            f'<div class="card plan-item"><div class="row"><div class="stack" style="flex:1">'
            f'<b>{esc(item.get("title") or "بدون عنوان")}</b>'
            f'<span class="muted">{esc(PLAN_KIND_AR.get(item.get("kind"), item.get("kind")))}'
            f' · {esc(slot)}'
            f'{" · " + esc(PLAN_GOAL_AR.get(item.get("goal"), item.get("goal"))) if item.get("goal") else ""}</span>'
            f'</div>{link}</div></div>')
    state = "معتمدة" if plan.get("status") == "approved" else "مقترحة — بانتظار اعتمادك"
    approve = ""
    if plan.get("status") != "approved":
        approve = (f'<form method="post" action="/ui/plan/approve" '
                   f'data-confirm="اعتماد الخطة ينشئ مسودات مجدولة لكل عنصر. متابعة؟">'
                   f'<input type="hidden" name="id" value="{esc(plan["id"])}">'
                   f'<button>اعتماد الخطة وإنشاء المسودات</button></form>')
    body = f"""
<h1>خطة الأسبوع {esc(plan["week_start"])}</h1>
<p class="muted">{esc(state)}{" · " + esc(plan.get("notes")) if plan.get("notes") else ""}</p>
{approve}
{''.join(rows) or '<p class="muted">لا عناصر.</p>'}
"""
    return page("الخطة", body, "today")


def _contact_badges(contact: dict) -> str:
    stage = CONTACT_STAGES_AR.get(contact.get("stage") or "", contact.get("stage") or "")
    intent = contact.get("intent") or "غير مصنّف"
    priority = int(contact.get("priority") or 0)
    bits = [f'<span class="badge">{esc(stage)}</span>',
            f'<span class="badge">{esc(intent)}</span>']
    if priority:
        bits.append(f'<span class="badge">{esc(PRIORITY_AR.get(priority, priority))}</span>')
    return "".join(bits)


def _fmt_seconds(seconds) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} ث"
    if seconds < 3600:
        return f"{seconds // 60} د"
    return f"{seconds // 3600} س"


def _local_input(ts) -> str:
    if not ts:
        return ""
    local = dt.datetime.utcfromtimestamp(int(ts)) + dt.timedelta(hours=TZ_OFFSET)
    return local.strftime("%Y-%m-%dT%H:%M")


def contacts_page(contacts: list[dict], stats: dict | None = None, q: str = "",
                  intent: str = "", stage: str = "", unread: bool = False) -> bytes:
    stats = stats or {}
    rows = "".join(f"""
<a class="card" href="/ui/contact/{esc(c['id'])}">
  <div class="row">
    <div class="stack"><b>{esc(c["name"] or c["phone"])}</b>
      <span class="muted">{esc(c["phone"])} · {esc(c.get("org") or "—")}</span>
      <span class="muted">{(esc(c.get("last_message") or "")[:90])}</span>
    </div>
    <div class="stack" style="align-items:flex-end">
      {_contact_badges(c)}
      {f'<span class="badge">{esc(c["unread"])} غير مقروء</span>' if c.get("unread") else ""}
      <span class="muted">{fmt_ts(c.get("last_message_at") or c.get("last_inbound"))}</span>
    </div>
  </div>
</a>""" for c in contacts) or '<p class="muted">لا عملاء بعد.</p>'
    stage_options = "".join(
        f'<option value="{esc(k)}"{" selected" if k == stage else ""}>{esc(v)}</option>'
        for k, v in CONTACT_STAGES_AR.items())
    intent_options = "".join(
        f'<option value="{esc(k)}"{" selected" if k == intent else ""}>{esc(v)}</option>'
        for k, v in INTENT_AR.items())
    body = f"""
<h1>العملاء</h1>
<div class="grid">
  <div class="stat"><b>{esc(stats.get("total_contacts", len(contacts)))}</b><span>إجمالي العملاء</span></div>
  <div class="stat"><b>{esc(stats.get("unread_messages", 0))}</b><span>رسائل غير مقروءة</span></div>
  <div class="stat"><b>{esc(stats.get("new_contacts", 0))}</b><span>جدد 30 يومًا</span></div>
  <div class="stat"><b>{esc(_fmt_seconds(stats.get("avg_response_seconds")))}</b><span>متوسط أول رد</span></div>
</div>
<div class="row" style="gap:6px;flex-wrap:wrap;justify-content:flex-start">
  <a class="chip" href="/ui/inbox">📥 صندوق الوارد {f"({stats.get('unread_messages')})" if stats.get("unread_messages") else ""}</a>
  <a class="chip" href="/ui/contacts?unread=1">غير المقروء فقط</a>
  <a class="chip" href="/ui/contacts">الكل</a>
</div>
<form method="get" action="/ui/contacts" class="card editor">
  <input name="q" value="{esc(q)}" placeholder="بحث بالاسم/الجوال/الجهة/الوسم">
  <div class="row" style="gap:6px;justify-content:flex-start;flex-wrap:wrap">
    <select name="stage"><option value="">كل المراحل</option>{stage_options}</select>
    <select name="intent"><option value="">كل التصنيفات</option>{intent_options}</select>
    <label class="row" style="gap:4px"><input type="checkbox" name="unread" value="1"{" checked" if unread else ""}> غير مقروء</label>
    <button>تصفية</button>
  </div>
</form>
<details class="card"><summary>إضافة عميل يدويًا</summary>
<form method="post" action="/ui/contacts/new">
  <input name="phone" placeholder="+9665..." required>
  <input name="name" placeholder="الاسم">
  <input name="org" placeholder="الجهة">
  <button>إضافة</button>
</form></details>
{rows}
"""
    return page("العملاء", body, "contacts")


def inbox_page(items: list[dict], stats: dict | None = None) -> bytes:
    stats = stats or {}
    rows = "".join(f"""
<div class="card editor">
  <div class="row"><div class="stack">
    <b><a href="/ui/contact/{esc(m['contact_id'] or '')}">{esc(m.get("contact_name") or m.get("phone") or "—")}</a></b>
    <span class="muted">{esc(m.get("phone") or "")} · {fmt_ts(m.get("at"))}</span>
    <p>{esc(m.get("body") or "").replace(chr(10), "<br>")}</p>
  </div></div>
  <form method="post" action="/ui/inbox/reply">
    <input type="hidden" name="contact_id" value="{esc(m['contact_id'] or '')}">
    <input type="hidden" name="message_id" value="{esc(m['id'])}">
    <textarea name="body" rows="2" maxlength="1024" placeholder="اكتب الرد…" required></textarea>
    <button>إرسال الرد</button>
  </form>
  <form method="post" action="/ui/inbox/read">
    <input type="hidden" name="message_id" value="{esc(m['id'])}">
    <button class="ghost">تعليم كمقروء</button>
  </form>
</div>""" for m in items) or '<p class="muted">لا رسائل غير مقروءة.</p>'
    body = f"""
<h1>صندوق الوارد</h1>
<div class="grid">
  <div class="stat"><b>{esc(stats.get("unread_messages", len(items)))}</b><span>غير مقروء</span></div>
  <div class="stat"><b>{esc(stats.get("unread_contacts", 0))}</b><span>عملاء ينتظرون</span></div>
  <div class="stat"><b>{fmt_ts(stats.get("oldest_unread_at"))}</b><span>أقدم رسالة</span></div>
</div>
<div class="row" style="justify-content:flex-start">
  <form method="post" action="/ui/inbox/read"><button class="ghost">تعليم الكل كمقروء</button></form>
</div>
{rows}
"""
    return page("صندوق الوارد", body, "contacts")


def contact_page(detail: dict) -> bytes:
    c = detail["contact"]
    messages = detail.get("messages") or []
    deals = detail.get("deals") or []
    unread = sum(1 for m in messages if m.get("direction") == "in" and not m.get("read"))
    timeline = "".join(f"""
<div class="card">
  <div class="row"><span class="badge">{'وارد' if m.get("direction") == 'in' else 'صادر'}</span>
    <span class="muted">{fmt_ts(m.get("at"))}</span></div>
  <p>{esc(m.get("body") or "").replace(chr(10), "<br>")}</p>
  {f'<a class="muted" href="/ui/post/{esc(m["context_post_id"])}">ضمن منشور: {esc(m.get("context_title") or "")}</a>' if m.get("context_post_id") else ""}
</div>""" for m in messages) or '<p class="muted">لا رسائل بعد.</p>'
    stage_options = "".join(
        f'<option value="{esc(k)}"{" selected" if k == c.get("stage") else ""}>{esc(v)}</option>'
        for k, v in CONTACT_STAGES_AR.items())
    intent_options = '<option value="">غير مصنّف</option>' + "".join(
        f'<option value="{esc(k)}"{" selected" if k == c.get("intent") else ""}>{esc(v)}</option>'
        for k, v in INTENT_AR.items())
    priority_options = "".join(
        f'<option value="{k}"{" selected" if int(c.get("priority") or 0) == k else ""}>{esc(v)}</option>'
        for k, v in PRIORITY_AR.items())
    deal_rows = "".join(f"""
<div class="card"><div class="row"><b>{esc(d["title"])}</b>
  <span class="badge">{esc(DEAL_STAGES_AR.get(d["stage"], d["stage"]))}</span></div>
  <span class="muted">{esc(d.get("value") or 0)} {esc(d.get("currency") or "SAR")} · {fmt_ts(d.get("next_action_at"))}</span>
</div>""" for d in deals) or '<p class="muted">لا فرص مرتبطة.</p>'
    source = ""
    if c.get("source_post_id"):
        source = f'<a class="chip" href="/ui/post/{esc(c["source_post_id"])}">المصدر: منشور القناة</a>'
    body = f"""
<h1>{esc(c["name"] or c["phone"])}</h1>
<div class="row" style="gap:6px;flex-wrap:wrap">
  {_contact_badges(c)} {source}
  <a class="chip" href="/ui/contacts">← العملاء</a>
</div>
<div class="card"><span class="muted">{esc(c.get("phone") or "")} · {esc(c.get("org") or "—")}</span></div>
<div class="grid">
  <div class="stat"><b>{unread}</b><span>غير مقروء</span></div>
  <div class="stat"><b>{fmt_ts(c.get("last_inbound"))}</b><span>آخر وارد</span></div>
  <div class="stat"><b>{fmt_ts(c.get("last_outbound"))}</b><span>آخر صادر</span></div>
  <div class="stat"><b>{len(deals)}</b><span>فرص</span></div>
</div>
<form method="post" action="/ui/contact/{esc(c['id'])}/reply" class="card editor">
  <h2>رد سريع</h2>
  <textarea name="body" rows="3" maxlength="1024" placeholder="اكتب الرد…" aria-label="نص الرد" required></textarea>
  <button>إرسال عبر واتساب</button>
</form>
<form method="post" action="/ui/contact/{esc(c['id'])}/profile" class="card editor">
  <h2>التصنيف والمتابعة</h2>
  <div class="row" style="gap:8px;flex-wrap:wrap;justify-content:flex-start">
    <label class="stack"><span class="muted">المرحلة</span><select name="stage">{stage_options}</select></label>
    <label class="stack"><span class="muted">التصنيف</span><select name="intent">{intent_options}</select></label>
    <label class="stack"><span class="muted">الأولوية</span><select name="priority">{priority_options}</select></label>
  </div>
  <label class="stack"><span class="muted">الوسوم (مفصولة بفاصلة)</span><input name="tags" value="{esc(c.get("tags") or "")}"></label>
  <label class="stack"><span class="muted">الخطوة التالية</span><input name="next_action" value="{esc(c.get("next_action") or "")}"></label>
  <label class="stack"><span class="muted">موعد المتابعة</span><input type="datetime-local" name="next_action_at" value="{_local_input(c.get("next_action_at"))}"></label>
  <label class="stack"><span class="muted">ملخص التعريف</span><textarea name="summary" rows="3" maxlength="500">{esc(c.get("summary") or "")}</textarea></label>
  <button>حفظ التصنيف</button>
</form>
<div class="row" style="justify-content:flex-start">
  <form method="post" action="/ui/contact/{esc(c['id'])}/read"><button class="ghost">تعليم المحادثة كمقروءة</button></form>
</div>
<h2>المحادثة</h2>
{timeline}
<h2>الفرص</h2>
{deal_rows}
<details class="card"><summary>إضافة فرصة</summary>
<form method="post" action="/ui/contact/{esc(c['id'])}/deal">
  <input name="title" placeholder="اسم الفرصة" required>
  <input name="value" type="number" step="0.01" placeholder="القيمة">
  <select name="stage">{"".join(f'<option value="{esc(k)}">{esc(v)}</option>' for k, v in DEAL_STAGES_AR.items())}</select>
  <input type="datetime-local" name="next_action_at">
  <button>إضافة</button>
</form></details>
"""
    return page(c["name"] or c["phone"], body, "contacts")


# ---------------------------------------------------------------------- deals
def deals_page(deals: list[dict], contacts: list[dict] | None = None) -> bytes:
    rows = "".join(f"""
<div class="card"><div class="row">
  <div class="stack"><b>{esc(d["title"])}</b>
  <span class="muted">{f'<a href="/ui/contact/{esc(d["contact_id"])}">{esc(d.get("contact_name") or "عميل")}</a>' if d.get("contact_id") else esc(d.get("contact_name") or "—")} · {esc(d.get("value") or 0)} {esc(d.get("currency"))}</span>
  <span class="muted">التالي: {fmt_ts(d.get("next_action_at"))}</span></div>
  <span class="badge">{esc(DEAL_STAGES_AR.get(d["stage"], d["stage"]))}</span>
</div></div>""" for d in deals) or '<p class="muted">لا فرص بعد.</p>'
    options = "".join(f'<option value="{k}">{v}</option>' for k, v in DEAL_STAGES_AR.items())
    contact_options = "".join(
        f'<option value="{esc(c["phone"])}">{esc(c.get("name") or c["phone"])}</option>'
        for c in (contacts or []))
    body = f"""
<h1>الفرص</h1>
<form method="post" action="/ui/deals/new">
  <input name="title" placeholder="اسم الفرصة" required>
  <input name="contact_phone" list="contact-phones" placeholder="+9665...">
  <datalist id="contact-phones">{contact_options}</datalist>
  <input name="value" placeholder="القيمة" type="number" step="0.01">
  <select name="stage">{options}</select>
  <input type="datetime-local" name="next_action_at">
  <button>إضافة</button>
</form>
{rows}
"""
    return page("الفرص", body, "deals")


# -------------------------------------------------------------------- metrics
def metrics_page(metrics: dict) -> bytes:
    total = metrics.get("total", {})
    rows = "".join(f"""
<div class="card"><div class="row">
  <div class="stack"><b>{esc((p["body"] or "")[:80])}</b>
  <span class="muted">{fmt_ts(p.get("published_at"))}</span></div>
  <span class="muted">👁 {esc(p["views"])} · ♥ {esc(p["reactions"])}</span>
</div></div>""" for p in metrics.get("posts", [])) or '<p class="muted">لا منشورات.</p>'
    body = f"""
<h1>القياسات — آخر {esc(metrics.get("days"))} يومًا</h1>
<div class="grid">
  <div class="stat"><b>{esc(total.get("views", 0))}</b><span>مشاهدات</span></div>
  <div class="stat"><b>{esc(total.get("reactions", 0))}</b><span>تفاعل</span></div>
</div>
{rows}
"""
    return page("القياسات", body, "metrics")


MANIFEST = {
    "name": "CRM قناة واتساب",
    "short_name": "CRM",
    "start_url": "/ui",
    "display": "standalone",
    "background_color": "#0f1512",
    "theme_color": "#0f1512",
    "dir": "rtl",
    "lang": "ar",
}


def parse_form(raw: bytes) -> dict:
    data = parse_qs(raw.decode("utf-8"), keep_blank_values=True)
    return {k: v[0] for k, v in data.items()}


def parse_local_datetime(value: str) -> int | None:
    """`datetime-local` input is wall-clock time in the owner's timezone (UTC+3)."""
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return int(parsed.timestamp())
    utc_naive = parsed - dt.timedelta(hours=TZ_OFFSET)
    return int(utc_naive.replace(tzinfo=dt.UTC).timestamp())


# ---------------------------------------------------------------- post detail
def _bars(series: list[dict], key: str) -> str:
    if not series:
        return '<p class="muted">لا سجل يومي بعد — تُحفظ لقطة عند كل تحديث للقياسات.</p>'
    top = max((row.get(key) or 0) for row in series) or 1
    bars = "".join(
        f'<div class="bar" title="{esc(row["day"])}: {esc(row.get(key) or 0)}">'
        f'<i style="height:{(row.get(key) or 0) * 100 / top:.0f}%"></i></div>'
        for row in series
    )
    return f'<div class="chart">{bars}</div>'


def post_page(post: dict, history: list[dict], channel: dict | None, notice: str = "") -> bytes:
    views = post.get("views") or 0
    reactions = post.get("reactions") or 0
    engagement = round(reactions * 100 / views, 2) if views else 0
    pid = esc(post["id"])
    actions = ""
    if post["status"] in ("draft", "scheduled"):
        publish_class = "" if post["status"] == "scheduled" else "ghost"
        actions += (
            f'<form method="post" action="/ui/content/publish" '
            f"onsubmit=\"return confirm('النشر إلى القناة لا يمكن التراجع عنه. أرسِل الآن؟')\">"
            f'<input type="hidden" name="id" value="{pid}">'
            f'<button class="{publish_class}">نشر الآن</button></form>')
    if post["status"] == "scheduled":
        actions += (
            f'<form method="post" action="/ui/content/status">'
            f'<input type="hidden" name="id" value="{pid}">'
            f'<input type="hidden" name="status" value="draft">'
            f'<button class="subtle">إرجاع لمسودة</button></form>')
    if post["status"] in ("draft", "scheduled", "publishing"):
        actions += (
            f'<form method="post" action="/ui/content/cancel" '
            f'data-confirm="إلغاء هذا العنصر؟ سيبقى في الأرشيف بحالة ملغى.">'
            f'<input type="hidden" name="id" value="{pid}">'
            f'<button class="subtle">إلغاء</button></form>')
    if post["status"] == "failed":
        actions += (
            f'<form method="post" action="/ui/content/restore">'
            f'<input type="hidden" name="id" value="{pid}">'
            f'<button class="subtle">استعادة كمسودة</button></form>')
    error = "" if not post.get("last_error") else (
        f'<div class="card" style="border-color:var(--bad)"><b style="color:var(--bad)">آخر خطأ</b>'
        f'<pre>{esc(post["last_error"])}</pre></div>')
    kind = post.get("media_type") or "text"
    poll_block = ""
    if kind == "poll":
        try:
            options = json.loads(post.get("meta") or "{}").get("options") or []
        except Exception:  # noqa: BLE001
            options = []
        poll_block = ('<div class="card"><b>خيارات الاستبيان</b><ul class="muted">'
                      + "".join(f"<li>{esc(o)}</li>" for o in options) + "</ul>"
                      '<p class="muted">قنوات واتساب لا تدعم الاستبيانات (خطأ 479).</p></div>')
    delete_block = ""
    if post["status"] in ("draft", "failed"):
        delete_block = (
            f'<form method="post" action="/ui/content/delete" '
            f'data-confirm="حذف نهائي؟ لا يمكن التراجع.">'
            f'<input type="hidden" name="id" value="{pid}">'
            f'<button class="subtle danger">حذف نهائي</button></form>'
        )
    editable = post["status"] in ("draft", "scheduled")
    when = post.get("scheduled_at")
    when_value = ""
    if when:
        local = dt.datetime.utcfromtimestamp(int(when)) + dt.timedelta(hours=TZ_OFFSET)
        when_value = local.strftime("%Y-%m-%dT%H:%M")
    type_label = TYPE_AR.get(post.get("media_type") or "text", "نص")
    channel_label = esc((channel or {}).get("name") or "")

    author = esc(post.get("created_by") or "")
    meta = [type_label, f"بواسطة {author}" if author else "", channel_label]
    meta_line = " · ".join(m for m in meta if m)
    when_line = ""
    if post["status"] == "scheduled" and when:
        when_line = f'<p class="muted meta">🕒 يُنشر {fmt_ts(when)}</p>'
    elif post.get("published_at"):
        when_line = f'<p class="muted meta">✅ نُشر {fmt_ts(post["published_at"])}</p>'

    media_block = ""
    media_path = post.get("media_path") or ""
    try:
        meta_obj = json.loads(post.get("meta") or "{}")
    except (json.JSONDecodeError, TypeError):
        meta_obj = {}
    if media_path:
        media_url = f"/ui/media/{os.path.basename(media_path)}"
        if kind == "image":
            mw, mh = meta_obj.get("width"), meta_obj.get("height")
            dims = (f' width="{int(mw)}" height="{int(mh)}"'
                    if isinstance(mw, int) and isinstance(mh, int) and mw and mh else "")
            media_block = (f'<img class="media" src="{media_url}" alt="مرفق المنشور"{dims} '
                           f'loading="lazy" decoding="async">')
        elif kind == "video":
            media_block = (f'<video class="media" src="{media_url}" controls preload="metadata"></video>')
        elif kind == "audio":
            media_block = f'<audio class="media-audio" src="{media_url}" controls preload="metadata"></audio>'
        else:
            media_block = (f'<p><a role="button" class="ghost" href="{media_url}" target="_blank" '
                           f'rel="noopener">فتح الملف المرفق</a></p>')

    editor = ""
    if editable:
        schedule_label = "إعادة الجدولة إلى" if post["status"] == "scheduled" else "جدولة إلى (اختياري)"
        save_class = "ghost" if post["status"] == "scheduled" else ""
        save_hint = ("حفظ يحدّث الموعد إن غيّرته." if post["status"] == "scheduled"
                     else "أضف موعدًا ليُجدول تلقائيًا، أو اتركه فارغًا ليبقى مسودة.")
        editor = f"""
<h2>محتوى المنشور</h2>
<form method="post" action="/ui/content/edit" class="editor">
  <input type="hidden" name="id" value="{esc(post["id"])}">
  <label>العنوان
    <input name="title" value="{esc(post.get("title") or "")}" placeholder="عنوان مختصر"></label>
  <label>النص
    <textarea name="body" rows="7" placeholder="نص المنشور">{esc(post.get("body") or "")}</textarea></label>
  <p class="muted" style="margin:6px 0 0">{WA_FORMAT_HINT}</p>
  <label>{schedule_label}
    <input type="datetime-local" name="at" value="{when_value}"></label>
  <button class="{save_class}">حفظ التعديل</button>
  <p class="muted" style="margin:6px 0 0">{save_hint}</p>
</form>"""

    metrics = ""
    if post["status"] == "published" or views:
        stats_rows = "".join(
            f'<tr><td>{esc(h["day"])}</td><td>{esc(h["views"])}</td>'
            f'<td>{esc(h["reactions"])}</td></tr>'
            for h in reversed(history)
        ) or '<tr><td colspan="3" class="muted">لا لقطات بعد</td></tr>'
        metrics = f"""
<h2>الأداء</h2>
<div class="grid">
  <div class="stat"><b>{esc(views)}</b><span>مشاهدات</span></div>
  <div class="stat"><b>{esc(reactions)}</b><span>تفاعل</span></div>
  <div class="stat"><b>{esc(engagement)}%</b><span>معدل التفاعل</span></div>
</div>
<div class="card">{_bars(history, "views")}</div>
<div class="card"><table style="width:100%;border-collapse:collapse">
<tr class="muted"><td>اليوم</td><td>مشاهدات</td><td>تمرير</td><td>تفاعل</td></tr>
{stats_rows}
</table></div>"""

    ids = ""
    if post.get("server_id") or post.get("message_id"):
        ids = (f'<p class="muted meta">server_id {esc(post.get("server_id") or "—")} · '
               f'message_id {esc(post.get("message_id") or "—")}</p>')

    body_html = f"""
<p><a href="/ui/content" class="muted">← المحتوى</a></p>
<div class="post-head" style="margin-bottom:8px">
  <h1 style="margin:0;font-size:var(--fs-4);line-height:1.35">{esc(post["title"] or "بدون عنوان")}</h1>
  {badge(post["status"])}
</div>
<p class="muted meta">{meta_line}</p>
{when_line}
{"" if not notice else f'<div class="card notice"><b>{esc(notice)}</b></div>'}
{media_block}
{editor}
{"" if editable else f'<h2>النص</h2><div class="card"><pre>{esc(post.get("body") or "")}</pre></div>'}
{error}
{poll_block}
{metrics}
{ids}
{"" if not actions and not delete_block else '<div class="post-actions" style="margin-top:12px">' + actions + delete_block + "</div>"}
"""
    return page(post["title"] or "منشور", body_html, "content")


# --------------------------------------------------------------------- channel
def channel_page(info: dict | None, summary: dict, series: list[dict],
                 posts: list[dict], growth: dict | None = None) -> bytes:
    name = (info or {}).get("name") or "قناة واتساب (لم تُقرأ بعد)"
    subs = (info or {}).get("subscribers")
    invite = (info or {}).get("invite") or ""
    fetched = fmt_ts((info or {}).get("fetched_at"))
    invite_html = f'<a href="{esc(invite)}" target="_blank">{esc(invite)}</a>' if invite else "—"
    top_rows = "".join(
        f'<div class="card"><div class="row"><div class="stack">'
        f'<b><a href="/ui/post/{esc(p["id"])}">{esc(p["title"] or (p["body"] or "")[:60])}</a></b>'
        f'<span class="muted">{fmt_ts(p.get("published_at"))}</span></div>'
        f'<span class="muted">👁 {esc(p["views"] or 0)} · ♥ {esc(p["reactions"] or 0)}</span>'
        f'</div></div>' for p in summary.get("top", [])) or '<p class="muted">لا منشورات منشورة بعد.</p>'
    growth_html = ""
    if growth:
        delta = int(growth.get("subscribers_delta") or 0)
        now_subs = growth.get("subscribers_now")
        growth_html = (
            f'<div class="card"><div class="row"><div class="stack">'
            f'<b>{"+" if delta >= 0 else ""}{delta} مشترك</b>'
            f'<span class="muted">التغير خلال {growth.get("points")} يومًا · '
            f'الآن: {now_subs if now_subs is not None else "—"}</span></div></div></div>')
    best = summary.get("best")
    best_html = ""
    if best:
        best_html = (f'<div class="card"><span class="muted">أفضل منشور</span><br>'
                     f'<b><a href="/ui/post/{esc(best["id"])}">{esc(best["title"] or (best["body"] or "")[:60])}</a></b>'
                     f' · 👁 {esc(best["views"] or 0)}</div>')
    body = f"""
<h1>{esc(name)}</h1>
<div class="row">
  <span class="muted">{esc((info or {}).get("jid") or "")}</span>
  <form method="post" action="/ui/channel/sync"><button>مزامنة أرشيف القناة</button></form>
  <form method="post" action="/ui/channel/refresh"><button class="ghost">تحديث بيانات القناة</button></form>
</div>
<div class="grid">
  <div class="stat"><b>{esc(subs if subs is not None else "—")}</b><span>{"مشترك" if subs == 1 else "مشتركون"}</span></div>
  <div class="stat"><b>{esc(summary.get("count", 0))}</b><span>منشور</span></div>
  <div class="stat"><b>{esc(summary.get("views", 0))}</b><span>إجمالي المشاهدات</span></div>
  <div class="stat"><b>{esc(summary.get("avg_views", 0))}</b><span>متوسط المشاهدات/منشور</span></div>
  <div class="stat"><b>{esc(summary.get("reactions", 0))}</b><span>تفاعل</span></div>
  <div class="stat"><b>{esc(summary.get("engagement_pct", 0))}%</b><span>معدل التفاعل</span></div>
  <div class="stat"><b>{esc(fetched)}</b><span>آخر قراءة من واتساب</span></div>
</div>
<div class="card"><span class="muted">رابط الدعوة: </span>{invite_html}</div>
{growth_html}
<div class="row" style="justify-content:flex-end;gap:6px">
  <a class="chip" href="/ui/capabilities">القدرات</a>
  <a class="chip" href="/ui/radar">الزوايا</a>
  <a class="chip" href="/ui/brand">الهوية</a>
  <a class="chip" href="/ui/edge">التشغيل</a>
  <a class="chip" href="/ui/media">مكتبة الوسائط</a>
</div>
{best_html}
<h2>التفاعل اليومي</h2>
<div class="card">{_bars(series, "views")}</div>
<h2>أفضل المنشورات</h2>
{top_rows}
"""
    return page("القناة", body, "channel")




# ----------------------------------------------------------------- notifications
def edge_page(state: dict) -> bytes:
    enabled = state.get("enabled")
    usage = state.get("usage") or {}
    backups = usage.get("backups") or {}
    ai = usage.get("ai") or {}
    rows = [
        ("حالة الحافة", "مفعّلة" if enabled else "غير مهيّأة"),
        ("إصدار العامل", state.get("version") or "—"),
        ("آخر نبضة", fmt_ts(state.get("last_heartbeat_at"))),
        ("آخر نسخة خارجية", fmt_ts(state.get("last_offsite_at"))),
        ("ملف النسخة", state.get("last_offsite_name") or "—"),
        ("نسخ محفوظة سحابيًا", f'{state.get("offsite_backups", 0)} / {backups.get("keep", "—")}'),
        ("مساحة مستخدمة", f'{backups.get("usedMB", 0)} / {backups.get("budgetMB", "—")} MB'),
        ("استدعاءات الذكاء اليوم", f'{ai.get("used", 0)} / {ai.get("limit", "—")}'),
    ]
    cards = "".join(f'<div class="stat"><b>{esc(v)}</b><span>{esc(k)}</span></div>' for k, v in rows)
    body = f"""
<h1>التشغيل والحافة</h1>
<div class="grid">{cards}</div>
<p class="muted">النبضة كل 5 دقائق، والنسخة المشفّرة تُرفع بعد كل نسخة محلية ناجحة.</p>
<p class="muted">الحدود مقصودة: الاحتفاظ بآخر 3 نسخ، وسقف 8MB للنسخة و64MB للمجموع و40 استدعاء ذكاء يوميًا —
حدود صارمة تُرفض عندها الطلبات، حتى لا تتجاوز الطبقة المجانية.</p>
"""
    return page("التشغيل", body, "today")


def brand_page(brand: dict, notice: str = "") -> bytes:
    palette = brand.get("palette") or {}
    fonts = brand.get("fonts") or {}
    limits = brand.get("limits") or {}
    visual = brand.get("visual") or {}
    logo = visual.get("logo") or {}
    formats = visual.get("formats") or {}
    text_rules = visual.get("text_on_image") or {}
    version = brand.get("version") or 0
    updated = fmt_ts(brand.get("updated_at")) if brand.get("updated_at") else "لم يُحدَّث بعد"

    swatch_rows = "".join(
        f'<div class="row" style="gap:8px;align-items:center;margin:6px 0">'
        f'<input type="color" name="palette_{esc(name)}" value="{esc(value)}" '
        f'style="width:44px;height:44px;border:none;background:none;padding:0" aria-label="{esc(name)}">'
        f'<span style="flex:1">{esc(name)}</span>'
        f'<code dir="ltr">{esc(value)}</code>'
        f'</div>'
        for name, value in palette.items())

    body = f"""
<h1>هوية القناة</h1>
<p class="muted">نسخة <b>{esc(version)}</b> · آخر تحديث {esc(updated)} — كل تعديل هنا يصل فورًا
إلى الوكيل عبر <code>crm_get_brand</code> و<code>crm_visual_brief</code>.</p>
{f'<div class="card" style="border-color:#C5A059"><b>{esc(notice)}</b></div>' if notice else ''}
<form method="post" action="/ui/brand/save">
  <h2>التعريف</h2>
  <div class="card">
    <label>الاسم<input name="name" value="{esc(brand.get("name") or "")}" maxlength="80"></label>
    <label>الشعار النصي<input name="tagline" value="{esc(brand.get("tagline") or "")}" maxlength="120"></label>
    <label>النبرة<textarea name="tone" rows="3" maxlength="400">{esc(brand.get("tone") or "")}</textarea></label>
  </div>

  <h2>الألوان</h2>
  <div class="card">{swatch_rows or '<p class="muted">لا ألوان محددة.</p>'}</div>

  <h2>الخطوط والمقاسات</h2>
  <div class="card">
    <label>خط العناوين<input name="font_display" value="{esc(fonts.get("display") or "")}" maxlength="40"></label>
    <label>خط النص<input name="font_body" value="{esc(fonts.get("body") or "")}" maxlength="40"></label>
    <label>مقاس الصورة<input name="format_image" value="{esc(formats.get("image") or "")}" dir="ltr" maxlength="12"></label>
    <label>مقاس الفيديو<input name="format_video" value="{esc(formats.get("video") or "")}" dir="ltr" maxlength="12"></label>
  </div>

  <h2>افعل / لا تفعل</h2>
  <div class="card">
    <label>افعل (سطر لكل قاعدة)<textarea name="dos" rows="5">{(chr(10)).join(brand.get("dos") or [])}</textarea></label>
    <label>لا تفعل (سطر لكل قاعدة)<textarea name="donts" rows="5">{(chr(10)).join(brand.get("donts") or [])}</textarea></label>
    <label>ممنوع في المواد البصرية (سطر لكل عنصر)
      <textarea name="visual_never" rows="4">{(chr(10)).join(logo.get("never") or [])}</textarea></label>
  </div>

  <h2>سياسة الشعار</h2>
  <div class="card">
    <label>الوضع
      <select name="logo_mode">
        <option value="official_icon" {'selected' if logo.get('mode') == 'official_icon' else ''}>أيقونة الجهة الرسمية فقط</option>
        <option value="text_name_only" {'selected' if logo.get('mode') == 'text_name_only' else ''}>اسم الجهة نصًّا فقط</option>
      </select>
    </label>
    <label>إن غابت الأيقونة
      <select name="logo_fallback">
        <option value="text_name" {'selected' if logo.get('fallback') == 'text_name' else ''}>اكتب الاسم الرسمي</option>
        <option value="none" {'selected' if logo.get('fallback') == 'none' else ''}>بلا بديل</option>
      </select>
    </label>
    <p class="muted">لا شعارات شخصية ولا أحرف مفردة ولا توقيعات — هذا محفور في الخادم ولا يُعدَّل من هنا.</p>
  </div>

  <h2>حدود القناة والنص على الصورة</h2>
  <div class="card">
    <label>أقصى طول للمنشور<input type="number" name="limit_chars" value="{esc(limits.get("max_chars"))}" min="200" max="4096"></label>
    <label>أقصى حجم للوسائط (MB)<input type="number" name="limit_media_mb" value="{esc(limits.get("media_mb"))}" min="1" max="20"></label>
    <label>أقصى منشورات يوميًا<input type="number" name="limit_per_day" value="{esc(limits.get("per_day"))}" min="1" max="30"></label>
    <label>أقصى كلمات على الصورة<input type="number" name="text_max_words" value="{esc(text_rules.get("max_words"))}" min="1" max="30"></label>
    <label>أدنى تباين<input type="number" step="0.1" name="text_contrast" value="{esc(text_rules.get("contrast_min"))}" min="3" max="21"></label>
  </div>

  <div class="row" style="margin:14px 0"><button>حفظ الهوية</button>
  <a class="chip" href="/ui/radar">الزوايا</a></div>
</form>
"""
    return page("الهوية", body, "channel")


def search_page(query: str, results: list[dict]) -> bytes:
    rows = "".join(
        f'<a class="card" href="/ui/post/{esc(r["id"])}">'
        f'<div class="row"><div class="stack" style="flex:1"><b>{esc(r["title"] or "بدون عنوان")}</b>'
        f'<span class="muted">{esc(r["status"])} · {esc(r.get("type") or "")} · '
        f'{r.get("views", 0)} مشاهدة</span>'
        f'<span class="muted">{esc(r.get("snippet") or "")}</span></div>'
        f'<span class="badge">{r.get("score", 0)}</span></div></a>'
        for r in results)
    body = f"""
<h1>البحث في المحتوى</h1>
<form method="get" action="/ui/search" class="row" style="gap:8px">
  <input name="q" value="{esc(query)}" placeholder="كلمتان أو أكثر" aria-label="بحث">
  <button>ابحث</button>
</form>
{rows or ('<p class="muted">لا نتائج.</p>' if query else '<p class="muted">اكتب كلمة للبحث في كل المنشورات.</p>')}
"""
    return page("البحث", body, "content")


def media_page(files: list[dict]) -> bytes:
    cards = []
    for f in files:
        name = f["name"]
        if f["kind"] == "image":
            preview = (f'<img src="/ui/media/{esc(name)}" alt="" width="64" height="64" '
                       f'loading="lazy" decoding="async">')
        else:
            preview = '<span class="badge">' + esc(f["kind"]) + "</span>"
        used = ", ".join(f.get("titles") or []) or "غير مستخدم"
        cards.append(
            f'<div class="card"><div class="row"><div class="stack" style="flex:1">'
            f'<b>{esc(name)}</b><span class="muted">{f["kb"]}KB · {esc(used)[:60]}</span></div>'
            f'{preview}</div></div>')
    body = f"""
<h1>مكتبة الوسائط</h1>
<p class="muted">{len(files)} ملفًا في مجلد الوسائط.</p>
{''.join(cards) or '<p class="muted">لا وسائط بعد.</p>'}
"""
    return page("الوسائط", body, "channel")


def notifications_page(items: list[dict]) -> bytes:
    cards = []
    for n in items:
        classes = "card notif" + ("" if not n["read"] else " read")
        dot = "" if n["read"] else '<span class="dot"></span>'
        body = f'<span class="muted">{esc(n["body"])}</span>' if n.get("body") else ""
        link = f'<a class="muted" href="{esc(n["link"])}">فتح ←</a>' if n.get("link") else ""
        cards.append(
            f'<div class="{classes}">{dot}<div class="stack" style="flex:1">'
            f'<b>{esc(n["title"])}</b>{body}'
            f'<span class="muted">{fmt_ts(n["at"])}</span>{link}</div></div>'
        )
    rows = "".join(cards) or '<p class="muted">لا إشعارات بعد.</p>'
    body_html = f"""
<h1>الإشعارات</h1>
<form method="post" action="/ui/notifications/read"><button class="ghost">تحديد الكل كمقروء</button></form>
{rows}
"""
    return page("الإشعارات", body_html, "")

# --------------------------------------------------------------------- settings
def settings_page(models: list[dict], probe: list[dict] | None = None,
                  health: dict | None = None, notice: str = "") -> bytes:
    """Model switch: the owner moves the agent between FreeRide and a direct provider."""
    active = next((m for m in models if m.get("active")), None)
    active_label = (active or {}).get("label") or "—"
    active_model = (active or {}).get("model") or "—"
    probe = probe or []
    health = health or {}

    checked = " checked" if not active else ""
    rows = ""
    for item in models:
        is_active = bool(item.get("active"))
        rows += f"""
<label class="row" style="gap:10px;align-items:flex-start;padding:10px 0;border-bottom:1px solid var(--line)">
  <input type="radio" name="name" value="{esc(item['name'])}" style="margin-top:4px;min-width:22px;height:22px"
         {'checked' if is_active else checked}>
  <span class="stack" style="flex:1;gap:2px">
    <span><b>{esc(item.get('label') or item['name'])}</b>
      <span class="badge {'scheduled' if is_active else 'draft'}">{'النشط' if is_active else 'متاح'}</span></span>
    <span class="muted">{esc(item.get('desc') or '')}</span>
    <span class="muted"><code dir="ltr">{esc(item.get('model') or '')}</code> · <code dir="ltr">{esc(item.get('host') or '')}</code></span>
  </span>
</label>"""

    probe_rows = "".join(
        f'<div class="row"><span>{esc(row.get("label") or row.get("name") or "")}</span>'
        f'<span class="badge {"scheduled" if row.get("healthy") else "failed"}">'
        f'{"سليم" if row.get("healthy") else "متعطل"}</span>'
        f'<span class="muted">{esc(row.get("reason") or "")}</span></div>'
        for row in probe)

    health_line = ""
    if health:
        health_line = (f"آخر فحص: {'سليم' if health.get('healthy') else 'متعطل'} · "
                       f"النشط {health.get('active') or '—'} · السبب {health.get('reason') or '—'}"
                       f" · {fmt_ts(health.get('at'))}")
    else:
        health_line = "لم يُفحص بعد — modelwatch يفحص الأساسي كل ٣٠ دقيقة بلا توكنات."

    body = f"""
<h1>الإعدادات</h1>
<p class="muted">النموذج الذي يعمل عليه الوكيل. التبديل يكتب الإعداد ثم يعيد تشغيل PicoClaw —
الجلسة الجارية تنقطع لثوانٍ، والمحتوى المنشور لا يتأثر.</p>
{f'<div class="card" style="border-color:#C5A059"><b>{esc(notice)}</b></div>' if notice else ''}
<div class="grid">
  <div class="stat"><b>{esc(active_label)}</b><span>النموذج النشط</span></div>
  <div class="stat"><b dir="ltr">{esc(active_model)}</b><span>المعرّف</span></div>
  <div class="stat"><b>{esc(len(models))}</b><span>خيارات</span></div>
</div>

<h2>النموذج</h2>
<form method="post" action="/ui/settings/switch">
  <div class="card">{rows or '<p class="muted">لا نماذج مهيأة.</p>'}</div>
  <div class="row" style="margin:12px 0"><button>تفعيل المحدد</button>
    <a class="chip" href="/ui/capabilities">القدرات</a></div>
</form>

<h2>فحص الاتصال</h2>
<div class="card">
  {probe_rows or '<p class="muted">لا نتائج فحص بعد.</p>'}
  <p class="muted">{esc(health_line)}</p>
  <form method="post" action="/ui/settings/probe"><button class="ghost">افحص الآن</button></form>
</div>

<h2>ما تعرفه</h2>
<div class="card">
  <ul>
    <li><b>FreeRide</b> بوابة محلية على <code dir="ltr">127.0.0.1:11343</code> تعمل داخل proot؛ تتنقّل
      بين مزوّدين مجانيين عند نفاد الحصة. ترى النصوص المارّة عبرها.</li>
    <li><b>Direct</b> يتصل بـOllama Cloud مباشرة: طبقة أقل وزمن أقل، وبديل تلقائي إن سقطت البوابة.</li>
    <li>عند فشل الأساسي فشلين متتاليين يحوّل <code>modelwatch</code> تلقائيًا ويعيد الرجوع عند التعافي.</li>
  </ul>
</div>
"""
    return page("الإعدادات", body, "")
