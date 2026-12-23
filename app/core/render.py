"""Animated reel with voiceover. Skill shown changes every day."""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import math
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import httpx
import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.core.log import log
from app.core.telegram import _env

W, H, FPS = 720, 1280, 30
VOICE = "en-US-AndrewNeural"
BACKUP_VOICE = "en_US-ryan-medium"
GEMINI_MODEL = "gemini-3.8-flash-tts"
GEMINI_VOICE = "Fenrir"  # excitable; try "Puck" for upbeat
HOOK = ""
# name, request, result (all from the sales page examples)
SKILLS = [
    ("Brand Kit", "Make a brand kit for my candle shop.", "6-page brand kit"),
    ("Ebook", "Make a short ebook about meal prep for busy people.", "12-page ebook"),
    ("Thumbnails", "Make 3 thumbnails for my plant video.", "3 thumbnails"),
    ("Cafe Menu", "Turn our list into a warm, vintage cafe menu.", "2-sided menu"),
    ("Picture Book", "Write a bedtime picture book for ages 3 to 6.", "14-page picture book"),
    ("Pinterest Pins", "Make 10 pins for my ebook.", "10 pins"),
]
SKILL = SKILLS[0]


ACCENTS = [(70, 214, 208), (255, 184, 76), (167, 139, 250), (96, 205, 120), (255, 120, 150)]
HEAD_WALL, HEAD_SKILL, HEAD_END = "And you get...", "Try a Skill instead", "Want the link?"


def dim(colour):
    return tuple(int(v * 0.42) for v in colour)


def pick(options, offset=0):
    return options[(dt.date.today().toordinal() + offset) % len(options)]


def font(s, b=True):
    name = "Poppins-Bold.ttf" if b else "Poppins-Regular.ttf"
    path = Path("output/fonts") / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        r = httpx.get("https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/" + name,
                      timeout=60)
        r.raise_for_status()
        path.write_bytes(r.content)
    return ImageFont.truetype(str(path), s)


TEAL=(70,214,208);WHITE=(245,245,248);GREY=(130,132,142);RED=(230,80,110);CARD=(30,31,38)
glow=Image.new("RGB",(W,H),(6,6,9))
ImageDraw.Draw(glow).ellipse([60,120,660,860],fill=(38,40,50))
BG=glow.filter(ImageFilter.GaussianBlur(160))
def ease(x): x=min(max(x,0),1); return 1-(1-x)**3
def pop(x): x=min(max(x,0),1); c=1.7; return 1+(c+1)*(x-1)**3+c*(x-1)**2
def text(d,xy,s,size,col=WHITE,b=True,a="mm"): d.text(xy,s,font=font(size,b),fill=col,anchor=a)
def layer(): return Image.new("RGBA",(W,H),(0,0,0,0))
def card(d,box,fill=CARD,out=(62,64,76),r=22): d.rounded_rectangle(box,r,fill=fill,outline=out,width=2)
def place(base,l,scale=1.0,dy=0,alpha=1.0,angle=0):
    if alpha<=0 or scale<=0.05: return
    if angle: l=l.rotate(angle,resample=Image.BICUBIC,center=(W/2,620))
    if scale!=1:
        s=l.resize((int(W*scale),int(H*scale)),Image.BICUBIC); l=layer()
        l.paste(s,(int((W-s.width)/2),int(620*(1-scale))))
    if dy: n=layer(); n.paste(l,(0,int(dy))); l=n
    if alpha<1: l.putalpha(l.getchannel("A").point(lambda v:int(v*alpha)))
    base.paste(l,(0,0),l)
def title(img,s,t,y=250,col=WHITE,size=58):
    l=layer(); text(ImageDraw.Draw(l),(W/2,y),s,size,col)
    place(img,l,dy=40*(1-ease(t/.35)),alpha=ease(t/.3))
def caption(img,s,t,dur):
    words=s.split(); d=ImageDraw.Draw(img); f=font(34)
    i=min(int(t/(dur*.75)*len(words)),len(words)-1)
    start=(i//4)*4; chunk=words[start:start+4]
    x=(W-d.textlength(" ".join(chunk),font=f))/2
    for k,w in enumerate(chunk):
        d.text((x,1040),w,font=f,fill=TEAL if start+k==i else (WHITE if start+k<i else GREY),anchor="lm")
        x+=d.textlength(w+" ",font=f)
def typed(s,t,speed): return s[:max(0,int(t*speed))]

def s1(img,t):
    for i,line in enumerate(textwrap.wrap(HOOK,20)[:4]): title(img,line,t-i*.1,150+i*65,TEAL if i else WHITE,46)
    l=layer(); d=ImageDraw.Draw(l); card(d,[60,450,660,800])
    lines=["Act as an expert designer and","create a brand identity for my","business. Include colors, fonts,","tone of voice, and also make","sure that it looks premium and..."]
    n=int(t*55)
    for i,s in enumerate(lines):
        text(d,(95,500+i*55),s[:max(0,n)],28,GREY,False,"lm"); n-=len(s)
    place(img,l,scale=.6+.4*pop(t/.5),angle=2*math.sin(t*1.5))
def s2(img,t):
    title(img,HEAD_WALL,t,250)
    l=layer(); d=ImageDraw.Draw(l); card(d,[80,360,640,930])
    off=(t*260)%48
    for i in range(12):
        y=390+i*48-off
        if 380<y<900: d.rounded_rectangle([115,y,115+[490,420,460,300][(i+int(t*260//48))%4],y+18],9,fill=(72,74,86))
    place(img,l,scale=.7+.3*pop(t/.4))
    if t>1.1:
        l=layer(); d=ImageDraw.Draw(l); card(d,[120,580,600,700],(120,28,52),RED)
        text(d,(360,640),"A WALL OF TEXT",44)
        place(img,l,scale=2-pop((t-1.1)/.35),angle=-6,alpha=ease((t-1.1)/.15))
def s3(img,t):
    title(img,HEAD_SKILL,t,250,TEAL)
    l=layer(); d=ImageDraw.Draw(l); card(d,[50,520,670,740],r=34)
    text(d,(90,565),"You type",24,GREY,False,"lm")
    n=int(max(0,t-.5)*26)
    for i,line in enumerate(textwrap.wrap(SKILL[1],24)[:3]):
        text(d,(90,620+i*44),line[:max(0,n)],34,a="lm"); n-=len(line)+1
    if t>2.8:
        d.ellipse([580,650,650,720],fill=TEAL); d.polygon([(615,665),(600,690),(630,690)],fill=(8,20,20))
    place(img,l,scale=.7+.3*pop(t/.45),angle=1.5*math.sin(t*1.8))
def s4(img,t):
    title(img,"One request.",t,200); title(img,"A finished file.",t-.2,275,TEAL,62)
    l=layer(); d=ImageDraw.Draw(l); card(d,[130,380,590,900],(240,240,244),r=20)
    d.rounded_rectangle([165,420,285,560],16,fill=(225,70,85)); text(d,(225,490),"PNG" if SKILL[0] in ("Thumbnails", "Pinterest Pins") else "PDF",36)
    text(d,(165,625),SKILL[0],44,(20,20,28),a="lm")
    text(d,(165,685),SKILL[2],28,(100,100,112),False,"lm")
    for i,w in enumerate([390,330,360]):
        d.rounded_rectangle([165,740+i*40,165+w*ease((t-.4-i*.2)/.5)+2,756+i*40],8,fill=(196,198,208))
    place(img,l,scale=pop(t/.55),angle=-3+3*ease(t/1))
    if t>1.3:
        l=layer(); d=ImageDraw.Draw(l); card(d,[180,925,540,985],dim(TEAL),TEAL,30); text(d,(360,955),"Made with a Skill",26)
        place(img,l,alpha=ease((t-1.3)/.2))
NAMES=["Ebook Builder","Printable Planner","Workbook Maker","Lead Magnet","Thumbnail Concepts","Pinterest Pins","Menu Designer","Resume Makeover","Brand Kit"]
def s5(img,t):
    n=max(1,int(25*ease(t/1.8)))
    l=layer(); text(ImageDraw.Draw(l),(W/2,250),str(n),170,TEAL); place(img,l,scale=1)
    title(img,"Claude Skills",t,385)
    d=ImageDraw.Draw(img)
    for i in range(n):
        x,y=170+(i%5)*95,470+(i//5)*78
        card(d,[x-38,y-30,x+38,y+30],dim(TEAL),TEAL,12); text(d,(x,y),str(i+1),24)
    s=NAMES[int(t*3)%len(NAMES)]
    card(d,[140,875,580,950],r=36); text(d,(360,912),s,32)
def s6(img,t):
    title(img,"All 25 for",t,330)
    l=layer(); text(ImageDraw.Draw(l),(W/2,560),"$5",300,TEAL); place(img,l,scale=pop(t/.5))
    title(img,"one-time payment",t-.5,760,size=44)
    title(img,"Needs a paid Claude plan",t-1,850,GREY,32)
def s7(img,t):
    title(img,HEAD_END,t,300,size=66)
    l=layer(); d=ImageDraw.Draw(l)
    press=1.6<t<1.85
    card(d,[130,520,590,650],dim(TEAL) if t>1.7 else dim(TEAL),TEAL,65)
    text(d,(360,585),"Link in bio",50)
    place(img,l,scale=(.95 if press else 1)*(.7+.3*pop(t/.45))*(1+.02*math.sin(t*6)))
    d=ImageDraw.Draw(img)
    x,y=640-170*ease((t-.6)/1),860-250*ease((t-.6)/1)
    d.polygon([(x,y),(x,y+52),(x+13,y+40),(x+23,y+62),(x+34,y+57),(x+24,y+36),(x+42,y+36)],fill=WHITE,outline=(0,0,0))
    text(d,(360,760),"#ad · Affiliate link",36)

def speak(text: str, path: Path) -> float:
    """Online voice first; if it keeps failing, use the offline Piper voice."""
    import edge_tts
    for wait in (5, 15):
        try:
            asyncio.run(edge_tts.Communicate(text, VOICE, rate="+8%").save(str(path)))
            break
        except Exception as e:  # noqa: BLE001 - service drops connections
            log.warning("online voice failed: %s", type(e).__name__)
            time.sleep(wait)
    else:
        offline_voice(text, path)
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", str(path)])
    return float(out)


def offline_voice(text: str, path: Path) -> None:
    voices = Path("output/voices")
    voices.mkdir(parents=True, exist_ok=True)
    model = voices / f"{BACKUP_VOICE}.onnx"
    if not model.exists():
        subprocess.run([sys.executable, "-m", "piper.download_voices", BACKUP_VOICE,
                        "--data-dir", str(voices)], check=True)
    wav = path.with_suffix(".wav")
    subprocess.run([sys.executable, "-m", "piper", "-m", str(model), "-f", str(wav)],
                   input=text.encode(), check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), str(path)],
                   check=True)


def gemini_voice(text: str, style: str, path: Path) -> None:
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{GEMINI_MODEL}:generateContent")
    body = {
        "contents": [{"role": "user", "parts": [
            {"text": text, "speech_metadata": {"style": style}}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"voice": GEMINI_VOICE}},
        },
    }
    headers = {"x-goog-api-key": _env("GEMINI_API_KEY")}
    for wait in (35, 65, 0):
        r = httpx.post(url, json=body, headers=headers, timeout=120)
        if r.status_code == 200:
            break
        log.warning("gemini voice HTTP %s: %s", r.status_code, r.text[:200])
        if r.status_code not in (429, 500, 503) or not wait:
            raise RuntimeError(f"Gemini voice HTTP {r.status_code}")
        time.sleep(wait)
    data = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
    wav = path.with_suffix(".wav")
    wav.write_bytes(base64.b64decode(data))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), str(path)],
                   check=True)


def duration(path: Path) -> float:
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                   "format=duration", "-of", "csv=p=0", str(path)])
    return float(out)


def make_voices(scenes: list, out: Path) -> list:
    """Same voice for the whole video: if Gemini fails once, redo all with the backup."""
    paths = [out / f"voice{i}.mp3" for i in range(len(scenes))]
    try:
        for (_, line, style), path in zip(scenes, paths):
            gemini_voice(line, style, path)
        log.info("voice: gemini")
        return [duration(p) for p in paths]
    except Exception as e:  # noqa: BLE001 - fall back so the day is not skipped
        log.warning("voice: using backup (%s)", e)
    return [speak(line, path) for (_, line, _), path in zip(scenes, paths)]


def render(draft: dict) -> Path:
    global HOOK, SKILL, TEAL, HEAD_WALL, HEAD_SKILL, HEAD_END
    TEAL = pick(ACCENTS)
    HEAD_WALL = pick(["And you get...", "Then this happens", "The result?"])
    HEAD_SKILL = pick(["Try a Skill instead", "Do this instead", "Just ask"], 1)
    HEAD_END = pick(["Want the link?", "Want all 25?", "Try it yourself"], 2)
    HOOK = draft["hook"]
    SKILL = SKILLS[dt.date.today().toordinal() % len(SKILLS)]
    cfg = yaml.safe_load(Path("config.yaml").read_text())["video"]
    out = Path("output/videos")
    out.mkdir(parents=True, exist_ok=True)

    curious = "curious and intriguing, like sharing a secret"
    pitch = "high energy sales pitch, excited and confident, fast paced"
    scenes = [
        (s1, HOOK, curious),
        (s2, pick(["You type a giant prompt... and get a wall of text.",
               "All that typing... and you get paragraphs.",
               "You wanted a file... you got an essay."]), curious),
        (s3, pick(["But here is the twist. With a Claude Skill, you just ask!",
               "Now watch. One simple request, with a Claude Skill.",
               "There is an easier way. Use a Claude Skill!"], 1), pitch),
        (s4, pick([f"And there it is. Your {SKILL[2]}!", f"Done! Your {SKILL[2]}.",
               f"Just like that. Your {SKILL[2]}!"]), pitch),
        (s5, pick(["And you get twenty five of these skills!",
               "That is just one. There are twenty five!"]), pitch),
        (s6, "All of them for five dollars, one time! You need a paid Claude plan.", pitch),
        (s7, pick(["Want it? The link is in my bio!",
               "Grab it from the link in my bio!"]), pitch),
    ]
    seconds_list = make_voices(scenes, out)
    timed = []
    for i, ((fn, line, _), length) in enumerate(zip(scenes, seconds_list)):
        seconds = max(length + 0.25, 2.4)
        timed.append((fn, line, int(seconds * FPS), out / f"voice{i}.mp3"))
    total = sum(n for _, _, n, _ in timed) / FPS

    inputs, chains = [], ""
    for i, (_, _, n, mp3) in enumerate(timed):
        inputs += ["-i", str(mp3)]
        chains += f"[{i + 1}:a]aresample=44100,apad,atrim=0:{n / FPS:.4f}[a{i}];"
    chains += "".join(f"[a{i}]" for i in range(len(timed)))
    chains += f"concat=n={len(timed)}:v=0:a=1[voice]"
    final = "[voice]"
    music = sorted(Path("music").glob("*.mp3"))
    if music:  # optional background track
        inputs += ["-stream_loop", "-1", "-i", str(music[0])]
        chains += (f";[{len(timed) + 1}:a]volume=0.1[bg];"
                   "[voice][bg]amix=inputs=2:duration=first:normalize=0[mix]")
        final = "[mix]"

    video = out / "reel.mp4"
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", *inputs,
         "-filter_complex", chains, "-map", "0:v", "-map", final,
         "-vf", f"scale={cfg['width']}:{cfg['height']}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)],
        stdin=subprocess.PIPE,
    )
    elapsed = 0.0
    for fn, line, n, _ in timed:
        for k in range(n):
            t = k / FPS
            img = BG.copy()
            fn(img, t)
            caption(img, line, t, n / FPS)
            ImageDraw.Draw(img).rectangle([0, 0, W * (elapsed + t) / total, 6], fill=TEAL)
            proc.stdin.write(img.tobytes())
        elapsed += n / FPS
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return video


def send_video(video: Path) -> None:
    url = f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/sendVideo"
    try:
        with video.open("rb") as f:
            r = httpx.post(url, data={"chat_id": _env("TELEGRAM_CHAT_ID")},
                           files={"video": f}, timeout=300)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Telegram upload failed: {type(e).__name__}") from None
    if r.status_code != 200:
        raise RuntimeError(f"Telegram HTTP {r.status_code}")
