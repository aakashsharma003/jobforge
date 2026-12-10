# JobForge

Find jobs that fit your resume, rank them, and apply on company career sites with an AI browser agent that never
sends anything without your yes (unless you turn on `auto`). A desktop app for Windows, macOS and Linux; everything
runs and stays on your computer.

**What's in the app**

- **Setup guide:** AI key, resume, contact details and preferences, all in the app. Nothing to edit by hand.
- **Jobs ranked by fit:** search Naukri, LinkedIn and Indeed; each job scored 0-100 against your resume.
- **Live apply:** JobForge fills each form in its own Chrome window. You watch it step by step, can pause and take
  over, and choose Dry run, Review (send on your yes) or Auto.
- **Never guesses about you:** salary, notice period, date of birth and the like are asked once, then reused. The
  app reminds you of open questions each time it opens.
- **Platform switches:** turn off any site (Indeed, LinkedIn, Workday…). JobForge never applies to jobs found there
  either.
- **Failure log (beta):** every application that didn't go through, with the reason, the missing data and what would
  fix it.
- **Gmail (optional):** reads verification codes when a site sends one.

## Install the desktop app

**[Download JobForge 0.2.0](https://github.com/aakashsharma003/jobforge/releases/tag/v0.2.0)**
(or the [latest release](https://github.com/aakashsharma003/jobforge/releases/latest)). Python, Node and the rest
are packed inside: nothing else to install. Google Chrome is recommended (JobForge applies in its own Chrome
window); without it, the app offers to download a browser of its own.

| Your computer | Download | Size |
|---|---|---|
| Windows 10 / 11 | [JobForge_0.2.0_x64-setup.exe](https://github.com/aakashsharma003/jobforge/releases/download/v0.2.0/JobForge_0.2.0_x64-setup.exe) (or the [.msi](https://github.com/aakashsharma003/jobforge/releases/download/v0.2.0/JobForge_0.2.0_x64_en-US.msi)) | 96 MB |
| Mac with Apple chip (M1, M2, M3, M4) | [JobForge_0.2.0_aarch64.dmg](https://github.com/aakashsharma003/jobforge/releases/download/v0.2.0/JobForge_0.2.0_aarch64.dmg) | 97 MB |
| Mac with Intel chip | [JobForge_0.2.0_x64.dmg](https://github.com/aakashsharma003/jobforge/releases/download/v0.2.0/JobForge_0.2.0_x64.dmg) | 99 MB |
| Ubuntu, Debian, Mint, Pop!_OS | [JobForge_0.2.0_amd64.deb](https://github.com/aakashsharma003/jobforge/releases/download/v0.2.0/JobForge_0.2.0_amd64.deb) | 139 MB |
| Fedora, RHEL, openSUSE | [JobForge-0.2.0-1.x86_64.rpm](https://github.com/aakashsharma003/jobforge/releases/download/v0.2.0/JobForge-0.2.0-1.x86_64.rpm) | 139 MB |
| Any Linux | [JobForge_0.2.0_amd64.AppImage](https://github.com/aakashsharma003/jobforge/releases/download/v0.2.0/JobForge_0.2.0_amd64.AppImage) | 214 MB |

Not sure which Mac you have? Apple menu > **About This Mac**: "Chip: Apple M…" is Apple, "Processor: Intel…" is
Intel. (The `.app.tar.gz` files on the release page are for future auto-updates; you don't need them.)

> These builds aren't code-signed yet, so Windows and macOS warn the first time you open them. The steps below say
> how to open them anyway. Signed builds are on the roadmap.

### Windows

1. Download and open `JobForge_0.2.0_x64-setup.exe`.
2. If SmartScreen says "Windows protected your PC": click **More info**, then **Run anyway**.
3. JobForge installs for your user only (no admin needed) and adds itself to the Start menu. Open it from there.

### macOS

1. Download the `.dmg` for your Mac, open it, and drag **JobForge** into **Applications**.
2. Open JobForge from Applications. The first time, macOS says it "can't be opened" (or "is damaged"): open
   **System Settings > Privacy & Security**, scroll down, and click **Open Anyway**. Or run this once in Terminal:
   ```bash
   xattr -dr com.apple.quarantine /Applications/JobForge.app
   ```

### Linux

```bash
# Ubuntu, Debian, Mint, Pop!_OS
sudo apt install ./JobForge_0.2.0_amd64.deb

# Fedora, RHEL, openSUSE
sudo dnf install ./JobForge-0.2.0-1.x86_64.rpm

# Any distribution, no install: make it runnable, then run it
chmod +x JobForge_0.2.0_amd64.AppImage
./JobForge_0.2.0_amd64.AppImage
```

Start **JobForge** from your app menu (or run the AppImage). If the AppImage doesn't start on Ubuntu 22.04 or later,
install FUSE once: `sudo apt install libfuse2` (on 24.04: `sudo apt install libfuse2t64`).

### First launch

A setup guide asks for what JobForge needs, in the app. Steps marked *required* are the minimum; every step has
**Skip for now**, and anything you skip is asked again when you next open the app.

1. **AI provider** *(required)*: pick one, paste its API key, press **Save & test**. Gemini's key is free
   ([get one](https://aistudio.google.com/apikey)); Groq, OpenAI, Claude, OpenRouter, DeepSeek or a local Ollama
   work too.
2. **Resume** *(required)*: drop your PDF (one made from Word or Google Docs, not a scan). JobForge reads your contact
   details, experience, education, skills and the job titles to look for.
3. **Contact details** *(required)*: check first and last name, email and phone. Links and address are optional.
4. **Experience:** check jobs, degrees and skills as read from the resume.
5. **Only you know:** current and expected salary, notice period, relocation, work permit, date of birth. JobForge
   never guesses these.
6. **Jobs you want:** titles, location, minimum fit score, a daily limit, and companies to skip.
7. **Platforms:** switch off any site you don't want it applying on.
8. **Gmail:** an [app password](https://myaccount.google.com/apppasswords) (needs 2-Step Verification on), so
   JobForge can read verification codes. **Connect & test** checks it right away.
9. **Browser:** checks that Chrome is there.

Then **Find my first jobs**, rank them, and start with a **Dry run** on the Apply page: it fills real forms and
sends nothing. Change anything later under **Profile & answers** (Edit my details) or **Settings** (which also has
**Run setup again**).

### Where your data lives

Everything (settings, jobs, answers, screenshots, the failure log) is in one folder on your computer:

| | Folder |
|---|---|
| Windows | `C:\Users\<you>\.jobforge` |
| macOS | `/Users/<you>/.jobforge` |
| Linux | `/home/<you>/.jobforge` |

API keys and the Gmail app password are stored there too (the app password encrypted). Nothing is uploaded except
what a job site or your AI provider needs to do its part.

### Uninstall

- **Windows:** Settings > Apps > Installed apps > JobForge > Uninstall.
- **macOS:** drag JobForge from Applications to the Trash.
- **Linux:** `sudo apt remove job-forge` or `sudo dnf remove job-forge`, or just delete the AppImage.

Uninstalling keeps your data folder; delete `.jobforge` too to remove everything.

### Troubleshooting

- **"Couldn't start the JobForge backend":** press **Try again**. If it repeats, an antivirus may have blocked the
  bundled backend (`jobforge-backend`): allow it, or reinstall.
- **Resume "has almost no text":** it's a scanned image. Export the resume as PDF from Word or Google Docs.
- **Gmail says the password is wrong:** use the 16-letter app password, not your Gmail password. Changing your
  Google password cancels app passwords, so make a new one.
- **A job didn't go through:** the **Failure log** page says why and what would fix it.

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
macOS (Apple silicon and Intel) and Linux, checks each packed backend can open a browser, and publishes the release
(`.github/workflows/release.yml`).

1. Set the new version in `pyproject.toml`, `app/package.json` and `app/src-tauri/tauri.conf.json`.
2. Commit, then tag and push:
   ```bash
   git tag v0.3.0 && git push origin v0.3.0
   ```

The workflow needs write access to publish: **Settings > Actions > General > Workflow permissions > Read and
write permissions** (once per repository).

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
