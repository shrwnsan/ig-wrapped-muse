#!/usr/bin/env python3
"""IG Wrapped Reel renderer — one config JSON in, one 1080x1920 Reel out.

25.5s, 30fps, 4 scenes: identity count-up / top-3 flashbacks / year-by-month
skyline / get-yours end card. Procedural royalty-free soundtrack + SFX via
make_audio.py. Avatar is an optional input slot (image or video loop);
without one, a glossy accent orb fills the same composition. Never generates
a character. See README.md (for the agent) and config.sample.json.

Usage:
  python3 render.py config.json [-o out.mp4] [--stills DIR]
"""
import argparse, glob, json, math, os, random, re, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont, ImageFilter
Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression-bomb guard

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
W, H, FPS = 1080, 1920, 30
INK, YEL, WHITE, CORAL = (16, 24, 32), (255, 205, 40), (255, 255, 255), (255, 110, 90)
MONTH_NAMES = ['January','February','March','April','May','June','July',
               'August','September','October','November','December']

def warn_loud(msg):
    """Degradations that change the output must never pass silently."""
    bar = '!' * 72
    print(f'\n{bar}\nWARNING: {msg}\n{bar}\n', file=sys.stderr, flush=True)

IMAGE_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif')
def regular_file(path, max_bytes):
    try:
        return os.path.isfile(path) and os.path.getsize(path) <= max_bytes
    except OSError:
        return False
def validate_config(cfg):
    if not isinstance(cfg, dict): raise SystemExit('config must be a JSON object')
    def txt(k, req=False, cap=200):
        v=cfg.get(k)
        if v is None:
            if req: raise SystemExit(f'config missing {k}')
            return
        if not isinstance(v,str) or len(v)>cap: raise SystemExit(f'config {k} must be a string <={cap} chars')
    for k in ('handle','identity'): txt(k,True,80)
    for k in ('total_label','footer','footnote','accent','identity_evidence'): txt(k,False,200)
    ss=cfg.get('surprise_stat')
    if ss is not None:
        if not isinstance(ss,dict): raise SystemExit('config surprise_stat must be an object or null')
        for k in ('value','label','evidence'):
            if ss.get(k) is not None and (not isinstance(ss[k],str) or len(ss[k])>160):
                raise SystemExit(f'config surprise_stat.{k} must be a short string')
    sp=cfg.get('share_pack')
    if sp is not None:
        if not isinstance(sp,dict): raise SystemExit('config share_pack must be an object or null')
        for k in ('caption','add_yours','rewind_dm','bio_link'):
            if sp.get(k) is not None and (not isinstance(sp[k],str) or len(sp[k])>2000):
                raise SystemExit(f'config share_pack.{k} must be a string <=2000 chars')
    txt('qr_url',False,2048)
    if cfg.get('qr_url') and not cfg['qr_url'].startswith('https://'):
        raise SystemExit('config qr_url must start with https://')
    if cfg.get('accent') and not re.fullmatch(r'#[0-9a-fA-F]{6}',cfg['accent']):
        raise SystemExit('config accent must be #RRGGBB')
    total=cfg.get('total')
    if isinstance(total,bool) or not isinstance(total,int) or not 0<=total<=1_000_000:
        raise SystemExit('config total must be an integer 0..1000000')
    mc=cfg.get('monthly_counts')
    if not isinstance(mc,list) or len(mc)>12 or any(isinstance(v,bool) or not isinstance(v,int) or not 0<=v<=100_000 for v in mc):
        raise SystemExit('config monthly_counts must be <=12 non-negative integers')
    for k in ('closing_lines','peak_lines','pills'):
        v=cfg.get(k,[])
        if not isinstance(v,list) or len(v)>4 or any(not isinstance(x,str) or len(x)>120 for x in v):
            raise SystemExit(f'config {k} must be a short list of short strings')
    tm=cfg.get('top_moments')
    if not isinstance(tm,list) or len(tm)>3 or any(not isinstance(m,dict) for m in tm):
        raise SystemExit('config top_moments must be a list of <=3 objects')
    for m in tm:
        for k in ('month','title','sub','media'):
            if m.get(k) is not None and (not isinstance(m[k],str) or len(m[k])>2048):
                raise SystemExit(f'config top_moments.{k} must be a short string')
    for k in ('avatar','font_path'):
        if cfg.get(k) is not None and (not isinstance(cfg[k],str) or len(cfg[k])>2048):
            raise SystemExit(f'config {k} must be a path string')
    return cfg

# ---------- font: prefer bundled/system Noto Sans Black, degrade LOUDLY
def find_font(cfg):
    preferred = [cfg.get('font_path'),
                 os.path.join(HERE, 'fonts', 'NotoSans-Black.ttf'),
                 '/usr/share/fonts/truetype/noto/NotoSans-Black.ttf']
    for c in preferred:
        if c and regular_file(c, 50_000_000) and c.lower().endswith(('.ttf','.otf')):
            return c
    fallbacks = ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
                 '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf']
    for c in fallbacks:
        if c and os.path.exists(c):
            warn_loud(f'Noto Sans Black not found; falling back to {c}. '
                      'Type will look noticeably thinner than the reference. '
                      'Install fonts-noto, bundle fonts/NotoSans-Black.ttf, '
                      'or set font_path in the config.')
            return c
    r = subprocess.run(['fc-match', '-f', '%{file}', 'sans-serif:bold'],
                       capture_output=True, text=True, timeout=10)
    if r.returncode == 0 and os.path.exists(r.stdout.strip()):
        warn_loud(f'Noto Sans Black not found; using {r.stdout.strip()}. '
                  'Type will look thinner than the reference.')
        return r.stdout.strip()
    raise SystemExit('No usable bold font found. Install fonts-noto or set font_path.')

FONT = None
def F(s): return ImageFont.truetype(FONT, int(s))
def clamp(x, a=0, b=1): return max(a, min(b, x))
def ease_out(x): x = clamp(x); return 1 - (1 - x) ** 3
def ease_back(x, s=1.9): x = clamp(x); return 1 + (s+1)*(x-1)**3 + s*(x-1)**2
def seg(t, a, b): return clamp((t - a) / (b - a))
def hexcol(s, default):
    try:
        s = s.lstrip('#'); return tuple(int(s[i:i+2], 16) for i in (0, 2, 4))
    except Exception:
        return default

# ---------- background: Frutiger gradient + rising bubbles + arcs
def gradient():
    top, mid, bot = (86, 196, 232), (140, 224, 196), (120, 214, 120)
    im = Image.new('RGB', (W, H)); px = im.load()
    for y in range(H):
        k = y / H
        c = tuple(int(top[i] + (mid[i]-top[i])*(k*2)) if k < .5
                  else int(mid[i] + (bot[i]-mid[i])*((k-.5)*2)) for i in range(3))
        for x in range(W): px[x, y] = c
    return im
BG = gradient()
random.seed(7)
BUB = Image.new('RGBA', (W, H+600), (0, 0, 0, 0)); _bd = ImageDraw.Draw(BUB)
for _ in range(46):
    x, y, r = random.uniform(-60, W), random.uniform(0, H+600), random.uniform(18, 120)
    _bd.ellipse([x-r, y-r, x+r, y+r], outline=(255, 255, 255, 200), width=3)
    _bd.ellipse([x-r*.45, y-r*.55, x-r*.45+14, y-r*.55+14], fill=(255, 255, 255, 230))
def bg(t):
    im = BG.copy(); off = int((t*46) % 600)
    crop = BUB.crop((0, 600-off, W, 600-off+H)); im.paste(crop, (0, 0), crop)
    d = ImageDraw.Draw(im, 'RGBA'); a = (t*40) % 360
    d.arc([W-300, H-420, W-40, H-160], a, a+270, fill=(255, 255, 255, 170), width=10)
    d.arc([40, 240, 220, 420], -a, -a+240, fill=(255, 255, 255, 140), width=8)
    return im

# ---------- text sprites with auto-fit (long handles/titles shrink, never overflow)
def text_sprite(s, size, fill=INK, stroke=0, stroke_fill=INK, max_w=None):
    s = str(s)
    while True:
        f = F(size); tmp = Image.new('RGBA', (10, 10)); d = ImageDraw.Draw(tmp)
        bb = d.textbbox((0, 0), s, font=f, stroke_width=stroke)
        if max_w is None or bb[2]-bb[0] <= max_w or size <= 20:
            break
        size = int(size * max_w / (bb[2]-bb[0])) - 1
    pad = stroke + 6
    im = Image.new('RGBA', (bb[2]-bb[0]+pad*2, bb[3]-bb[1]+pad*2), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad-bb[0], pad-bb[1]), s, font=f, fill=fill,
                            stroke_width=stroke, stroke_fill=stroke_fill)
    return im
def sticker(s, size, bgc=YEL, fg=INK, max_w=940):
    t = text_sprite(s, size, fg, max_w=max_w-56)
    w, h = t.size[0]+56, t.size[1]+34
    im = Image.new('RGBA', (w+10, h+10), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([10, 10, w+9, h+9], 26, fill=INK+(255,))
    d.rounded_rectangle([0, 0, w-1, h-1], 26, fill=bgc+(255,), outline=INK+(255,), width=4)
    im.alpha_composite(t, (28, 17)); return im
def pill(s, size=44):
    t = text_sprite(s, size, INK, max_w=620); w, h = t.size[0]+52, t.size[1]+28
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w-1, h-1], h//2, fill=WHITE+(255,), outline=INK+(255,), width=4)
    im.alpha_composite(t, (26, 14)); return im
def step_pill(num, s, size=50):
    t = text_sprite(s, size, INK, max_w=740); n = text_sprite(num, 54, WHITE)
    w, h = 900, max(t.size[1], n.size[1])+36
    im = Image.new('RGBA', (w+10, h+10), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([10, 10, w+9, h+9], 34, fill=INK+(255,))
    d.rounded_rectangle([0, 0, w-1, h-1], 34, fill=WHITE+(255,), outline=INK+(255,), width=4)
    d.ellipse([22, 18, 100, 96], fill=CORAL+(255,), outline=INK+(255,), width=4)
    im.alpha_composite(n, (22+(78-n.size[0])//2, 18+(78-n.size[1])//2))
    im.alpha_composite(t, (126, (h-t.size[1])//2)); return im
def starburst(s, size=54, bgc=CORAL):
    t = text_sprite(s, size, WHITE); R = max(t.size)//2 + 46
    im = Image.new('RGBA', (R*2, R*2), (0, 0, 0, 0)); d = ImageDraw.Draw(im); pts = []
    for i in range(24):
        ang = i*math.pi/12; r = R-4 if i % 2 == 0 else R*.78
        pts.append((R+r*math.cos(ang), R+r*math.sin(ang)))
    d.polygon(pts, fill=bgc+(255,), outline=INK+(255,), width=4)
    im.alpha_composite(t, ((R*2-t.size[0])//2, (R*2-t.size[1])//2)); return im
def paste_pop(base, spr, x, y, k, rot=0):
    if k <= 0: return
    s = max(.01, ease_back(k)); w, h = max(1, int(spr.size[0]*s)), max(1, int(spr.size[1]*s))
    r = spr.resize((w, h), Image.LANCZOS)
    if rot: r = r.rotate(rot*(1-ease_out(k)), resample=Image.BICUBIC, expand=True)
    base.paste(r, (int(x), int(y)), r)
def slide_in(base, spr, x, y, k, dx=0, dy=0):
    if k <= 0: return
    e = ease_out(k); base.paste(spr, (int(x+dx*(1-e)), int(y+dy*(1-e))), spr)

# ---------- media prep: flashback clips/images, avatar slot
VIDEO_EXT = ('.mp4', '.mov', '.webm', '.m4v')
def cover(im, w=W, h=H):
    im = im.convert('RGB'); s = max(w/im.size[0], h/im.size[1])
    im = im.resize((int(im.size[0]*s)+1, int(im.size[1]*s)+1), Image.LANCZOS)
    x, y = (im.size[0]-w)//2, (im.size[1]-h)//2
    return im.crop((x, y, x+w, y+h))
def placeholder_scene(i, accent):
    """Designed fallback when a moment has no media: gradient + sun + hills."""
    palettes = [((255, 150, 90), (255, 205, 40)), ((70, 60, 160), CORAL),
                ((40, 160, 190), (140, 224, 196))]
    top, sun = palettes[i % 3]
    im = Image.new('RGB', (W, H)); px = im.load()
    for y in range(H):
        k = y/H
        c = tuple(int(top[j]*(1-k) + (16, 24, 32)[j]*k) for j in range(3))
        for x in range(W): px[x, y] = c
    d = ImageDraw.Draw(im, 'RGBA')
    d.ellipse([W//2-260, 520, W//2+260, 1040], fill=sun+(255,))
    for j, (yy, col) in enumerate([(1080, (20, 90, 80)), (1220, (14, 60, 60))]):
        pts = [(0, H)] + [(x, yy + 90*math.sin(x/210 + j*2 + i)) for x in range(0, W+1, 40)] + [(W, H)]
        d.polygon(pts, fill=col+(255,))
    return im.filter(ImageFilter.GaussianBlur(1.2))

class Media:
    """One flashback slot: video frames, a still (slow push-in), or fallback."""
    def __init__(self, path, i, accent, tmp):
        self.kind, self.frames, self.still = 'fallback', [], None
        self.audio_path = None
        if path and regular_file(path, 500_000_000):
            if path.lower().endswith(VIDEO_EXT):
                d = os.path.join(tmp, f'fb{i}'); os.makedirs(d, exist_ok=True)
                vf = (f'fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,'
                      f'crop={W}:{H}')
                r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', path,
                                    '-t', '4', '-vf', vf, '-q:v', '4',
                                    os.path.join(d, 'f%04d.jpg')], capture_output=True, timeout=180)
                self.frames = sorted(glob.glob(os.path.join(d, 'f*.jpg')))
                if self.frames:
                    self.kind, self.audio_path = 'video', path
            elif path.lower().endswith(IMAGE_EXT) and regular_file(path, 50_000_000):
                try:
                    self.still = cover(Image.open(path)); self.kind = 'image'
                except Exception as e:
                    print(f'WARN: moment {i+1} media unreadable ({e}); using fallback',
                          file=sys.stderr)
        if self.kind == 'fallback':
            self.still = placeholder_scene(i, accent)
            if path:
                print(f'WARN: moment {i+1} media missing/unusable: {path}', file=sys.stderr)
    def frame(self, lt):
        if self.kind == 'video':
            idx = min(len(self.frames)-1, int(lt*FPS))
            return Image.open(self.frames[idx]).convert('RGB')
        # still: gentle 1.00 -> 1.06 push-in so it doesn't feel frozen
        s = 1.0 + 0.06*clamp(lt/4)
        big = self.still.resize((int(W*s), int(H*s)), Image.LANCZOS)
        x, y = (big.size[0]-W)//2, (big.size[1]-H)//2
        return big.crop((x, y, x+W, y+H))

class Avatar:
    """Optional avatar slot: video loop / still in a medallion, else orb."""
    def __init__(self, path, accent, tmp):
        self.frames, self.accent = [], accent
        if path and regular_file(path, 500_000_000):
            if path.lower().endswith(VIDEO_EXT):
                d = os.path.join(tmp, 'avatar'); os.makedirs(d, exist_ok=True)
                # Alpha VP9 (the format Muse hands out) MUST be decoded with
                # libvpx-vp9: ffmpeg's default VP9 decoder drops the alpha
                # plane and bakes the transparent surround as opaque purple,
                # turning the white medallion disc purple in every scene.
                dec = ['-c:v', 'libvpx-vp9'] if path.lower().endswith('.webm') else []
                r = subprocess.run(['ffmpeg', '-y', '-v', 'error', *dec, '-i', path, '-t', '12',
                                '-vf', 'fps=24,scale=640:640:force_original_aspect_ratio=increase,crop=640:640,format=rgba',
                                os.path.join(d, 'a%04d.png')], capture_output=True, timeout=180)
                self.frames = [Image.open(p).convert('RGBA')
                               for p in sorted(glob.glob(os.path.join(d, 'a*.png')))[:288]]
                if not self.frames:
                    warn_loud(f'avatar video extraction failed ({path}); '
                              'using orb fallback. Check ffmpeg is installed '
                              'and built with libvpx-vp9 for .webm avatars.')
                elif path.lower().endswith('.webm') and \
                        all(f.split()[3].getextrema()[0] == 255 for f in self.frames):
                    warn_loud('avatar .webm decoded with NO transparency. If this '
                              'avatar should have a transparent background, alpha '
                              'was lost (medallion will show a baked-in background '
                              'colour). Ensure ffmpeg has libvpx-vp9; if the avatar '
                              'is genuinely opaque, ignore this warning.')
            elif path.lower().endswith(IMAGE_EXT) and regular_file(path, 50_000_000):
                try:
                    im = Image.open(path).convert('RGBA')
                    s = 640/max(im.size)
                    im = im.resize((int(im.size[0]*s), int(im.size[1]*s)), Image.LANCZOS)
                    canvas = Image.new('RGBA', (640, 640), (0, 0, 0, 0))
                    canvas.alpha_composite(im, ((640-im.size[0])//2, (640-im.size[1])//2))
                    self.frames = [canvas]
                except Exception as e:
                    print(f'WARN: avatar unreadable ({e}); using orb fallback', file=sys.stderr)
        elif path:
            print(f'WARN: avatar path not found: {path}; using orb fallback', file=sys.stderr)
    def _orb(self, sz, t):
        im = Image.new('RGBA', (sz, sz), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        a = self.accent
        for r in range(sz//2, 0, -4):  # radial-ish gloss
            k = r/(sz//2)
            c = tuple(int(WHITE[j]*(1-k)**2 + a[j]*(1-(1-k)**2)) for j in range(3))
            d.ellipse([sz//2-r, sz//2-r, sz//2+r, sz//2+r], fill=c+(255,))
        d.ellipse([sz*.22, sz*.14, sz*.48, sz*.34], fill=(255, 255, 255, 190))
        # sparkle that twinkles with t
        cx, cy, R = sz*.68, sz*.30, sz*(.10+.02*math.sin(t*3.1))
        pts = []
        for i in range(8):
            ang = i*math.pi/4; r = R if i % 2 == 0 else R*.32
            pts.append((cx+r*math.cos(ang), cy+r*math.sin(ang)))
        d.polygon(pts, fill=(255, 255, 255, 240))
        return im
    def paste(self, base, t, size, x, y, k=1.0, offset=0.0, bob_amp=0):
        if k <= 0: return
        s = max(.01, ease_back(k)); sz = max(1, int(size*s))
        if sz < 28: return
        bob = int(bob_amp*math.sin(t*2.4)) if bob_amp else 0
        med = Image.new('RGBA', (sz+16, sz+16), (0, 0, 0, 0)); d = ImageDraw.Draw(med)
        d.ellipse([8, 8, sz+15, sz+15], fill=INK+(255,))
        d.ellipse([0, 0, sz-1, sz-1], fill=WHITE+(255,), outline=INK+(255,),
                  width=max(4, sz//90))
        if self.frames:
            idx = int(((t+offset) % (len(self.frames)/24))*24) % len(self.frames) \
                if len(self.frames) > 1 else 0
            inner = self.frames[idx].resize((sz, sz), Image.LANCZOS)
        else:
            inner = self._orb(sz, t+offset)
        mask = Image.new('L', (sz, sz), 0)
        ImageDraw.Draw(mask).ellipse([6, 6, sz-7, sz-7], fill=255)
        med.paste(inner, (0, 0),
                  Image.composite(inner.split()[3], Image.new('L', (sz, sz), 0), mask))
        ImageDraw.Draw(med).ellipse([0, 0, sz-1, sz-1], outline=INK+(255,),
                                    width=max(4, sz//90))
        base.paste(med, (int(x-sz/2), int(y-sz+bob)), med)

def qr_card(url):
    card = Image.new('RGBA', (386, 386), (0, 0, 0, 0)); d = ImageDraw.Draw(card)
    d.rounded_rectangle([10, 10, 385, 385], 32, fill=INK+(255,))
    d.rounded_rectangle([0, 0, 375, 375], 32, fill=WHITE+(255,), outline=INK+(255,), width=4)
    try:
        import qrcode
        q = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
        q.add_data(url); q.make(fit=True)
        qim = q.make_image(fill_color=INK, back_color='white').convert('RGBA') \
               .resize((330, 330), Image.NEAREST)
        card.alpha_composite(qim, (23, 23))
    except ImportError:
        warn_loud('qrcode is NOT installed: the end card shows "LINK IN BIO" '
                  'text instead of a scannable QR code. Do not publish this '
                  'render. Fix: pip install -r requirements.txt, then re-render.')
        for j, line in enumerate(['LINK', 'IN', 'BIO']):
            t = text_sprite(line, 92)
            card.alpha_composite(t, ((376-t.size[0])//2, 52+j*104))
    return card

def write_share_pack(cfg, outdir):
    """Ready-to-paste share pack: text file + QR cards. Posts nothing."""
    os.makedirs(outdir, exist_ok=True)
    sp = cfg.get('share_pack') or {}
    url = cfg.get('qr_url', 'https://muse.ai/')
    lines = [f"{cfg.get('handle','')} {cfg.get('year',2026)} Wrapped — share pack",
             'Nothing here posts or sends itself. Approve each piece first.', '',
             'CAPTION', sp.get('caption') or '(agent: draft in the user voice, max 5 hashtags)',
             'Reminder: add Instagram AI label if the Reel needs one.', '',
             'STORY ADD YOURS', sp.get('add_yours') or 'Add yours: your 2026 Wrapped', '',
             'COMMENT KEYWORD: REWIND', 'DM reply:', sp.get('rewind_dm') or url, '',
             'BIO LINK (set before posting)', sp.get('bio_link') or url, '',
             'QR cards: qr-story.png (1080x1920), qr-square.png (1080x1080)']
    with open(os.path.join(outdir, 'share-pack.txt'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    for name, (w, h) in [('qr-story.png', (1080, 1920)), ('qr-square.png', (1080, 1080))]:
        im = (bg(2.0).resize((w, h)) if (w, h) != (W, H) else bg(2.0)).convert('RGBA')
        title = text_sprite('GET YOURS WITH MUSE', 72 if h > w else 64, max_w=w-128)
        im.alpha_composite(title, (64, 96))
        sub = text_sprite(cfg.get('identity', ''), 44, max_w=w-128)
        im.alpha_composite(sub, (64, 196))
        qr = qr_card(url).resize((640, 640), Image.NEAREST)
        im.alpha_composite(qr, ((w-640)//2, (h-640)//2))
        foot = text_sprite('Scan on another screen', 40, max_w=w-128)
        im.alpha_composite(foot, (64, h-140))
        im.convert('RGB').save(os.path.join(outdir, name))
    print('share pack ->', outdir)

# ---------- scenes
class Reel:
    def __init__(self, cfg, tmp):
        self.c = cfg
        self.accent = hexcol(cfg.get('accent', ''), CORAL)
        self.year = str(cfg.get('year', 2026))
        self.monthly = (list(cfg['monthly_counts']) + [0]*12)[:12]
        self.peak = max(range(12), key=lambda i: self.monthly[i])
        self.moments = (list(cfg['top_moments']) + [{}]*3)[:3]
        self.media = [Media(m.get('media'), i, self.accent, tmp)
                      for i, m in enumerate(self.moments)]
        self.avatar = Avatar(cfg.get('avatar'), self.accent, tmp)
        self.qr = qr_card(cfg.get('qr_url', 'https://muse.ai/'))
    def footer(self, im, dark=False):
        txt = self.c.get('footer')
        if not txt: return
        c = WHITE if dark else INK; d = ImageDraw.Draw(im)
        d.text((64, H-72), txt, font=F(27), fill=c)
        d.text((W-64, H-72), self.year, font=F(27), fill=c, anchor='ra')
    def scene1(self, t):
        c = self.c; im = bg(t)
        slide_in(im, text_sprite(f'{self.year} WRAPPED', 76, max_w=950), 64, 80,
                 seg(t, 0, .45), dx=-560)
        paste_pop(im, sticker(c['identity'], 58), 64, 192, seg(t, .25, .75), rot=-6)
        if c.get('identity_evidence'):
            slide_in(im, text_sprite(c['identity_evidence'], 36, max_w=950), 64, 318,
                     seg(t, .6, 1.0), dy=40)
        total = int(c['total'])
        k = seg(t, .45, 1.7); n = int(round(total*ease_out(k)))
        pop = 1 + .06*math.sin(clamp(seg(t, 1.7, 2.1))*math.pi) if t > 1.7 else 1
        for spr, ox, oy in [(text_sprite(str(n), 300, INK, 10, INK, max_w=950), 14, 14),
                            (text_sprite(str(n), 300, WHITE, 10, INK, max_w=950), 0, 0)]:
            r = spr.resize((int(spr.size[0]*pop), int(spr.size[1]*pop)),
                           Image.LANCZOS) if pop != 1 else spr
            im.paste(r, (52+ox, 452+oy), r)
        slide_in(im, text_sprite(f"{c.get('total_label','STORIES')} · {c['handle']}",
                                 54, max_w=950), 64, 838, seg(t, 1.1, 1.55), dy=70)
        for j, p in enumerate(c.get('pills', [])[:2]):
            paste_pop(im, pill(p), 64, 946+j*108, seg(t, 1.5+j*.25, 1.95+j*.25),
                      rot=5 if j == 0 else -5)
        ss = c.get('surprise_stat') or {}
        if ss.get('value') and ss.get('label'):
            paste_pop(im, pill(f"{ss['value']} {ss['label']}", 40), 64, 1162,
                      seg(t, 2.0, 2.45), rot=-3)
        self.avatar.paste(im, t, 540, 790, 1520, k=seg(t, 1.85, 2.4), offset=0.6, bob_amp=6)
        lines = c.get('closing_lines', ['', ''])
        slide_in(im, text_sprite(lines[0], 72, max_w=950), 64, 1568, seg(t, 2.5, 2.95), dy=80)
        if len(lines) > 1:
            slide_in(im, text_sprite(lines[1], 86, WHITE, stroke=3, stroke_fill=INK,
                                     max_w=950), 58, 1662, seg(t, 2.75, 3.25), dy=80)
        self.footer(im); return im
    def flashback(self, t):
        i = min(2, int(t//4)); lt = t - i*4
        im = self.media[i].frame(lt)
        d = ImageDraw.Draw(im, 'RGBA')
        d.rectangle([0, 0, W, 252], fill=(10, 16, 24, 255))
        d.rectangle([0, 1380, W, H], fill=(10, 16, 24, 255))
        for k in range(3):
            x0 = 64 + k*326
            d.rounded_rectangle([x0, 52, x0+302, 74], 11, fill=(255, 255, 255, 70))
            fill = 1 if k < i else (clamp(lt/4) if k == i else 0)
            if fill > 0:
                d.rounded_rectangle([x0, 52, x0+max(22, 302*fill), 74], 11,
                                    fill=(YEL if k == i else WHITE)+(255,))
        paste_pop(im, sticker(f'TOP 3 MOMENTS · 0{i+1}/03', 42), 64, 104,
                  seg(lt, 0, .4), rot=-5)
        badge = starburst(f'0{i+1}', 58, self.accent).rotate((lt*36) % 360,
                                    resample=Image.BICUBIC, expand=False)
        if lt > .2:
            s = ease_back(seg(lt, .2, .6))
            r = badge.resize((max(1, int(badge.size[0]*s)),
                              max(1, int(badge.size[1]*s))), Image.LANCZOS)
            im.paste(r, (W-64-r.size[0], 96), r)
        m = self.moments[i]
        slide_in(im, text_sprite(m.get('month', ''), 96,
                                 self.accent if i == 0 else YEL, stroke=2, max_w=700),
                 64, 1412, seg(lt, .1, .5), dx=-300)
        slide_in(im, text_sprite(m.get('title', ''), 70, WHITE, stroke=2, max_w=950),
                 64, 1524, seg(lt, .3, .75), dx=-760)
        slide_in(im, text_sprite(m.get('sub', ''), 48, WHITE, max_w=950),
                 64, 1632, seg(lt, .55, .95), dy=50)
        if i < 2:
            self.avatar.paste(im, lt, 250, 945, 1846, k=seg(lt, .7, 1.15),
                              offset=1.4+i*1.7, bob_amp=4)
        self.footer(im, dark=True); return im
    def scene3(self, t):
        im = bg(t+16); d = ImageDraw.Draw(im, 'RGBA')
        slide_in(im, text_sprite('YOUR YEAR', 92, max_w=700), 64, 88, seg(t, 0, .4), dx=-600)
        slide_in(im, text_sprite('BY MONTH', 92, max_w=700), 64, 192, seg(t, .15, .55), dx=-600)
        paste_pop(im, sticker(self.c.get('total_label', 'STORIES'), 48), 64, 326,
                  seg(t, .4, .85), rot=-4)
        self.avatar.paste(im, t, 320, 880, 470, k=seg(t, .5, 1.0), offset=2.6, bob_amp=5)
        base_y, top_y, bw = 1300, 620, 60
        group_w = 3*bw + 2*18; gap = (W-128-4*group_w)/3
        vmax = max(self.monthly) or 1
        for j, v in enumerate(self.monthly):
            q, r = j//3, j % 3
            x = 64 + q*(group_w+gap) + r*(bw+18)
            k = ease_out(seg(t, .75+j*.09, 1.45+j*.09))
            hgt = (base_y-top_y)*(v/vmax)*k; peak = (j == self.peak)
            pulse = 1 + .04*math.sin((t-2.2)*6) if peak and 2.2 < t < 3.2 else 1
            col = self.accent if peak else (0, 150, 190)
            if hgt > 4:
                hh = int(hgt*pulse)
                d.rounded_rectangle([int(x), base_y-hh, int(x)+bw, base_y],
                                    min(16, hh//2), fill=col+(255,),
                                    outline=INK+(255,), width=3)
            if peak and k > .6:
                d.text((x+bw/2, base_y-hgt*pulse-96), str(v), font=F(76),
                       fill=INK, anchor='ma')
        d.line([52, base_y, W-52, base_y], fill=INK, width=6)
        for q in range(4):
            cx = 64 + q*(group_w+gap) + group_w/2
            d.text((cx, base_y+26), f'Q{q+1}', font=F(42), fill=INK, anchor='ma')
        paste_pop(im, starburst('PEAK!', 44, self.accent), 560, 520, seg(t, 2.0, 2.45), rot=8)
        lines = self.c.get('peak_lines') or [f'{MONTH_NAMES[self.peak]} ran', 'the year.']
        slide_in(im, text_sprite(lines[0], 92, WHITE, stroke=3, stroke_fill=INK,
                                 max_w=950), 64, 1468, seg(t, 2.5, 2.95), dy=80)
        if len(lines) > 1:
            slide_in(im, text_sprite(lines[1], 92, WHITE, stroke=3, stroke_fill=INK,
                                     max_w=950), 64, 1582, seg(t, 2.75, 3.2), dy=80)
        if self.c.get('footnote'):
            slide_in(im, text_sprite(self.c['footnote'], 34, max_w=950), 64, 1736,
                     seg(t, 3.1, 3.5), dy=40)
        self.footer(im); return im
    def scene4(self, t):
        im = bg(t+21)
        slide_in(im, text_sprite('GET YOURS', 124, max_w=950), 64, 76, seg(t, 0, .4), dx=-700)
        slide_in(im, text_sprite('WITH MUSE', 124, WHITE, stroke=3, stroke_fill=INK,
                                 max_w=950), 64, 214, seg(t, .15, .55), dx=-760)
        paste_pop(im, sticker('YOUR AVATAR · YOUR YEAR', 46), 64, 374,
                  seg(t, .45, .9), rot=-4)
        steps = ['Tap the link in bio', 'Copy the prompt there', 'Paste into your Muse']
        for j, s in enumerate(steps):
            paste_pop(im, step_pill(str(j+1), s), 64, 500+j*138,
                      seg(t, .8+j*.3, 1.25+j*.3), rot=2 if j % 2 else -2)
        paste_pop(im, self.qr, 64, 952, seg(t, 1.9, 2.35), rot=2)
        slide_in(im, text_sprite('Scan on another screen', 38, max_w=500), 64, 1362,
                 seg(t, 2.3, 2.7), dy=40)
        slide_in(im, text_sprite('or screenshot for later', 38, max_w=500), 64, 1414,
                 seg(t, 2.45, 2.85), dy=40)
        self.avatar.paste(im, t, 500, 760, 1470, k=seg(t, 1.7, 2.2), offset=0.2, bob_amp=6)
        slide_in(im, text_sprite('Instagram never gave you', 66, max_w=950), 64, 1548,
                 seg(t, 2.7, 3.1), dy=70)
        slide_in(im, text_sprite('a Wrapped. Muse can.', 76, WHITE, stroke=3,
                                 stroke_fill=INK, max_w=950), 64, 1636,
                 seg(t, 2.95, 3.4), dy=70)
        self.footer(im); return im
    def frame(self, gt):
        if gt < 4: return self.scene1(gt)
        if gt < 16: return self.flashback(gt-4)
        if gt < 21: return self.scene3(gt-16)
        return self.scene4(gt-21)

def main():
    global FONT
    ap = argparse.ArgumentParser()
    ap.add_argument('config'); ap.add_argument('-o', '--out', default='wrapped-reel.mp4')
    ap.add_argument('--stills', help='directory: write 6 contact stills instead of video')
    ap.add_argument('--share-pack', help='directory: also write share-pack.txt + QR cards')
    a = ap.parse_args()
    if not regular_file(a.config, 1_000_000): raise SystemExit('config must be a regular file <=1MB')
    if not a.stills and not a.out.lower().endswith('.mp4'): raise SystemExit('output must end in .mp4')
    with open(a.config, encoding='utf-8') as fh: cfg = validate_config(json.load(fh))
    base = os.path.dirname(os.path.abspath(a.config))
    for key in ('avatar', 'font_path'):
        if cfg.get(key) and not os.path.isabs(cfg[key]):
            cfg[key] = os.path.join(base, cfg[key])
    for m in cfg.get('top_moments', []):
        if m.get('media') and not os.path.isabs(m['media']):
            m['media'] = os.path.join(base, m['media'])
    FONT = find_font(cfg)
    if a.share_pack: write_share_pack(cfg, a.share_pack)
    with tempfile.TemporaryDirectory(prefix='ig-wrapped-') as tmp:
        reel = Reel(cfg, tmp)
        if a.stills:
            os.makedirs(a.stills, exist_ok=True)
            for name, gt in [('s1', 3.6), ('fb1', 6.0), ('fb2', 10.0), ('fb3', 14.0),
                             ('bars', 19.8), ('end', 25.2)]:
                reel.frame(gt).save(os.path.join(a.stills, f'{name}.jpg'), quality=90)
            print('stills ->', a.stills); return
        import make_audio
        wav = os.path.join(tmp, 'audio.wav')
        make_audio.build([m.audio_path or '-' for m in reel.media], wav)
        cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
               '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-i', wav,
               '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'veryfast',
               '-crf', '20', '-pix_fmt', 'yuv420p', '-r', str(FPS),
               '-c:a', 'aac', '-b:a', '128k', '-shortest',
               '-movflags', '+faststart', a.out]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        total = int(25.5*FPS)
        for i in range(total):
            p.stdin.write(reel.frame(i/FPS).tobytes())
            if i % 150 == 0: print(i, '/', total, flush=True)
        p.stdin.close(); err = p.stderr.read().decode()
        if p.wait() != 0:
            print(err[-1500:], file=sys.stderr); raise SystemExit('ffmpeg failed')
        print(a.out, os.path.getsize(a.out), 'bytes')

if __name__ == '__main__':
    main()
