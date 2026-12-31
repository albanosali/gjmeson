#!/usr/bin/env python3
"""Turns lessons.txt into published/, the folder the app downloads from.

  pip install -r tools/requirements.txt   (and ffmpeg)
  python tools/publish.py

Only missing recordings and pictures are made, so delete a file in published/ to redo it.
The version goes up only when something changed. Nothing is published if a check fails.
"""
import hashlib, io, os, re, subprocess, sys, tarfile, unicodedata, urllib.request, wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "published"
CACHE = Path(os.environ.get("GJMESON_CACHE", ROOT / ".cache"))
FORMAT = 1       # raise only together with a new app: older apps ignore newer formats
MIN_WORDS = 3    # the picture game shows three pictures
MAX_FILE = 1000000   # the app refuses larger files
APP_PICTURES = ["1f3e0", "1f50a", "1f422", "1f389", "2b50", "1f3c6"]
VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
VOICES = {"en": "en/en_US/kristin/medium/en_US-kristin-medium.onnx",
          "sq": "sq/sq_AL/edon/medium/sq_AL-edon-medium.onnx"}
EMOJI_URL = "https://registry.npmjs.org/@lobehub/fluent-emoji-3d/-/fluent-emoji-3d-1.1.0.tgz"
TAKES = 12
NORMAL, SLOW = 1.15, 1.9   # how drawn out the speech is
# Spellings the recognizer uses for the same sounds.
SAME_SOUND = {"1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six",
              "7": "seven", "8": "eight", "9": "nine", "10": "ten", "t": "tea", "i": "eye",
              "son": "sun", "shoo": "shoe", "read": "red", "im sick": "i am sick",
              "id like to buy this": "i would like to buy this", "im a grandmother": "i am a grandmother",
              "im just looking": "i am just looking", "its too expensive": "it is too expensive",
              "im tired": "i am tired", "im fine": "i am fine", "im hungry": "i am hungry",
              "im thirsty": "i am thirsty", "its hot": "it is hot", "its cold": "it is cold",
              "i dont understand": "i do not understand", "be": "bee", "blew": "blue",
              "wheres the toilet": "where is the toilet", "meet": "meat",
              "good bye": "goodbye", "grand mother": "grandmother", "tshirt": "shirt"}
_voices = {}


class Mistake(Exception):
    pass


# ------------------------------------------------------------------ reading

def rows(name):
    for number, line in enumerate((ROOT / name).read_text("utf-8").splitlines(), 1):
        if line.strip() and not line.startswith("#"):
            yield number, line


def slug(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def picture_code(text):
    """Accepts a pasted emoji, a code such as 1f34e, or the name of a PNG in pictures/."""
    if re.fullmatch(r"[a-z0-9_-]+", text):
        return text
    return "-".join(f"{ord(c):04x}" for c in text)


def read_lessons():
    topics, ids = [], set()
    for number, line in rows("lessons.txt"):
        parts = [p.strip() for p in line.lstrip("=").split("|")]
        heading = line.startswith("=")
        if len(parts) != (3 if heading else 4) or not all(parts):
            raise Mistake(f"lessons.txt line {number}: expected {3 if heading else 4} parts "
                          f"separated by |, got: {line}")
        parts[1 if heading else 0] = picture_code(parts[1 if heading else 0])
        if heading:
            if not re.fullmatch(r"[a-z0-9]+", parts[0]) or parts[0] in ids:
                raise Mistake(f"lessons.txt line {number}: topic id must be new and use only a-z, 0-9")
            ids.add(parts[0])
            topics.append((parts, []))
        elif not topics:
            raise Mistake(f"lessons.txt line {number}: a word before the first topic")
        else:
            topics[-1][1].append(parts)
    for (topic, _, _), words in topics:
        if len(words) < MIN_WORDS:
            raise Mistake(f"topic {topic}: needs at least {MIN_WORDS} words")
        for column, what in enumerate(("picture", "English text", "Albanian text")):
            values = [w[column] for w in words]
            for v in values:
                if values.count(v) > 1:
                    raise Mistake(f"topic {topic}: {what} {v} is used twice, the game would be confusing")
    return topics


# ------------------------------------------------------------------ making

def fetch(url, path):
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        urllib.request.urlretrieve(url, part)
        part.rename(path)
    return path


def make_picture(code, target):
    from PIL import Image
    own = ROOT / "pictures" / f"{code}.png"
    if own.exists():
        im = Image.open(own)
    else:
        with tarfile.open(fetch(EMOJI_URL, CACHE / "emoji.tgz")) as tar:
            names = [f"package/assets/{c}.webp" for c in
                     (code, code + "-fe0f", code.removesuffix("-fe0f"))]
            found = next((n for n in names if n in tar.getnames()), None)
            if not found:
                raise Mistake(f"no picture called {code}: use another emoji or add pictures/{code}.png")
            im = Image.open(io.BytesIO(tar.extractfile(found).read()))
    im = im.convert("RGBA")
    im.thumbnail((256, 256), Image.LANCZOS)
    # PNG rather than WebP: Android before 4.2 cannot show transparent WebP.
    im.quantize(256, method=Image.Quantize.FASTOCTREE).save(target, optimize=True)


def number(match):
    """70 becomes seventy, 25 becomes twentyfive: how the recognizer's digits are spoken."""
    ones = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
            "fifteen sixteen seventeen eighteen nineteen").split()
    tens = "twenty thirty forty fifty sixty seventy eighty ninety".split()
    n = int(match[0])
    if n > 99:
        return match[0]
    return ones[n] if n < 20 else tens[n // 10 - 2] + (ones[n % 10] if n % 10 else "")


def plain(text):
    """The sounds of a text, however it is spelled: without case, signs, digits or spaces."""
    text = re.sub(r"[^\w ]", "", text.lower()).strip()
    text = text.replace("whats ", "what is ").replace("wi fi", "wifi").replace("head ache", "headache")
    text = SAME_SOUND.get(text, text)
    return re.sub(r"\d+", number, text).replace(" ", "")


def heard(raw):
    """What a speech recognizer makes of an English recording."""
    import numpy as np
    from faster_whisper import WhisperModel
    if "ear" not in _voices:
        _voices["ear"] = WhisperModel("base.en", compute_type="int8", cpu_threads=1)
    pcm = ffmpeg(raw, "adelay=300,apad=pad_dur=0.5", "-ar", "16000", "-f", "s16le", "-")
    sound = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    parts, _ = _voices["ear"].transcribe(sound, language="en", beam_size=3)
    return plain(" ".join(p.text for p in parts))


def ffmpeg(data, filters, *output):
    return subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", "-", "-af", filters, "-ac", "1",
                           *output], input=data, check=True, capture_output=True).stdout


def speak(job):
    """Records one text. English is re-recorded until the recognizer understands it."""
    from piper_tts import PiperVoice, SynthesisConfig
    lang, text, pace, name = job
    if lang not in _voices:
        _voices[lang] = PiperVoice.load(CACHE / Path(VOICES[lang]).name)
    first, understood = None, lang != "en"
    for take in range(TAKES):
        sentence = text if text[-1] in ".?!" else text + ".!,"[take % 3]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            _voices[lang].synthesize_wav(sentence, w, SynthesisConfig(
                length_scale=pace * (1 + 0.04 * (take % 4)),
                noise_scale=0.4 + 0.05 * (take % 5), noise_w_scale=0.4))
        raw = buf.getvalue()
        first = first or raw
        if understood or heard(raw) == plain(text):
            understood = True
            break
    if not understood and name.startswith("slow_") and pace != NORMAL:
        # Slow down a clear recording at normal speed instead.
        return speak((lang, text, NORMAL, name))
    stretch = "atempo=0.7," if name.startswith("slow_") and pace == NORMAL else ""
    # Do not trim silence here: it cuts off soft first sounds such as the H in "hat".
    ffmpeg(raw if understood else first, stretch + "loudnorm=I=-16:TP=-1.5,apad=pad_dur=0.2",
           "-ar", "22050", "-b:a", "40k", "-map_metadata", "-1", str(OUT / "audio" / f"{name}.mp3"))
    return None if understood else name + " (" + text + ")"


# ------------------------------------------------------------------ publishing

def main():
    topics = read_lessons()
    speech, texts, pictures, lines = {}, {}, set(APP_PICTURES), []

    def say(prefix, lang, text, pace):
        name = f"{prefix}_{slug(text)}"
        if texts.setdefault(name, text.lower()) != text.lower():
            raise Mistake(f'"{text}" and "{texts[name]}" are too alike to tell apart, reword one')
        speech[name] = (lang, text, pace, name)
        return name

    for (topic, picture, title), words in topics:
        pictures.add(picture)
        lines.append(f"= {topic} | {picture} | {title}")
        for picture, en, sq, how in words:
            pictures.add(picture)
            say("slow", "en", en, SLOW)
            lines.append(" | ".join((picture, en, sq, how, say("en", "en", en, NORMAL)[3:],
                                     say("sq", "sq", sq, NORMAL)[3:])))
    for _, line in rows("phrases.txt"):
        key, text = [p.strip() for p in line.split("|")]
        speech["say_" + key] = ("sq", text, 1.1, "say_" + key)

    for d in ("img", "audio"):
        (OUT / d).mkdir(parents=True, exist_ok=True)
    for code in sorted(pictures):
        target = OUT / "img" / f"{code}.png"
        if not target.exists():
            make_picture(code, target)
    missing = [job for name, job in sorted(speech.items())
               if not (OUT / "audio" / f"{name}.mp3").exists()]
    unclear = []
    if missing:
        for lang in VOICES:
            for end in ("", ".json"):
                fetch(VOICE_URL + VOICES[lang] + end, CACHE / (Path(VOICES[lang]).name + end))
        with ProcessPoolExecutor(min(4, os.cpu_count())) as pool:
            unclear = [n for n in pool.map(speak, missing) if n]

    wanted = {f"img/{c}.png" for c in pictures} | {f"audio/{n}.mp3" for n in speech}
    for f in OUT.glob("*/*"):
        if f.relative_to(OUT).as_posix() not in wanted:
            f.unlink()
    (OUT / "lessons.txt").write_text("\n".join(lines) + "\n", "utf-8")

    entries = []
    for name in sorted(wanted | {"lessons.txt"}):
        data = (OUT / name).read_bytes()
        if not 0 < len(data) <= MAX_FILE:
            raise Mistake(f"{name} is {len(data)} bytes, the app accepts up to {MAX_FILE}")
        entries.append(f"{hashlib.sha256(data).hexdigest()} {len(data)} {name}")
    manifest = OUT / "manifest.txt"
    old = manifest.read_text("utf-8").splitlines() if manifest.exists() else ["gjmeson 1 0"]
    version = int(old[0].split()[2])
    if old[1:] != entries:
        version += 1
        manifest.write_text("\n".join([f"gjmeson {FORMAT} {version}"] + entries) + "\n", "utf-8")
    print(f"Version {version}: {len(topics)} topics, {sum(len(w) for _, w in topics)} words, "
          f"{len(missing)} new recordings")
    if unclear:
        print("Listen to these, the recognizer was unsure:", ", ".join(unclear))


if __name__ == "__main__":
    try:
        main()
    except Mistake as e:
        sys.exit(f"NOT PUBLISHED. {e}")
