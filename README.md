# JobForge

Find jobs that fit your resume, rank them, and apply on company career sites with an AI browser agent that never
sends anything without your yes (unless you turn on `auto`).

## Install the desktop app

Download the installer for your computer from the
[latest release](https://github.com/aakashsharma003/jobforge/releases/latest). Python, Node and the rest are packed
inside: nothing else to install. Google Chrome is recommended (JobForge applies in its own Chrome window); without
it, the app offers to download a browser of its own.

### Windows 10 / 11

1. Download `JobForge_<version>_x64-setup.exe`.
2. Open it. Windows SmartScreen may say "Windows protected your PC" because the app isn't signed yet: click
   **More info**, then **Run anyway**.
3. JobForge installs for your user only (no admin needed) and adds itself to the Start menu.

### macOS 11 or later

1. Download `JobForge_<version>_aarch64.dmg` for Apple silicon (M1 and later) or `JobForge_<version>_x64.dmg` for
   Intel Macs (Apple menu > About This Mac says which).
2. Open the `.dmg` and drag **JobForge** into **Applications**.
3. The first time, macOS may say the app "can't be opened" or "is damaged" because it isn't notarized yet. Open
   **System Settings > Privacy & Security** and click **Open Anyway**, or run this once in Terminal:
   ```bash
   xattr -dr com.apple.quarantine /Applications/JobForge.app
   ```

### Linux

Pick one:

```bash
sudo apt install ./JobForge_<version>_amd64.deb          # Ubuntu, Debian, Mint, Pop!_OS
sudo dnf install ./JobForge-<version>-1.x86_64.rpm      # Fedora, RHEL
chmod +x JobForge_<version>_amd64.AppImage && ./JobForge_<version>_amd64.AppImage   # any distribution
```

Then start **JobForge** from your app menu.

### First launch

A setup guide asks for everything in the app; there are no files to edit:

1. **AI provider:** paste an API key and press **Save & test**. Gemini's key is free
   ([get one](https://aistudio.google.com/apikey)); Groq, OpenAI, Claude, OpenRouter, DeepSeek or a local Ollama
   work too.
2. **Resume:** drop your PDF. JobForge reads your experience, education, skills and the roles to look for.
3. **Your details:** check contact details, address, experience and education.
4. **Only you know:** salary, notice period, relocation, date of birth. These are never guessed.
5. **Jobs you want:** titles, location, minimum fit score, a daily limit, and companies to skip.
6. **Platforms:** switch off any site you don't want it applying on.
7. **Gmail (optional):** an app password, so JobForge can read verification codes itself.
8. **Browser:** checks that Chrome is there.

Then **Find my first jobs**, rank them, and start with a **Dry run** on the Apply page: it fills real forms and
sends nothing. To change any of it later, use Profile & answers or Settings (Settings has **Run setup again**).

Your data stays on your computer, in `~/.jobforge` (`C:\Users\<you>\.jobforge` on Windows). Uninstalling
the app keeps it; delete that folder to remove it too.

## Build it yourself

Needs Python 3.11+, Node 20+, Rust, and on Linux the
[Tauri system packages](https://v2.tauri.app/start/prerequisites/).

```bash
git clone https://github.com/aakashsharma003/jobforge && cd jobforge
python -m venv .venv && .venv/bin/pip install -e ".[search,app,dev,package]"   # Windows: .venv\Scripts\pip
cd app && npm ci
npm run tauri dev          # run the app from source (uses .venv's backend)
npm run backend            # pack the backend into one executable for this OS
npm run package            # installers for this OS, in app/src-tauri/target/release/bundle/
```

Each OS builds its own installers. To build all of them, push a version tag: GitHub Actions builds Windows,
macOS and Linux and publishes the release (`.github/workflows/release.yml`):

```bash
git tag v0.2.0 && git push origin v0.2.0
```

## Command line

Everything the app does also works from a terminal.

### Setup

```bash
cd jobforge
uv venv -p 3.12 .venv && VIRTUAL_ENV=.venv uv pip install -e ".[search,app,dev]"
export GROQ_API_KEY=...        # or ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY, DEEPSEEK_API_KEY
.venv/bin/jobforge setup       # picks the first key it finds; --provider/--model to choose; --provider ollama for local
```

### Use

```bash
jobforge init resume.pdf             # profile from your resume; queues the questions only you can answer
jobforge answers                     # answer them once (CTC, notice period, DOB…); every form reuses them
jobforge search --location Bangalore # Naukri, LinkedIn, Indeed via JobSpy; one job on several sites counts once
jobforge rank                        # rules first (seniority, skip list), then AI scores 0-100 with a reason
jobforge jobs --status ranked
jobforge apply --mode dry_run --top 3   # fill forms, send nothing; screenshots in ~/.jobforge/proof/
jobforge apply --mode review            # fill, show answers + screenshot, send only on your yes (default)
jobforge apply --mode auto              # send when ready, up to daily_cap a day
jobforge add https://jobs.lever.co/acme/123   # apply to a link you found yourself
jobforge history
```

## How applying works

The agent reads each page as a compact list of fields (across iframes), fills them with your profile, saved answers
and sensible defaults, uploads your resume, and walks multi-step forms. Rules enforced in code, not just asked:

- The agent cannot click a final submit button, press Enter where it would send a form, or run script that clicks or
  submits. Only the app sends, after `finish_form` says the form is ready.
- Personal facts (salary/CTC, date of birth, ID numbers, references, qualifications you don't have) are never guessed:
  the job waits as `needs_input` and the question is asked once in `jobforge answers`.
- Repeating the same actions with the same results stops the run as `stuck`.
- Every attempt keeps a transcript, the filled form, and the page after sending.

## Watching it work (live view)

The tab JobForge works in gets a glowing border and a status bar at the bottom: what it is doing ("Reading the
page", "AI agent thinking, step 3 of 15") and the action in progress ("Typing into Email: you@example.com"), with
a highlight on the element it is about to touch. Passwords show as dots.

While it works, that tab ignores your mouse, keyboard and scrolling, so a stray click cannot change the form.
**Pause** in the bar always works: the border turns amber, the tab is yours, and nothing happens until **Resume**.
Paused time does not count towards a job's time limit. When it is your turn (review mode), the border turns green.

Captchas: an "I'm not a robot" checkbox is ticked by JobForge. A puzzle (pick the traffic lights) is yours: the
border turns green, the bar asks you to solve it and press **Continue**, and JobForge waits up to 5 minutes, then
checks the captcha really passed before going on. With the live view off, a puzzle stops the job as `captcha`.
Your other tabs are never touched. Switch it off with `live_view: false` in `~/.jobforge/config.yaml`; set
`live_dwell_ms` (default 250) for a longer or shorter highlight before each action.

## Platform switches

Settings (and Connections) have an on/off switch per platform. Switching one off means JobForge never applies to
its jobs: jobs whose application form is there, **and** jobs found there that link to a company's own site (an
Indeed listing that leads to a Workday page counts as Indeed). If a job's page moves to a switched-off platform
while applying, JobForge stops that job and marks it skipped. Switched-off jobs still show in your list, marked
"off". This holds for the best-fit list and for jobs you pick by hand.

## Failure log (beta)

Every application that doesn't go through is written down on your computer, in `~/.jobforge/logs/`:

- `failures.log`: one readable block per failure: the job, platform (and where it was found), what happened, why,
  the data that was missing, what would fix it, and the last steps JobForge took.
- `failures.jsonl`: the same entries for the app's **Failure log** page, which groups them into missing data,
  capability gaps (logins, captchas, long forms, finding the form), site problems, setup (AI provider) and bugs,
  biggest first.

**Rebuild from history** fills the log from attempts made before it existed. Files roll over at 5 MB. Switch it
off in Settings > Browser > Failure log. Nothing in it leaves your computer.

## Naukri

`jobforge login naukri` once (password or OTP, by hand, in JobForge's Chrome). After that, Naukri jobs apply with
Naukri's own apply request, sent from inside its page with your session: no stored token to go stale. Screening
questions are answered like any form's, and personal ones wait for you. "Apply on company site" jobs go to the form
engine. Naukri has no dry run (its apply request applies at once), so `dry_run` stops on the job page; `auto` keeps
a random 40-110 s gap between Naukri applications.

## Providers

Claude uses the official `anthropic` SDK; OpenAI, Groq, Gemini, OpenRouter, DeepSeek and Ollama use their
OpenAI-compatible endpoints. Form filling needs good tool calling: small local models fill simple forms only.

## Credits

`jobforge/apply/guides/` are the per-site notes of AIHawk (feder-cr/Jobs_Applier_AI_Agent), MIT licence, see
`LICENSE-AIHawk` there.

## Roadmap

1. Signed and notarized installers (no Windows/macOS warnings)
2. Indeed/LinkedIn links resolved to the company's own application page
3. More platform adapters (`jobforge/apply/platforms/`) where the data says so: SuccessFactors next
4. Learned paths: replay a site's working steps without AI calls, AI only as fallback
5. Tailored resume + cover letter per job
6. Gmail reply tracking (rejection/interview) feeding back into ranking
