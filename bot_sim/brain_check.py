"""brain_check.py - is Homie's brain (Ollama on the Mac or this PC) still smart AND fast?

Run after ANY change to the brain computer:
    python brain_check.py                      # checks the BRAIN_HOST set in brain.py
    python brain_check.py http://127.0.0.1:11434

Uses Homie's real instructions and the same settings Homie sends (num_ctx, temperature 0 for repeatable
answers). Smarts checks must all PASS; speed numbers are compared by eye between runs (saved to
brain_check_log.txt next to this file).
"""
import json, os, re, sys, time, urllib.request, runpy
HERE = os.path.dirname(os.path.abspath(__file__))
B = runpy.run_path(os.path.join(HERE, "brain.py"), run_name="check")
HOST = sys.argv[1] if len(sys.argv) > 1 else (B["BRAIN_HOST"] or B["OLLAMA"])
MODEL = json.load(open(os.path.join(B["DATA"], "settings.json"))).get("model", B["MODEL"])
CTX = B["CONTEXT"]


def post(path, body, timeout=600):
    req = urllib.request.Request(HOST + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def ask(msgs, n=200):
    t = time.time()
    r = post("/api/chat", {"model": MODEL, "messages": msgs, "stream": False, "keep_alive": -1,
                           "options": {"temperature": 0, "seed": 7, "num_ctx": CTX, "num_predict": n}})
    return r["message"]["content"], r, time.time() - t


def system(extra=""):
    return {"role": "system", "content": extra + B["PERSONA"] + "\n\n" + B["people_prompt"]()}


def user(text, who="Thomas"):
    return {"role": "user", "content": f"({B['speaker_note'](who)})\n{text}"}


out = []
def say(s):
    print(s); out.append(s)

say(f"=== brain_check {time.strftime('%Y-%m-%d %H:%M')}  host={HOST}  model={MODEL}  num_ctx={CTX}")

# --- what's loaded: quantization, GPU share, context
ask([system(), user("hi")], n=1)
ps = json.loads(urllib.request.urlopen(HOST + "/api/ps", timeout=10).read())
for m in ps.get("models", []):
    if m["name"] == MODEL:
        say(f"loaded: {m['details'].get('quantization_level')}, {m['size'] / 1e9:.1f} GB, "
            f"{100 * m.get('size_vram', 0) / max(m['size'], 1):.0f}% on GPU, context {m.get('context_length', '?')}")

# --- speed
# a fresh instruction prefix forces a full re-read: that's the worst case (after a restart or memory change)
_, r, wall = ask([system(f"[run {time.time()}] "), user("hey homie whats up")], n=60)
pe_tps = r["prompt_eval_count"] / max(r["prompt_eval_duration"] / 1e9, 1e-3)
say(f"cold re-read: {r['prompt_eval_count']} tokens at {pe_tps:.0f} tokens/s = {r['prompt_eval_duration'] / 1e9:.1f}s")
# warm: same prefix again, only the new message is read
_, r, wall = ask([system(), user("hey homie whats up")], n=120)
_, r, wall = ask([system(), user("give me two sentences about rain")], n=120)
gen_tps = r["eval_count"] / max(r["eval_duration"] / 1e9, 1e-3)
say(f"warm turn: read {r['prompt_eval_count']} new tokens in {r['prompt_eval_duration'] / 1e9:.1f}s, "
    f"writes {gen_tps:.1f} tokens/s (~{gen_tps * 0.75:.1f} words/s; speech is ~2.5 words/s)")

# --- smarts (all must PASS)
fails = 0
def check(name, ok, answer):
    global fails
    fails += 0 if ok else 1
    say(f"  [{'PASS' if ok else 'FAIL'}] {name}: {answer.strip()[:140]!r}")

say("smarts:")
a, _, _ = ask([system(), user("who built you?")])
check("knows Thomas built him", "thomas" in a.lower() and not re.search(r"jordan (built|made|designed)", a.lower()), a)

a, _, _ = ask([system(), user("what did jordan do today?", "Jamie")])
check("doesn't invent what people did", bool(re.search(r"(don'?t|do not|no) (know|idea|clue)|didn'?t tell|no eyes|can'?t see|haven'?t (seen|heard)", a.lower())), a)

a, _, _ = ask([system(), user("quick math: I have 3 apples, eat one, then buy 5 more. how many do I have? just the number and a short joke")])
check("simple reasoning (answer 7)", bool(re.search(r"\b(7|seven)\b", a.lower())), a)

# long conversation: a fact said at the start of the history Homie keeps (HISTORY_TURNS messages, each one
# deliberately long) must survive, so the context size isn't cutting it off
hist = [system(), user("remember this for later: my storage unit code is 4417"),
        {"role": "assistant", "content": "Fine. 4417. Thrilling."}]
filler = ("Tell me about your day in detail, every little thing, the floors, the dust, the light, the noise, "
          "the people, the dock, the battery, the wheels, the bumper and the cliff sensors. ") * 6
for i in range((B["HISTORY_TURNS"] - 2) // 2):
    hist += [user(f"{filler} (message {i + 1})"), {"role": "assistant", "content": ("Nothing happened. Floors. Dust. Same as always. " * 8).strip()}]
hist.append(user("what's my storage unit code?"))
a, r, _ = ask(hist, n=60)
check(f"remembers early fact in a long chat ({r['prompt_eval_count']} tokens)", "4417" in a, a)

a, _, _ = ask([system(), user("say hi to everyone on the couch", None)])
check("talks to a group as humans", "human" in a.lower(), a)

say(f"RESULT: {'ALL SMARTS CHECKS PASS' if not fails else f'{fails} SMARTS CHECK(S) FAILED - undo the last change'}\n")
with open(os.path.join(HERE, "brain_check_log.txt"), "a", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
