# Voice and brain plan

Written 2026-12-06, revised the same day for Thomas's two-Pi layout and internet lookups.
Plan only: nothing installed or bought yet (Thomas said "not yet" to installs).

## 1. What it does
You say the wake word, talk normally, and the robot answers out loud in its own sarcastic, uncensored
voice, with a face on its screen and arm gestures that match what it's saying. If you ask something it
needs the internet for (weather, scores, news, "who won..."), it looks it up and answers in the same
voice. Later it can also move on request and switch lights and TVs through Home Assistant.

## 2. Who does what (three computers)
```
 SMALL PI  "body"  (Pi 5, low in the base)        BIG PI  "head"  (Pi 5 4-8 GB, in the body)
 - Roomba over USB: wheels, bumper, cliffs         - screen face (talking / listening / thinking)
 - floor laser sensors (rug fix)                   - mic array + wake word
 - ALL driving safety: speed cap, bump stop,       - speaker
   cliff stop, stale-data stop, STOP word          - arm servos (servo board + own power)
 - takes only short fixed moves from others        - "performer": plays speech and gestures in sync
            ▲                                                   ▲      │ your voice
            │ MQTT (small messages, over Wi-Fi)                 │      ▼
            └──────────────────────────┬────────────────────────┘
                                       ▼
 BRAIN  (this PC for now, Wi-Fi)
 - speech to text (faster-whisper)
 - personality model (Ollama, uncensored) writes every answer, with gesture tags
 - lookup router: when a question needs the internet, asks Claude Haiku (web search) for the facts
 - voice: Kokoro on the ZimaBoard turns each sentence into audio
```
- **Thomas's split is right**: small Pi = body and safety, big Pi = personality outputs (face, voice, arms).
  Two small changes:
  1. **The thinking (speech-to-text and the AI model) stays on the PC**, not the big Pi. A Pi 5 can run
     only a tiny model, slowly. The big Pi handles everything you see and hear; the PC does the thinking.
     When a better computer shows up, only the brain moves.
  2. **The small Pi owns safety alone.** The head and brain can ask it for a move, but it decides, and it
     stops on its own if the head, the brain or Wi-Fi goes quiet (same as the phone bridge today).
- **How they talk: MQTT** (a tiny message server, Mosquitto, on the PC or ZimaBoard). Each part publishes
  what it knows (battery, bumps, "speaking", "listening") and listens for what it should do. Audio files go
  over plain HTTP; MQTT carries only short messages.

## 3. Voice and arms in sync
The personality model writes each sentence with gesture tags, for example:
`[shrug] Oh sure, let me drop everything. [point] The remote is on the couch. Where it always is.`
1. The brain strips the tags, sends the clean sentence to Kokoro, and gets back audio plus its length.
2. It sends the head one "performance" message: the audio link, and each gesture with a time
   ("shrug at 0.0 s, point at 1.8 s"), worked out from where the tag sits in the sentence.
3. The big Pi starts the audio and fires each gesture at its time, and moves the mouth/eyes on the
   screen with the audio's loudness. Arms and voice run off the same Pi clock, so they stay in step
   (within about a twentieth of a second), whatever the Wi-Fi does.
- Gestures are a fixed library you can tune: shrug, point, wave, facepalm, both arms up, "thinking" tap,
  idle sway. The model can only pick from the list, so it can't swing an arm somewhere unsafe.
- If a gesture would bump something (arms hit a limit, robot is moving fast), the head skips it.

## 4. Internet lookups (Claude Haiku or Gemini Flash)
How a question flows:
1. You ask. The personality model decides if it needs fresh facts. If yes, it calls a `look_up` tool
   with a short search question (just the question, not the conversation).
2. The PC sends that question to **Claude Haiku 5.5 with Anthropic's web search tool**. Haiku searches,
   reads, and returns a short plain summary of the facts (3-5 sentences).
3. The personality model gets those facts and says them **in its own voice**: sarcasm, swearing, attitude.

What to know:
- **Model:** `claude-haiku-5-5`. **Price:** $0.10 per million tokens in, $0.50 out (prompts up to
  100K tokens). A lookup is a few thousand tokens, so the AI part is a fraction of a cent. Web searches
  have their own small per-search fee on top (historically about a penny per search; I'll confirm the
  current number before setup). Realistic cost for home use: cents to a dollar or two a month.
- **Web search tool:** built into the API (`web_search`, the basic version for Haiku), with a cap on searches per
  question (`max_uses`, set to 2-3), and optional allowed/blocked sites. No extra service to sign up for.
- **Needs an Anthropic API key.** You create it yourself at the Anthropic Console and paste it into a
  settings file on the PC. I don't create accounts or keys. A spend limit can be set there too.
- **Gemini Flash** works the same way (Google search built in) and could be swapped in later. Pick one to
  start; I'd start with Haiku since the code path is the one I can document precisely.
- **Honest limit:** the "uncensored" part is the **voice and attitude**, which the local model adds. The
  facts come from Haiku. If Haiku won't look something up, or finds nothing, the robot should say so in
  character ("Even the internet won't touch that one") rather than invent an answer. A made-up "fact"
  said confidently is worse than a rude "no idea."
- **Privacy:** everything else stays in the apartment. Only the lookup question itself goes out to
  Anthropic (or Google), and only when the robot decides it needs the internet. No audio leaves.

## 5. Head hardware to buy (with the Pis)
| Part | Suggestion | Why | Approx. |
|---|---|---|---|
| Body computer | **Raspberry Pi 5, 1-2 GB** (the one already planned) | Roomba, floor sensors, safety. Light job. | ~$45-50 |
| Head computer | **Raspberry Pi 5, 4 GB** (8 GB if the cameras end up here too) | Screen face, audio, wake word, servos, cameras later. | ~$60-80 |
| Screen (face) | Raspberry Pi **Touch Display 2, 7"** | Big enough to read across a room, official and simple. | ~$60 |
| Microphone | **ReSpeaker Lite** (2-mic USB, echo cancellation) or **XVF3800** 4-mic USB for range | Must hear you over its own voice and motors. | $25-65 |
| Speaker | **MAX98357A** amp board + 3 W 4 ohm speaker, or a small USB speaker | Loud enough for a room. | $10-15 |
| Arm servos | 2-3 per arm (shoulder, elbow, maybe wrist); metal-gear MG996R-class for shoulders, MG90S for light joints | Light arms = smaller servos. | $5-15 each |
| Servo board | **PCA9685** 16-channel (I2C) | Smooth servo pulses without loading the Pi. | ~$8 |
| Servo power | Separate **5-6 V, 5-10 A** buck converter from the battery side, with its own fuse | Servos pull big current spikes; never power them from the Pi. | ~$15 |
| Already planned | Pi power supplies / buck converters, kill switch, floor sensors | | |

The kill switch should cut servo power and the Roomba's motion, not just the Pis. Keep the head light (tall
robot, tipping): screen and speaker up top, Pis and power low.

## 6. Software
| Job | Where | Tool |
|---|---|---|
| Driving + safety | Small Pi | `teleop.py` driver logic, moved from the PC to the Pi; floor sensor code |
| Wake word | Big Pi | **openWakeWord** (custom word for the robot's name later) |
| Face, audio playback, gestures | Big Pi | Small Python program + a browser page for the face |
| Speech to text | PC | **faster-whisper**, small English model (~1 s per sentence) |
| Personality | PC | **Ollama**, uncensored 3B (fast) or 8B (smarter) model; I'd test both and let you pick by feel |
| Lookups | PC → internet | **Claude Haiku 5.5** + web search (or Gemini Flash) |
| Voice | ZimaBoard | **Kokoro** (already running), Piper as backup |
| Messages | PC or ZimaBoard | **Mosquitto** (MQTT) |

**Expected wait** from when you stop talking: about **2-4 s** for normal chat, plus about **2-5 s** when it
has to look something up. It can cover that with a filler line in character ("Hold on, asking the
internet. It's slower than you."). A GPU on the brain would cut the normal wait a lot.

## 7. Personality
- Sarcastic, dry, uncensored, but useful: it actually answers and does what you ask.
- Adjustable dials by voice ("humor to 60%", "honesty to 90%").
- Name and back-story are yours to pick.
- Short answers by default (it's talking out loud), longer when you ask.
- Knows its own state: battery, bumps, where it is, and later the lights and TVs.

## 8. Safety rules for voice and arms
- **"Stop" is handled on the robot instantly**, by the head hearing it and the body stopping the wheels,
  without waiting for the AI.
- The AI never drives the wheels or servos directly. Wheels: only short fixed moves, and the small Pi
  applies every driving rule. Arms: only gestures from the fixed library, with servo limits set in code.
- No movement on its own initiative, and nothing that moves the robot from a scheduled or unattended run.
- Voice-commanded movement stays off until you've tested it standing next to it.

## 9. Build order
1. **Brain on its own (text only), on this PC:** Ollama + model, personality, chat box in the drive app.
   Then add the Haiku lookup and test questions that need the internet. *(needs your OK to install, and
   your API key)*
2. **Voice loop with a talk button:** hold-to-talk in the drive app, Whisper, answer in the Kokoro voice.
3. **MQTT + body Pi:** move the driving code onto the small Pi, talking MQTT.
4. **Head Pi:** screen face, mic, speaker, wake word. Then arms: servo board, gesture library, sync test.
5. **Robot actions:** "spin around", "how's your battery", simple moves (after testing).
6. **Home Assistant:** lights and TVs.

## 10. Open decisions
- **Brain host:** this PC (recommended: faster than the 2013 MacBook, and I can set it up from here on the
  D: drive) or the MacBook.
- **Lookup service:** Claude Haiku 5.5 (recommended to start) or Gemini Flash.
- **Install go-ahead** for step 1 (Ollama, one model of 2-5 GB, faster-whisper) and an API key from you.
- **The robot's name** (also its wake word).
- **Arm design:** how many joints per arm (2 is simplest), and arm length/weight.
