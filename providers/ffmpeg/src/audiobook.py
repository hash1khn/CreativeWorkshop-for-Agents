"""What an audiobook needs besides its sound: chapter names, exact chapter times, levels and tags."""
import re

MOST_CHAPTERS = 200
RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)
KILOBITS = {"small": 32, "normal": 64, "high": 96}      # for each channel
CEILING_DB = -1.5       # room for the peaks that compression adds
SILENT_LUFS = -69.0     # the meter shows -70 for silence and for less than 0.4 seconds of sound
MOST_GAIN_DB = 30.0     # more would only bring up the noise of an almost empty recording


def read_titles(data, count):
    """The chapter names of a text file, one for each recording."""
    text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace")
    titles = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    if len(titles) != count:
        raise ValueError(f"the list has {len(titles)} chapter names, but there are {count} recordings")
    return titles


def common_rate(rates):
    """The lowest rate that players know and that keeps the sound of every recording, up to 48 kHz."""
    return next((rate for rate in RATES if rate >= max(rates)), RATES[-1])


def read_measurement(log):
    """(samples, loudness, highest peak) from what the meters print at the end."""
    samples = re.findall(r"Number of samples:\s*(\d+)", log)
    loudness = re.findall(r"^\s*I:\s*(-?[\d.]+|-?inf|nan) LUFS", log, re.MULTILINE)
    peak = re.findall(r"^\s*Peak:\s*(-?[\d.]+|-?inf|nan) dBFS", log, re.MULTILINE)
    if not samples or not int(samples[-1]):
        return 0, None, None
    level = float(loudness[-1]) if loudness else float("-inf")
    return int(samples[-1]), level if level > SILENT_LUFS else None, float(peak[-1]) if peak else None


def missing(log, samples, rate):
    """(readable, stated) seconds when a recording ends before the length that its file states, or nothing.

    FFmpeg leaves out what it cannot read and carries on, so a damaged chapter would lose its end without a word.
    """
    stated = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", log)
    if not stated or "Estimating duration from bitrate" in log:       # then the length is only a guess
        return None
    seconds = int(stated[1]) * 3600 + int(stated[2]) * 60 + float(stated[3])
    return (samples / rate, seconds) if samples / rate < seconds - 0.15 else None


def gain(loudness, target):
    """One change for the whole chapter, so that loud and quiet words keep their distance."""
    return 0.0 if loudness is None else round(min(MOST_GAIN_DB, target - loudness), 2)


def spans(samples, pause):
    """[(start, end)] in samples. The pause belongs to the chapter before it."""
    found, start = [], 0
    for number, length in enumerate(samples, 1):
        end = start + length + (pause if number < len(samples) else 0)
        found.append((start, end))
        start = end
    return found


def _tag(name, value):
    escaped = re.sub(r"([=;#\\])", r"\\\1", " ".join(value.split()))
    return f"{name}={escaped}\n"


def tags(title, author, narrator, chapters, rate):
    """The tags and chapters in the text form that FFmpeg reads. media_type 2 tells players that this is a book."""
    text = ";FFMETADATA1\n" + _tag("title", title) + _tag("album", title) + "genre=Audiobook\nmedia_type=2\n"
    if author.strip():
        text += _tag("artist", author) + _tag("album_artist", author)
    if narrator.strip():
        text += _tag("composer", narrator)      # where audiobook players look for the narrator
    for name, (start, end) in chapters:
        text += f"[CHAPTER]\nTIMEBASE=1/{rate}\nSTART={start}\nEND={end}\n" + _tag("title", name)
    return text
