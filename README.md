# MIDI Groove Tools

Tools for a band that plays with a machine and still wants to sound human.

Real bands drift. Old records drift. A drum machine doesn't. These command-line tools sit in between. They take a recorded song from an audio file to a sampler sequence that the whole band can lock to: find its exact tempo, line its stems up on a steady grid, turn drum hits and other parts into MIDI that keeps the original human timing, load it all onto an MPC, and let you practice your part over the rest. Underneath it all is MIDI clock, so there are tools to watch MIDI, route it and measure how steady a clock really is, down to a fraction of a millisecond.

Built while getting a live rig of an MPC Live III, a CME H12MIDI Pro, Roland AIRA Compact gear, guitar pedals and Logic Pro to lock together. Runs on macOS and Linux.

## Install

```
curl -fsSL https://raw.githubusercontent.com/geraldneale/midi-groove-tools/main/install.sh | sh
```

Or from a clone:

```
git clone https://github.com/geraldneale/midi-groove-tools.git
cd midi-groove-tools
./install.sh
```

Run the same command again to update. No git needed: on a Mac without the developer tools (or any machine without git) the installer downloads the archive instead. `./install.sh --uninstall` removes everything.

Commands go in `~/.local/bin`; everything else lives in `~/.local/share/midi-groove-tools`. Requires Python 3.9 or newer (Apple's built-in Python 3.9 is fine), numpy for the song tools, `rubberband` for `beatmap --stretch`, and on Linux the ALSA library (`alsa-lib` on Arch, `libasound2` on Debian/Ubuntu). Run `midi-tools-test` after installing to check everything works.

## A song from start to finish

The path one cover song takes from an audio file to the MPC. Every step checks its own result, so a mistake shows up where it happened instead of three steps later on stage.

**1. Find the exact tempo and the first beat.**

```
afconvert -f WAVE -d LEI24@44100 "Song.m4a" Song.wav      # macOS; any WAV works
beatmap Song.wav --bpm 103                                 # a rough guess is enough
beatmap Song.wav --bpm 102.38 --check                      # compare close candidates
beatmap Song.wav --bpm 102.40 --check                      #   the smaller median wins
```

`beatmap` says whether the song is steady or drifts. For a steady song it prints the exact tempo and the Logic region position that puts beat 1 on bar 3 (two bars of lead-in). Two decimals matter: 0.05 BPM off in a four minute song is over 100 ms late by the end. For a song played without a click, `--stretch` writes a version on a steady grid without touching the feel inside each beat. If the full mix confuses it, split the stems first and run it on the kick.

**2. Split and export the stems.** In Logic (or any DAW): set the tempo first, place the song where `beatmap` said, split it into stems, and export every track over the same range, from bar 1 to four bars past the end of the music.

**3. Make every stem exactly the song's length.**

```
stem-pad stems --bars 121 --bpm 102.38
stem-check stems
```

Exports often stop each track where its sound stops. `stem-pad` adds silence so every stem is exactly the same number of bars from bar 1, and `stem-check` confirms they all match to the sample, so they start and end together on the sampler.

**4. Turn parts into MIDI.** Replace an audio part with MIDI the band can play with live, a new sound or a pedal change, without losing the original groove:

```
hits-to-midi "Song (Kick).wav" --bpm 102.38 --first 0.735 --band kick --vel linear -o kick.mid
midi-dump kick.mid --bars 1-8 --grid          # look before you load
mpc-pattern kick.mid                          # kick.mpcpattern, loads onto any MPC track
```

Notes keep their real timing and accents, never quantized. For melodic parts converted in a DAW, `midi-clean` and `midi-align` tidy the conversion and move notes back onto the attacks in the stem.

**5. Practice.**

```
play-along stems --bpm 102.38 --from 25 --to 32 --minus Bass --count-in 1
```

Loops any bars of the song with your own part left out, with a count-in.

## Commands by job

Port names match by substring, case-insensitive: `midi-watch "Port 1"` listens on the first input whose name contains "Port 1".

### Getting a song onto the grid

| Command | What it does |
| --- | --- |
| `beatmap SONG.wav --bpm N` | Find the beats in a song: steady or drifting, and for a steady song the Logic tempo and region position. `--check` measures how far each beat is from a steady grid at that tempo. `--stretch` writes a steady version (needs `rubberband`). `--low` follows only the low end; `--first S` sets the first downbeat when the tracker picks the wrong one. |
| `stem-pad FOLDER --bars N --bpm N` | Pad every WAV in a folder with silence at the end so all are exactly N bars from bar 1. For exports that stop each track where its sound stops. |
| `stem-check FOLDER` | Check every WAV in a folder (or the files given) has the same length to the sample, sample rate and bit depth, so the stems start and end together on the MPC. Exit code 1 on any mismatch. |
| `song-minus-stems MIX.wav STEMS.wav... [--bpm N --first S]` | Subtract the stems from the original mix to hear what the splitter dropped; lists the bars where the most went missing. `--solo STEM` writes the mix minus every other stem. |

### Turning parts into MIDI

| Command | What it does |
| --- | --- |
| `hits-to-midi DRUMS.wav --bpm N [--first S --bars 15-22 --band snare]` | Turn drum hits in one band (kick, snare, hat or LOW-HIGH Hz) into MIDI notes with their human timing and velocity, unquantized. If every hit shows up twice, raise `--min-gap` (ms; default 80 for kick, 25 otherwise). For the MPC, `--vel linear` keeps the real accents. |
| `midi-clean MIDI [--no-offset --fix-late-lows --fix-outliers 0.25 --gate 55]` | Clean converted MIDI, keep the human feel, report bars to check; `--gate` shortens notes so a 303-style bass strikes each one instead of sliding. |
| `midi-align MIDI WAV --start "BAR BEAT DIV TICK"` | Move audio-to-MIDI notes onto their attacks in the stem; add notes the conversion missed. |
| `midi-dump MIDI [--bars 41-44] [--grid]` | Show a .mid file bar by bar, or as a 1 e + a grid. |

### Loading onto the MPC and controlling gear

| Command | What it does |
| --- | --- |
| `mpc-pattern MIDI [OUT]` | Make an MPC pattern (.mpcpattern) from a .mid so it loads onto the track you choose (the MPC loads a .mid only as a whole new sequence). Carries notes, CCs and program changes; timing exact from the start of the file, never rounded; every event checked after. Keep the .mid as the master. |
| `cc-ramp OUT.mid --cc N --ramp 3-112:30-70 [--program 5]` | Write a .mid that loads a pedal preset at bar 1 and slowly moves one control (a filter, say) across the song's bars, smooth and never more than one value per 16th. Run `mpc-pattern` on it for the MPC. |

### Practicing

| Command | What it does |
| --- | --- |
| `play-along STEMS --bpm N --from 25 --to 32 [--minus Bass --count-in 1]` | Play a song's stems from any bar and loop a few bars until Ctrl+C, leaving out the part you want to play yourself. `--first SECONDS` (beta) follows a live band's own beats from their first downbeat instead of a steady grid. `--once` plays through once; `--out FILE` writes the mix instead. |
| `midi-play MIDI --port S-1 [--channel 3 --from 25]` | Play a .mid to a hardware synth from the computer, from any bar, on any channel. No arguments lists the output ports. Ctrl+C stops it with no stuck notes. |

### Watching, routing and checking MIDI

| Command | What it does |
| --- | --- |
| `midi-watch [PORT] [--raw-clock]` | Print incoming MIDI with timestamps. Clock is summarized once per beat with BPM and jitter. No argument lists input ports. |
| `midi-watch-all [FILTER]` | Listen on every input port at once; shows which port receives what, with counts on Ctrl+C. |
| `midi-monitor [--grid] [--hex]` | Live colored MIDI monitor; `--grid` prints each bar on a 1 e + a grid. |
| `midi-forward [SRC] [DST] [--sync-only]` | Pass MIDI from one port to another, e.g. a drum machine's clock to a synth through the laptop. No arguments lists ports. |
| `midi-clock-check [PORT] [--seconds 60] [--csv FILE]` | Measure how steady a MIDI clock is: tempo, tick jitter (sd, 95th percentile, worst), missing and doubled ticks, and a verdict (`--threshold`, default 1 ms). `--replay FILE` re-analyzes a saved run. |
| `midi-tools-test` | Check the song tools still do the right thing. |

### Example: checking a clock source

```
$ midi-watch "MPC Live III Port 1"
Listening on: MPC Live III Port 1   (Ctrl+C to quit)

   4640.59 ms  FA        start time=0
   4640.79 ms  F2 00 00  songpos pos=0 time=0
   4645.26 ms  --- bar   1 beat 1  (measuring tempo...)
   5245.37 ms  --- bar   1 beat 2   99.98 BPM   jitter 0.583 ms
```

Jitter is measured on the receiving computer, so it includes USB and OS timing: the source is at least that steady.

## Visuals (separate, optional)

`visuals/` holds a MIDI driven visuals app for the live show: the MPC's visual track picks art and video clips, CCs drive the effects, and the drum track makes them pulse. It needs graphics libraries, so `install.sh` does not install it. Set it up only on the machine that feeds the projector; see [visuals/README.md](visuals/README.md).

## Design

- **Human timing first.** Nothing is quantized unless you ask. Tools that convert or move notes report what they changed and which bars to check.
- **Every step checks itself.** `stem-check`, `beatmap --check`, `mpc-pattern`'s event check and `midi-tools-test` exist so a mistake shows up at the desk, not on stage.
- **Plain words.** Help and output are written for a musician, not a programmer.
- **Stable command names.** Tools start in Python (`python/`) and may move to Rust (`rust/`). `install.sh` installs a Rust binary under the same name when one is built, so scripts and habits keep working.

## License

MIT. See [LICENSE](LICENSE).
