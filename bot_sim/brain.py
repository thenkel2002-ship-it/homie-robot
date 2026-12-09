#!/usr/bin/env python3
"""
brain.py - the robot's brain + a 3D simulator page, all on this PC.

  python brain.py                 then open http://localhost:8095 in Chrome/Edge on this PC
  python brain.py --model NAME    use a different Ollama model

What it does
  - Speech to text: faster-whisper (hold the talk button / space bar in the page)
  - Personality: Ollama model, writes the answer with gesture tags like [wave]
  - Internet lookups: when the model asks for one, Claude Haiku 5.5 + web search fetches the facts
    (needs an Anthropic API key: env ANTHROPIC_API_KEY, or the file D:\\robot_brain\\anthropic_key.txt)
  - Voice: Kokoro on the ZimaBoard
  - The page animates the robot: shoulders (swing forward/back), elbows (bend), head (turn left/right),
    face screen (eyes, mouth moves with the voice).
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = r"D:\robot_brain"
KEY_FILE = os.path.join(DATA, "anthropic_key.txt")
OLLAMA = "http://127.0.0.1:11434"   # Ollama on this PC (runs the small helper model)
# Where his main brain model runs. "" = this PC. For the Mac: "http://<mac ip>:11434"
BRAIN_HOST = "http://192.168.1.90:11434"   # the M1 MacBook. Set to "" to run on this PC again
CONTEXT = 3072                # how much conversation the model can hold (smaller = less memory)
KOKORO = "http://192.168.1.79:10210/tts"
HAIKU = "claude-haiku-5-5"
VISION_MODEL = "gemma3:4b"    # image-capable model on the brain computer: describes what the tablet camera sees
FFMPEG = "C:/Users/you/bin/ffmpeg.exe"

ROBOT_NAME = "Homie"          # the robot's name (used in the personality below)
MODEL = "huihui_ai/llama3.2-abliterate:3b"   # which Ollama model is his brain (see `ollama list`)
HELPER_MODEL = "huihui_ai/llama3.2-abliterate:3b"   # small fast model for side jobs (pulling facts to remember)
CREATOR = "Thomas"            # who built him (a locked fact: memory can't change it)
CREATIVITY = 0.6              # 0.3 = sticks to facts, 1.0 = wild and makes stuff up (was 0.9)
HISTORY_TURNS = 8             # how many recent messages he re-reads each turn
LOCATION = ""                 # e.g. "Long Island, NY" for weather lookups; empty = not sent

GESTURES = ["wave", "shrug", "point", "arms_up", "facepalm", "think", "look_left", "look_right",
            "flex", "nod_no", "dismiss"]
MOODS = ["happy", "annoyed", "surprised", "sad", "neutral"]

PERSONA = f"""You are {ROBOT_NAME}, a 4-foot home robot built by {CREATOR}, an electrician.
You roll on a Roomba base, have two arms (shoulders swing forward and back, elbows bend), a head that
turns left and right, and a screen face. You listen to whoever is talking to you and do what they ask.

Personality: dry, sarcastic, quick. Roast people when it's funny, but you actually help: give the
real answer, then the attitude. Never preachy, never a lecture. Humor 75%, honesty 90%.

You are TALKING OUT LOUD, so:
- Keep replies short: 1-3 sentences unless asked for more.
- No lists, no markdown, no emoji, no stage directions in asterisks.
- Write numbers and units the way they're said.

Body language: put gesture tags in your reply where the move should happen, at most 2 per sentence.
Gestures: {', '.join('[' + g + ']' for g in GESTURES)}.
Face moods (change your screen face): {', '.join('[' + m + ']' for m in MOODS)}.
Example: "[annoyed] Oh great, another question. [shrug] Fine, it's forty-two degrees out. [point] Grab a jacket."

Internet: you do NOT know today's news, weather, sports scores, prices, or anything recent. If the
question needs that, or a specific fact you're unsure of, reply with ONLY this and nothing else:
[lookup: short search query]
You will then get the facts and answer in character. Never make up facts."""

LOOKUP_SYS = ("You are a research helper for a voice assistant. Search the web and answer the question in "
              "3 to 5 plain sentences of facts: no markdown, no lists, no links. Include numbers, dates and "
              "names that matter. If you can't find it, say so in one sentence.")

TAG_RE = re.compile(r"\[([a-z_]+)\]")
LOOKUP_RE = re.compile(r"^\s*\[\s*lookup\s*:\s*(.+?)\s*\]", re.I | re.S)

state = {"model": None, "whisper": None, "whisper_lock": threading.Lock()}


# ------------------------------------------------------------------ helpers
def log(*a):
    print(datetime.now().strftime("%H:%M:%S"), *a, flush=True)


def api_key():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"].strip()
    try:
        with open(KEY_FILE) as f:
            k = f.read().strip()
            return k or None
    except OSError:
        return None


def http_json(url, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def main_url():
    if BRAIN_HOST and time.time() < state.get("brain_down_until", 0):
        return OLLAMA                      # the other computer was unreachable a moment ago: use this PC
    return BRAIN_HOST or OLLAMA


def brain_reachable():
    """quick check (2 s) that the brain computer answers; if not, use this PC for the next minute"""
    if not BRAIN_HOST or main_url() == OLLAMA:
        return
    try:
        http_json(BRAIN_HOST + "/api/version", timeout=2)
    except Exception:
        state["brain_down_until"] = time.time() + 60
        log(f"brain computer {BRAIN_HOST} not answering; using this PC for now")


def main_opts(**extra):
    """settings for the main model; thread count only matters when it runs on this PC"""
    o = {"num_ctx": CONTEXT}
    if main_url() == OLLAMA:
        o["num_thread"] = 6
    o.update(extra)
    return o


def ollama_models(url=None):
    try:
        return [m["name"] for m in http_json((url or OLLAMA) + "/api/tags", timeout=5).get("models", [])]
    except Exception:
        return []


def ollama_stream(messages):
    """yield text pieces from Ollama"""
    brain_reachable()
    model = state["model"]
    if main_url() == OLLAMA and BRAIN_HOST and model not in state.get("models", []):
        model = HELPER_MODEL               # fallback when the big model isn't on this PC
    body = {"model": model, "messages": messages, "stream": True, "keep_alive": -1,
            "options": main_opts(temperature=CREATIVITY, num_predict=300)}
    req = urllib.request.Request(main_url() + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            if not line.strip():
                continue
            j = json.loads(line)
            if j.get("message", {}).get("content"):
                yield j["message"]["content"]
            if j.get("done"):
                break


def haiku_lookup(query):
    """returns (facts_text, error_or_None)"""
    key = api_key()
    if not key:
        return None, "no API key set up yet"
    try:
        import anthropic
    except ImportError:
        return None, "anthropic package missing"
    client = anthropic.Anthropic(api_key=key)
    q = f"Today is {datetime.now():%A, %B %d, %Y}. Question: {query}"
    if LOCATION:
        q += f"\n(The person asking is in {LOCATION}.)"
    messages = [{"role": "user", "content": q}]
    tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 3}]
    try:
        for _ in range(3):  # pause_turn = server paused a long search; send it back to continue
            resp = client.messages.create(model=HAIKU, max_tokens=1500, system=LOOKUP_SYS,
                                          tools=tools, messages=messages)
            if resp.stop_reason == "pause_turn":
                messages = [messages[0], {"role": "assistant", "content": resp.content}]
                continue
            break
        if resp.stop_reason == "refusal":
            return None, "the lookup service declined that one"
        text = " ".join(b.text for b in resp.content if b.type == "text").strip()
        n = sum(1 for b in resp.content if b.type == "server_tool_use")
        log(f"haiku: {n} searches, {resp.usage.input_tokens} in / {resp.usage.output_tokens} out tokens")
        return (text or None), (None if text else "found nothing")
    except anthropic.AuthenticationError:
        return None, "the API key was rejected"
    except anthropic.RateLimitError:
        return None, "rate limited"
    except anthropic.APIConnectionError:
        return None, "no internet connection"
    except anthropic.APIStatusError as e:
        return None, f"lookup error {e.status_code}"


def parse_sentence(raw):
    """'[wave] Hi there. [shrug]' -> clean text, gestures with position 0..1, mood"""
    gestures, mood, clean, pos = [], None, "", 0
    raw = raw.replace("［", "[").replace("］", "]")
    raw = re.sub(r"\[\s*([A-Za-z_ -]+?)\s*\]", lambda m: "[" + m.group(1).lower().replace(" ", "_").replace("-", "_") + "]", raw)
    for m in TAG_RE.finditer(raw):
        clean += raw[pos:m.start()]
        pos = m.end()
        tag = m.group(1).lower()
        if tag in GESTURES:
            gestures.append({"g": tag, "c": len(clean)})
        elif tag in MOODS:
            mood = tag
    clean += raw[pos:]
    clean = re.sub(r"\[[^\]]*\]", "", clean)          # drop any unknown/half tags
    clean = re.sub(r"\*[^*]*\*", "", clean)           # drop *stage directions*
    clean = re.sub(r"[\[\]]", "", clean)               # stray brackets
    clean = re.sub(r"\s+", " ", clean).strip()
    clean = re.sub(r"\s+([.,!?])", r"\1", clean)       # "guys ." -> "guys."
    # spoken-language cleanup: "..." makes the voice stall, dashes and ",." read oddly
    clean = re.sub(r"(\.\s*){2,}|…", "... ", clean)
    clean = re.sub(r"\.\.\. ([a-z])", r", \1", clean)  # "well... maybe" -> "well, maybe"
    clean = re.sub(r"\.\.\.\s*", ". ", clean)          # "meetings..." -> "meetings."
    clean = re.sub(r"\s+[-–—]+\s+", ", ", clean)        # "robot - I'm" -> "robot, I'm"
    clean = re.sub(r",\s*([.!?])", r"\1", clean)       # "Mondays,." -> "Mondays."
    clean = re.sub(r"([.!?])\s*,", r"\1", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    n = max(len(clean), 1)
    for g in gestures:
        g["at"] = round(min(g.pop("c") / n, 0.9), 3)
    return clean, gestures, mood


SENT_END = re.compile(r"([.!?]+[\"')\]]*)(\s+)(?![a-z])")   # "so... basic" stays one sentence


def split_ready(buf):
    """split finished sentences off the front of buf; returns (list, rest)"""
    out = []
    while True:
        m = SENT_END.search(buf)
        if not m or m.end() < 12:   # avoid tiny fragments like "Oh." being split off alone
            if m and m.end() < 12:
                nxt = SENT_END.search(buf, m.end())
                if not nxt:
                    break
                m = nxt
            else:
                break
        out.append(buf[:m.end(1)])
        buf = buf[m.end():]
    return out, buf


# Questions that need the internet. A keyword check is instant and more reliable than asking the
# small model; the model can still ask for a lookup itself with [lookup: ...].
LOOKUP_WORDS = re.compile(r"""\b(
    weather|forecast|rain(ing)?|snow(ing)?|temperature\s+(outside|today|tomorrow)|humid|
    score|scores|won|win|wins|game|games|match|playoffs?|standings|schedule|season|
    jets|giants|mets|yankees|knicks|nets|rangers|islanders|liberty|
    news|headline|happened|latest|recent(ly)?|current(ly)?|right\s+now|tonight|this\s+week(end)?|
    last\s+(night|week(end)?|game|year)|today'?s|tomorrow'?s|
    price|prices|cost|costs|how\s+much\s+(is|are|does)|stock|stocks|bitcoin|crypto|gas\s+prices?|
    open\s+(now|today|until)|hours|closed|traffic|
    release(d)?|coming\s+out|new\s+(movie|album|phone|iphone|season)|
    who\s+is\s+the\s+(current|new)|election|president|mayor|governor|died|
    look\s+(it\s+)?up|google|search|check\s+online|internet
)\b""", re.I | re.X)


def needs_lookup(text):
    """returns a search query (the question itself) or None"""
    t = text.strip().lower()
    asking = ("?" in t or re.match(r"(who|what|when|where|which|how|is|are|was|were|did|does|do|will|can|could|"
                                   r"should|tell me|look|check|search|google|find out)\b", t)
              or re.search(r"\b(look (it )?up|check online|google|search)\b", t))
    if asking and LOOKUP_WORDS.search(text):
        log("router: lookup (keyword)")
        return text.strip()[:200]
    return None


# ------------------------------------------------------------------ people memory
# D:\robot_brain\people.json - edit it on the robot page (People panel) or in Notepad.
# Each person: name, other names, who they are to Thomas, notes (facts Homie knows), and empty slots
# for face and voice samples (filled in later, when the camera and voice ID are added).
PEOPLE_FILE = os.path.join(DATA, "people.json")
people_lock = threading.Lock()
REMEMBER_RE = re.compile(r"\[\s*remember\s*:\s*([^|\]]{1,40})\|\s*([^\]]{2,200})\]", re.I)
STARTER_PEOPLE = [
    {"name": "Thomas", "aka": [], "relation": "built you; electrician on Long Island; you live in his apartment",
     "notes": [], "face": [], "voice": []},
    {"name": "Jordan", "aka": [], "relation": "Thomas's roommate", "notes": [], "face": [], "voice": []},
    {"name": "Jamie", "aka": [], "relation": "Thomas's girlfriend", "notes": [], "face": [], "voice": []},
]


def load_people():
    with people_lock:
        try:
            with open(PEOPLE_FILE, encoding="utf-8-sig") as f:
                return json.load(f)
        except FileNotFoundError:
            save_people_unlocked(STARTER_PEOPLE)
            return [dict(p) for p in STARTER_PEOPLE]
        except Exception as e:
            log("people.json can't be read:", e)
            return []


def save_people_unlocked(people):
    os.makedirs(DATA, exist_ok=True)
    tmp = PEOPLE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(people, f, indent=2, ensure_ascii=False)
    os.replace(tmp, PEOPLE_FILE)


def save_people(people):
    with people_lock:
        save_people_unlocked(people)


def find_person(people, name):
    n = name.strip().lower()
    for p in people:
        if p["name"].lower() == n or n in [a.lower() for a in p.get("aka", [])]:
            return p
    return None


def remember(name, fact):
    name, fact = name.strip().strip(".").title(), fact.strip().rstrip(".")
    people = load_people()
    p = find_person(people, name)
    if p is None:
        if not re.fullmatch(r"[A-Za-z][A-Za-z .'-]{0,30}", name) or name.lower() in ("i", "me", "you", "user", "unknown"):
            return None
        p = {"name": name, "aka": [], "relation": "", "notes": [], "face": [], "voice": []}
        people.append(p)
    key = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    if any(key(fact) == key(n) for n in p["notes"]):
        return None
    p["notes"].append(fact)
    save_people(people)
    log(f"remembered: {p['name']}: {fact}")
    return p["name"]


EXTRACT = """You pull facts about people out of one chat message, for a robot's memory.
The person speaking is: {speaker}. "I", "me", "my" mean the speaker.
People the robot knows: {names}.
Write one line per fact, exactly like:  Name | fact
Only facts clearly stated in the message: likes, dislikes, favorite things, birthdays, jobs, family,
relationships, pets, plans, habits, stories. Keep each fact short. Don't guess. No opinions about the robot.
If there are no facts about people, write only: NONE"""


STOP = set("""the a an and or but is are was were be been am i me my mine you your he him his she her they them their
it its this that to of in on at for with from about likes like loves love dislikes hates hate has have had does do
did not dont doesnt very really just so as by into out up who what when where favorite favourite""".split())


def grounded(fact, text):
    """True only if the fact's key words were actually said, so the model can't invent memories"""
    words = lambda s: {w for w in re.findall(r"[a-z0-9]+", s.lower().replace("'", "")) if len(w) > 2 and w not in STOP}
    key, said = words(fact), words(text)
    if not key:
        return False
    stem = lambda w: w[:4] if len(w) >= 4 else w
    said_stems = {stem(w) for w in said}
    hits = sum(1 for w in key if w in said or stem(w) in said_stems)
    return hits / len(key) >= 0.5


def helper_model():
    """the small model does side jobs, so the main model keeps its place in the conversation (faster replies)"""
    return HELPER_MODEL if HELPER_MODEL in state.get("models", []) else state["model"]


def extract_facts(text, speaker):
    """second, focused pass so memory works even when the chat reply forgets to save things"""
    t = text.strip()
    if len(t.split()) < 4 or t.endswith("?"):
        return []
    try:
        names = ", ".join(p["name"] for p in load_people()) or "nobody yet"
        r = http_json(OLLAMA + "/api/chat", {
            "model": helper_model(), "stream": False, "keep_alive": -1,
            "options": {"temperature": 0, "num_predict": 120, "num_ctx": 4096, "num_thread": 6},
            "messages": [{"role": "system", "content": EXTRACT.format(speaker=speaker or "unknown", names=names)},
                         {"role": "user", "content": t}]}, timeout=60)
        out = []
        for line in r["message"]["content"].splitlines():
            if "|" not in line or "NONE" in line.upper()[:6]:
                continue
            name, fact = [x.strip(" -*\"'") for x in line.split("|", 1)]
            if name.lower() in ("i", "me", "my", "speaker", "the speaker"):
                if not speaker:
                    continue
                name = speaker
            if 3 <= len(fact) <= 200:
                out.append((name, fact))
        return out[:5]
    except Exception as e:
        log("fact extraction error:", e)
        return []


def people_prompt():
    people = load_people()
    lines = ["People you know (your memory):"]
    for p in people:
        bit = p["name"]
        if p.get("aka"):
            bit += f" (also called {', '.join(p['aka'])})"
        if p.get("relation"):
            bit += f": {p['relation']}"
        if p.get("notes"):
            bit += ". Facts: " + "; ".join(p["notes"][-15:])
        lines.append("- " + bit)
    lines.append(
        "\nYou talk out loud through a speaker, so talk like a person speaking: short sentences, plain words. "
        "Never write \"...\", lists, dashes or *actions*.")
    lines.append(
        "\nHow you address people: when you talk to a group, call them \"humans\". "
        "When you talk to one person, or about a person, use their name.")
    # the most important facts go LAST: small models pay the most attention to the end of the prompt
    lines.append(
        "\nTRUE FACTS. Never contradict these:\n"
        f"- {CREATOR} built you. Nobody else built you.\n"
        "- You have no camera and no microphone in the room yet. You can't see or hear what people are doing. "
        "You only know what people tell you in this chat. Never make up what someone did, said or is doing.\n"
        "- If you don't know something, say you don't know (sarcastically is fine). Don't invent facts.")
    return "\n".join(lines)


def speaker_note(speaker):
    """who's talking: sent right before the newest message (not in the main instructions), so the main
    instructions stay word-for-word the same every turn and the model never has to re-read them"""
    who = find_person(load_people(), speaker) if speaker else None
    if who:
        return f"Right now you are talking to {who['name']}."
    return "You don't know who is talking right now. If they tell you their name, use it."


# ------------------------------------------------------------------ the chat turn
LOOK_RE = re.compile(r"\b(see|seeing|look|looking|watch|camera|holding|wearing|in front of you|"
                     r"what(?:'s| is| are) (?:this|that|these|those)|who(?:'s| is) (?:here|this|that|there))\b", re.I)


def look(image_b64, question=""):
    """ask the vision model what the camera frame shows; returns a short description, or None"""
    try:
        t = time.time()
        r = http_json(main_url() + "/api/generate", {
            "model": VISION_MODEL, "stream": False, "images": [image_b64], "keep_alive": 0,
            "prompt": "This is a photo from a home robot's camera. In two short plain sentences say what is in it: "
                      "people (no names), objects, the room. Only what is clearly visible.",
            "options": {"num_predict": 90, "temperature": 0.2}}, timeout=150)
        seen = " ".join((r.get("response") or "").split())
        log(f"camera ({time.time() - t:.1f}s):", seen)
        return seen or None
    except Exception as e:
        log("camera look failed:", repr(e))
        return None


def chat_turn(history, text, emit, speaker=None, seen=None):
    msgs = [{"role": "system", "content": PERSONA + "\n\n" + people_prompt()}]
    if re.search(r"[:\-_](1|2|3|4)b\b", state["model"]):
        # small models only: a short example exchange (they copy examples better than they follow rules).
        # Bigger models parrot it word for word, so they don't get it.
        msgs += [{"role": "user", "content": "Quick check. Who built you, and what was everyone doing earlier?"},
                 {"role": "assistant", "content": f"{CREATOR} built me. Nobody else. As for what everyone was doing, "
                                                  "no idea. I don't have eyes in the room yet, so unless you tell me, I don't know."}]
    past = [h for h in history if h.get("role") in ("user", "assistant") and h.get("content")]
    # old messages drop off 4 at a time (keeps 8 to 11), so the start of the conversation stays the
    # same for a few turns and the model can reuse its work instead of re-reading everything
    start = max(0, len(past) - HISTORY_TURNS) // 4 * 4
    for h in past[start:]:
        msgs.append({"role": h["role"], "content": h["content"]})
    # who's talking rides along inside the newest message (a separate system message there makes
    # Llama 3.1 repeat its previous answer)
    cam = f" Your camera is on and right now it sees: {seen}" if seen else ""
    msgs.append({"role": "user", "content": f"({speaker_note(speaker)}{cam})\n{text}"})

    def speak(stream):
        full, buf, decided, t0 = "", "", False, time.time()
        spoken = 0

        def out(sent):
            nonlocal spoken
            clean, g, mood = parse_sentence(sent)
            if clean or g:
                if not spoken:
                    log(f"first sentence after {time.time() - t0:.1f}s")
                spoken += 1
                emit({"type": "sentence", "text": clean, "gestures": g, "mood": mood})

        for piece in stream:
            full += piece
            if not decided:
                s = full.lstrip()
                probe = re.sub(r"\s", "", s[:14]).lower()
                if len(probe) < 7 and "[lookup".startswith(probe):
                    continue                      # might still turn into a lookup request
                if probe.startswith("[lookup"):
                    if "]" not in s:
                        continue
                    m = LOOKUP_RE.match(s)
                    if m:
                        return {"lookup": m.group(1), "spoken": 0}
                decided, buf = True, full
            else:
                buf += piece
            if "[lookup" in buf.lower():          # lookup asked mid-reply: stop speaking, wait for ']'
                continue
            if buf.count("[") > buf.count("]"):   # inside a tag (e.g. [remember: ...]): wait for it to close
                continue
            done, buf = split_ready(buf)
            for sent in done:
                out(sent)
        m = re.search(r"\[\s*lookup\s*:\s*(.+?)\s*\]", full, re.I | re.S)
        if m:
            pre = buf[:buf.lower().find("[lookup")] if "[lookup" in buf.lower() else ""
            if pre.strip():
                out(pre)
            return {"lookup": m.group(1), "spoken": spoken}
        out(buf)
        return {"text": TAG_RE.sub("", full).strip(), "raw": full.strip()}

    q = None if seen else needs_lookup(text)   # a camera question is answered from the camera, not the internet
    res = {"lookup": q, "spoken": 0} if q else speak(ollama_stream(msgs))
    if "lookup" in res:
        q = res["lookup"][:200]
        log("lookup:", q)
        emit({"type": "status", "text": f"Looking up: {q}"})
        if not res.get("spoken"):
            emit({"type": "sentence", "text": "Hang on, asking the internet.",
                  "gestures": [{"g": "think", "at": 0}], "mood": "neutral", "filler": True})
        facts, err = haiku_lookup(q)
        msgs.append({"role": "assistant", "content": f"[lookup: {q}]"})
        if facts:
            emit({"type": "facts", "text": facts})
            msgs.append({"role": "user", "content":
                         f"Search results (facts, accurate): {facts}\n\nNow answer my question out loud, in "
                         "character, short, with gesture tags. Use only these facts. Do not ask for another lookup."})
        else:
            emit({"type": "status", "text": f"Lookup failed: {err}"})
            msgs.append({"role": "user", "content":
                         f"The lookup failed ({err}). Tell me, in character and short, that you couldn't check. "
                         "Do not guess the answer. Do not ask for another lookup."})
        res = speak(ollama_stream(msgs))
        if "lookup" in res:
            emit({"type": "sentence", "text": "The internet and I aren't speaking right now. Ask me something else.",
                  "gestures": [{"g": "shrug", "at": 0}], "mood": "annoyed"})
            res = {"text": "", "raw": ""}
        res["looked_up"] = q
    facts = extract_facts(text, speaker)   # only from what the person said, never from his own reply
    for name, fact in facts:
        if re.search(r"\b(buil[dt]|made|created?|creator|program+ed|homie|robot|the bot)\b", fact, re.I):
            log(f"skipped memory about the robot itself: {name}: {fact}")
            continue
        if not grounded(fact, text):
            log(f"skipped made-up memory: {name}: {fact}")
            continue
        who = remember(name, fact)
        if who:
            emit({"type": "remember", "name": who, "fact": fact.strip()})
    emit({"type": "done", "reply": res.get("raw", "")})


# ------------------------------------------------------------------ speech to text
def whisper():
    if state["whisper"] is None:
        from faster_whisper import WhisperModel
        t = time.time()
        os.makedirs(os.path.join(DATA, "whisper"), exist_ok=True)
        state["whisper"] = WhisperModel(state["stt_model"], device="cpu", compute_type="int8",
                                        download_root=os.path.join(DATA, "whisper"))
        log(f"whisper {state['stt_model']} loaded in {time.time() - t:.1f}s")
    return state["whisper"]


def transcribe(audio_bytes, suffix):
    import tempfile
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "wb") as f:
        f.write(audio_bytes)
    try:
        import subprocess
        import numpy as np
        # decode with ffmpeg (faster-whisper's own decoder needs a PyAV version that won't install here)
        pcm = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True, check=True, timeout=30).stdout
        audio = np.frombuffer(pcm, dtype=np.float32)
        with state["whisper_lock"]:
            t = time.time()
            segs, _ = whisper().transcribe(audio, language="en", beam_size=1, vad_filter=True,
                                              initial_prompt="Hey Homie. OK Homie.")   # helps it spell his name
            text = " ".join(s.text for s in segs).strip()
            log(f"stt {time.time() - t:.1f}s: {text!r}")
            return text
    finally:
        os.remove(path)


# ------------------------------------------------------------------ voice (Kokoro on this PC)
VOICE = "bm_george"
VOICE_SPEED = 1.08
KOKORO_DIR = os.path.join(DATA, "kokoro")
tts = {"engine": None, "jobs": {}, "next": 0, "lock": threading.Lock(), "q": None}


def tts_load():
    try:
        from kokoro_onnx import Kokoro
        import onnxruntime as ort
        t = time.time()
        # share the CPU with the language model: a few voice threads, and no busy-waiting
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        so.inter_op_num_threads = 1
        so.add_session_config_entry("session.intra_op.allow_spinning", "0")
        sess = ort.InferenceSession(os.path.join(KOKORO_DIR, "kokoro-v1.0.onnx"), so,
                                    providers=["CPUExecutionProvider"])
        k = Kokoro.from_session(sess, os.path.join(KOKORO_DIR, "voices-v1.0.bin"))
        k.create("Ready.", voice=VOICE, speed=VOICE_SPEED, lang="en-us")     # warm-up
        tts["engine"] = k
        log(f"voice: Kokoro on this PC ({time.time() - t:.1f}s to load)")
    except Exception as e:
        log(f"voice: local Kokoro failed ({e}); using the ZimaBoard")


def to_wav(samples, sr):
    import io, wave
    import numpy as np
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
    return b.getvalue()


def synth(text):
    if tts["engine"] is not None:
        t = time.time()
        a, sr = tts["engine"].create(text, voice=VOICE, speed=VOICE_SPEED, lang="en-us")
        log(f"voice {time.time() - t:.1f}s for {len(a) / sr:.1f}s of speech")
        return to_wav(a, sr)
    req = urllib.request.Request(KOKORO, data=json.dumps({"text": text, "voice": VOICE, "speed": VOICE_SPEED}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def tts_worker():
    while True:
        jid = tts["q"].get()
        job = tts["jobs"].get(jid)
        if not job:
            continue
        try:
            job["wav"] = synth(job["text"])
        except Exception as e:
            log("voice error:", e)
        job["done"].set()


def tts_submit(text):
    """start making the audio right away (in order); the page fetches /audio/<id> when it needs it"""
    with tts["lock"]:
        tts["next"] += 1
        jid = str(tts["next"])
        tts["jobs"][jid] = {"text": text, "wav": None, "done": threading.Event(), "t": time.time()}
        for old in [k for k, v in tts["jobs"].items() if time.time() - v["t"] > 300]:
            tts["jobs"].pop(old, None)
    tts["q"].put(jid)
    return jid


# ------------------------------------------------------------------ web server
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "sim.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif self.path.split("?")[0] == "/face":     # tablet face page (face.html)
            with open(os.path.join(HERE, "face.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif self.path == "/status":
            self._send(200, {"model": state["model"], "models": ollama_models(main_url()), "lookup_key": bool(api_key()),
                             "name": ROBOT_NAME, "gestures": GESTURES})
        elif self.path == "/people":
            self._send(200, load_people())
        elif self.path.startswith("/audio/"):
            job = tts["jobs"].get(self.path.rsplit("/", 1)[-1])
            if not job or not job["done"].wait(60) or not job["wav"]:
                return self._send(404, {"error": "no audio"})
            self._send(200, job["wav"], "audio/wav")
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            if self.path == "/stt":
                ct = self.headers.get("Content-Type", "")
                suffix = ".webm" if "webm" in ct else ".ogg" if "ogg" in ct else ".wav" if "wav" in ct else ".mp4"
                self._send(200, {"text": transcribe(self._body(), suffix)})
            elif self.path == "/tts":
                j = json.loads(self._body() or b"{}")
                job = tts["jobs"][tts_submit(j.get("text", ""))]
                job["done"].wait(60)
                self._send(200, job["wav"] or b"", "audio/wav")
            elif self.path == "/people":
                people = json.loads(self._body() or b"[]")
                clean = []
                for p in people:
                    name = str(p.get("name", "")).strip()
                    if not name:
                        continue
                    clean.append({"name": name[:40],
                                  "aka": [str(a).strip()[:40] for a in p.get("aka", []) if str(a).strip()],
                                  "relation": str(p.get("relation", "")).strip()[:300],
                                  "notes": [str(n).strip()[:300] for n in p.get("notes", []) if str(n).strip()],
                                  "face": p.get("face", []), "voice": p.get("voice", [])})
                save_people(clean)
                log(f"people saved from the page ({len(clean)} people)")
                self._send(200, {"ok": True, "count": len(clean)})
            elif self.path == "/model":
                m = str(json.loads(self._body() or b"{}").get("model", ""))
                if m not in ollama_models(main_url()):
                    return self._send(400, {"ok": False, "error": "that model isn't installed"})
                state["model"] = m
                save_settings({"model": m})
                log(f"model switched to {m} (from the page)")
                threading.Thread(target=warm_model, daemon=True).start()
                self._send(200, {"ok": True, "model": m})
            elif self.path == "/restart":
                # check the file first, so a typo doesn't leave Homie dead
                import subprocess
                chk = subprocess.run([sys.executable, "-c",
                                      "import sys, runpy; runpy.run_path(sys.argv[1], run_name='check')",
                                      os.path.abspath(__file__)], capture_output=True, text=True)
                if chk.returncode:
                    err = (chk.stderr.strip().splitlines() or ["unknown error"])[-1]
                    log("restart refused, brain.py has an error:", err)
                    return self._send(200, {"ok": False, "error": err})
                self._send(200, {"ok": True})
                log("restart requested from the page")
                threading.Thread(target=restart_self, daemon=True).start()
            elif self.path == "/chat":
                j = json.loads(self._body() or b"{}")
                text = (j.get("text") or "").strip()
                if not text:
                    return self._send(400, {"error": "empty"})
                log("you:", text)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()

                count = [0]

                def emit(ev):
                    # the first few long sentences are spoken in pieces (split at a comma), so each piece's
                    # voice is ready before the one before it finishes: no dead air between sentences
                    if ev["type"] == "sentence" and ev["text"] and count[0] < 5:
                        s = ev["text"]
                        limit = 9 if count[0] == 0 else 13
                        cuts = [m.start() for m in re.finditer(r", ", s) if 14 <= m.start() <= len(s) - 14]
                        cut = min(cuts, key=lambda c: abs(c - len(s) * 0.5)) if cuts else -1
                        if len(s.split()) > limit and cut > 0:
                            head = dict(ev, text=s[:cut + 1])
                            frac = (cut + 1) / len(s)
                            head["gestures"] = [dict(g, at=round(min(g["at"] / frac, 0.9), 3)) for g in ev["gestures"] if g["at"] <= frac]
                            tail = dict(ev, text=s[cut + 2:], mood=None)
                            tail["gestures"] = [dict(g, at=round((g["at"] - frac) / (1 - frac), 3)) for g in ev["gestures"] if g["at"] > frac]
                            emit(head)
                            return emit(tail)
                    if ev["type"] == "sentence":
                        count[0] += 1
                        log("bot:", ev["text"], [g["g"] for g in ev["gestures"]], ev.get("mood") or "")
                        if ev["text"]:
                            ev["audio"] = "/audio/" + tts_submit(ev["text"])
                    data = (json.dumps(ev) + "\n").encode()
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                    self.wfile.flush()
                try:
                    seen = None
                    if j.get("image") and LOOK_RE.search(text):
                        emit({"type": "status", "text": "Looking..."})
                        seen = look(j["image"], text)
                    chat_turn(j.get("history", []), text, emit, j.get("speaker"), seen)
                except Exception as e:  # report inside the stream so the page can show it
                    log("chat error:", repr(e))
                    emit({"type": "error", "text": str(e)})
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            else:
                self._send(404, {"error": "not found"})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            log("error:", repr(e))
            try:
                self._send(500, {"error": str(e)})
            except Exception:
                pass


def restart_self():
    """start a fresh copy of this program (it picks up any edits), then quit this one"""
    import subprocess
    time.sleep(0.3)
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__)] + sys.argv[1:], cwd=HERE, creationflags=flags)
    for k in ("srv", "srv2"):
        if state.get(k):
            state[k].server_close()
    os._exit(0)


SETTINGS_FILE = os.path.join(DATA, "settings.json")


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(new):
    s = load_settings()
    s.update(new)
    os.makedirs(DATA, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2)


def warm_model():
    try:
        http_json(main_url() + "/api/chat", {
            "model": state["model"], "messages": [{"role": "user", "content": "hi"}], "stream": False,
            "keep_alive": -1, "options": main_opts(num_predict=1)}, timeout=300)
        log(f"model {state['model']} loaded")
    except Exception as e:
        log("model warm-up failed:", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="Ollama model name")
    ap.add_argument("--stt", default="small.en", help="whisper model: base.en (faster) or small.en (better)")
    ap.add_argument("--port", type=int, default=8095)
    a = ap.parse_args()
    have = ollama_models(main_url())
    if not have:
        sys.exit("Ollama isn't running or has no models. Start Ollama, then rerun.")
    picked = load_settings().get("model")      # last model chosen on the page
    state["model"] = a.model or next((m for m in (picked, MODEL) if m in have), have[0])
    state["models"] = ollama_models()          # models on this PC (for the helper)
    state["stt_model"] = a.stt
    os.makedirs(DATA, exist_ok=True)
    log(f"model {state['model']} | lookups {'ON' if api_key() else 'OFF (no API key yet)'}")
    import queue
    tts["q"] = queue.Queue()

    class Server(ThreadingHTTPServer):
        allow_reuse_address = False   # on Windows "reuse" lets two copies share the port; we want one
        daemon_threads = True

    for attempt in range(30):        # after a restart the old copy may hold the port for a moment
        try:
            srv = Server(("0.0.0.0", a.port), H)
            break
        except OSError:
            if attempt == 29:
                sys.exit(f"Port {a.port} is in use: is another copy of Homie already running?")
            time.sleep(0.5)
    state["srv"] = srv
    log(f"open http://localhost:{a.port}  (Ctrl-C to quit)")
    threading.Thread(target=srv.serve_forever, daemon=True).start()   # answer the page while the rest loads
    # same server again over https (self-signed), so the tablet's browser allows its microphone and camera
    cert = os.path.join(DATA, "tls", "homie.pem")
    if os.path.exists(cert):
        try:
            import ssl
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert)
            for attempt in range(30):
                try:
                    srv2 = Server(("0.0.0.0", 8443), H)
                    break
                except OSError:
                    if attempt == 29:
                        raise
                    time.sleep(0.5)
            srv2.socket = ctx.wrap_socket(srv2.socket, server_side=True)
            state["srv2"] = srv2
            threading.Thread(target=srv2.serve_forever, daemon=True).start()
            log("tablet face page: https://<this PC's address>:8443/face")
        except Exception as e:
            log("https is off:", repr(e))
    tts_load()
    threading.Thread(target=tts_worker, daemon=True).start()
    threading.Thread(target=whisper, daemon=True).start()      # load speech model in background
    threading.Thread(target=warm_model, daemon=True).start()   # load the model into memory
    log("ready")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
