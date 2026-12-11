"""carousel.json -> 1080x1350 PNGs + contact sheet, with readability checks.

python render.py carousel.json out/
Needs: playwright (chromium), Pillow.
"""
import html
import json
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

W, H = 1080, 1350
FONTS = ("https://fonts.googleapis.com/css2?family=Inter+Tight:ital,wght@0,500;0,800;1,500"
         "&family=Instrument+Serif:ital@0;1&family=JetBrains+Mono:wght@500&display=swap")

CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{width:%(w)dpx;height:%(h)dpx;background:#07080a;color:#f4f1ea;overflow:hidden;
 font-family:'Inter Tight',sans-serif;-webkit-font-smoothing:antialiased}
.bg{position:absolute;inset:0;background-repeat:no-repeat}
.shade{position:absolute;inset:0;background:linear-gradient(180deg,rgba(7,8,10,.96) 0%%,
 rgba(7,8,10,.88) 34%%,rgba(7,8,10,.35) 58%%,rgba(7,8,10,0) 72%%,rgba(7,8,10,.55) 100%%)}
.grain{position:absolute;inset:0;opacity:.07;mix-blend-mode:overlay;background-image:
 url("data:image/svg+xml,%%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%%3E%%3Cfilter id='n'%%3E%%3CfeTurbulence baseFrequency='.9'/%%3E%%3C/filter%%3E%%3Crect width='100%%25' height='100%%25' filter='url(%%23n)'/%%3E%%3C/svg%%3E")}
.top{position:absolute;left:72px;right:72px;top:64px;display:flex;justify-content:space-between;
 font:500 20px 'JetBrains Mono',monospace;letter-spacing:.18em;text-transform:uppercase;color:rgba(244,241,234,.62)}
.txt{position:absolute;left:72px;right:72px;top:150px}
h1{font-weight:800;font-size:%(fs)dpx;line-height:.96;letter-spacing:-.035em}
h1 em{display:block;font:italic 400 1.04em 'Instrument Serif',serif;letter-spacing:-.01em;color:var(--acc)}
p{margin-top:34px;font-size:32px;line-height:1.32;font-weight:500;color:rgba(244,241,234,.78);max-width:820px}
.num{font-weight:800;font-size:230px;line-height:.9;letter-spacing:-.05em;color:var(--acc)}
.src{margin-top:18px;font:500 18px 'JetBrains Mono',monospace;letter-spacing:.12em;color:rgba(244,241,234,.5);text-transform:uppercase}
ol{list-style:none;margin-top:40px;counter-reset:s}
ol li{counter-increment:s;display:flex;gap:28px;align-items:baseline;padding:22px 0;
 border-top:1px solid rgba(244,241,234,.16);font-size:36px;font-weight:500}
ol li:before{content:"0" counter(s);font:500 20px 'JetBrains Mono',monospace;color:var(--acc)}
.cta{display:inline-block;margin-top:44px;padding:24px 40px;border-radius:999px;background:var(--acc);
 color:#07080a;font-weight:800;font-size:30px;letter-spacing:-.01em}
.bot{position:absolute;left:72px;right:72px;bottom:60px;display:flex;justify-content:space-between;align-items:center;
 font:500 18px 'JetBrains Mono',monospace;letter-spacing:.2em;text-transform:uppercase;color:rgba(244,241,234,.7)}
.bar{flex:1;height:2px;margin:0 28px;background:rgba(244,241,234,.18);position:relative}
.bar i{position:absolute;left:0;top:0;bottom:0;background:var(--acc)}
.logo{height:40px}
.hide .txt,.hide .top,.hide .bot{visibility:hidden}
"""


def esc(s):
    return html.escape(s or "")


def bg_style(sl, base):
    src = sl.get("image")
    if not src:
        return "background:#07080a"
    url = (base / src).resolve().as_uri() if not src.startswith("http") else src
    pan = sl.get("pan")  # {"index": 0, "count": 3}
    if pan:
        n = pan["count"]
        x = 0 if n == 1 else pan["index"] * 100 / (n - 1)
        return f"background-image:url('{url}');background-size:{n * 100}% 100%;background-position:{x}% 50%"
    return f"background-image:url('{url}');background-size:cover;background-position:50% {sl.get('y', 60)}%"


def slide_html(c, sl, i, n, base):
    t = sl.get("type", "statement")
    title = esc(sl.get("title"))
    words = len((sl.get("title", "") + " " + sl.get("italic", "")).split())
    fs = 128 if i == 0 else (104 if words <= 7 else 88)
    body = f"<h1>{title}<em>{esc(sl.get('italic'))}</em></h1>"
    if t == "proof":
        body = (f"<div class='num'>{esc(sl.get('number'))}</div>"
                f"<h1 style='font-size:64px;margin-top:20px'>{title}<em>{esc(sl.get('italic'))}</em></h1>"
                f"<div class='src'>{esc(sl.get('source'))}</div>")
    if sl.get("body"):
        body += f"<p>{esc(sl['body'])}</p>"
    if t == "how":
        body += "<ol>" + "".join(f"<li>{esc(s)}</li>" for s in sl.get("steps", [])) + "</ol>"
    if t == "cta":
        body += f"<div class='cta'>{esc(sl.get('button') or c.get('cta'))}</div>"
    last = i == n - 1
    swipe = esc(c.get("handle", "")) if last else esc(c.get("swipe", "Deslize →"))
    logo = c.get("logo")
    left = (f"<img class='logo' src='{(base / logo).resolve().as_uri()}'>" if logo and last
            else esc(sl.get("kicker") or f"{c.get('brand', '')} · {t}"))
    return f"""<!doctype html><html><head><meta charset=utf-8><link href="{FONTS}" rel=stylesheet>
<style>{CSS % {'w': W, 'h': H, 'fs': fs}}:root{{--acc:{c.get('accent', '#d8b27a')}}}</style></head><body>
<div class=bg style="{bg_style(sl, base)}"></div><div class=shade></div><div class=grain></div>
<div class=top><span>{left}</span><span>{i + 1}/{n}</span></div>
<div class=txt>{body}</div>
<div class=bot><span>{esc(c.get('brand'))}</span><span class=bar><i style="width:{(i + 1) * 100 / n}%"></i></span><span>{swipe}</span></div>
</body></html>"""


def luminance(rgb):
    def ch(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def check(c, sl, i, page, out):
    warn = []
    words = len((sl.get("title", "") + " " + sl.get("italic", "")).split())
    if words > 9:
        warn.append(f"headline {words} words > 9")
    if i == 0 and words > 5:
        warn.append("cover > 5 words: fails the thumbnail test")
    if len(sl.get("body", "").split()) > 22:
        warn.append("body > 22 words")
    box = page.eval_on_selector(".txt", "e=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.right,r.bottom]}")
    if box[3] > H * 0.62:
        warn.append(f"text goes down to {int(box[3] / H * 100)}% of the slide (photo zone)")
    page.evaluate("document.body.classList.add('hide')")
    shot = out / f".bg{i}.png"
    page.screenshot(path=str(shot))
    page.evaluate("document.body.classList.remove('hide')")
    im = Image.open(shot).convert("RGB").crop(tuple(int(v) for v in box)).resize((40, 40))
    raw = im.tobytes()
    worst = max(luminance(raw[k:k + 3]) for k in range(0, len(raw), 3))
    ratio = (1.0 + 0.05) / (worst + 0.05)
    shot.unlink()
    if ratio < 4.5:
        warn.append(f"contrast {ratio:.1f} < 4.5 behind text: darken photo top or move y")
    return warn


def main(cfg, out):
    cfg, out = Path(cfg), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    c = json.loads(cfg.read_text(encoding="utf-8"))
    slides = c["slides"]
    n = len(slides)
    files, problems = [], 0
    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:  # no bundled browser: use the installed Chrome
            b = p.chromium.launch(channel="chrome")
        page = b.new_page(viewport={"width": W, "height": H})
        for i, sl in enumerate(slides):
            src = out / f".slide{i}.html"  # file page: may load local file:// photos
            src.write_text(slide_html(c, sl, i, n, cfg.parent), encoding="utf-8")
            page.goto(src.resolve().as_uri(), wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            src.unlink()
            f = out / f"{i + 1:02d}.png"
            page.screenshot(path=str(f))
            files.append(f)
            for w in check(c, sl, i, page, out):
                problems += 1
                print(f"slide {i + 1}: {w}")
        b.close()
    k = 0.3
    tw, th = int(W * k), int(H * k)
    sheet = Image.new("RGB", (tw * n + 12 * (n + 1), th + 24), "#111")
    for i, f in enumerate(files):
        sheet.paste(Image.open(f).resize((tw, th)), (12 + i * (tw + 12), 12))
    sheet.save(out / "sheet.png")
    print(f"{n} slides -> {out}  ({problems} warnings)")


if __name__ == "__main__":
    main(*sys.argv[1:3])
