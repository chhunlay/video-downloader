# Contributing

Thanks for helping. This page covers setting up, the branch and commit
rules, and what every change needs before it's merged.

## Set up

Needs Python 3.11+ and [ffmpeg](https://ffmpeg.org/download.html).

```bash
git clone https://github.com/chhunlay/video-downloader.git
cd video-downloader/app
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python app.py                      # http://localhost:5050
```

## Branches

| Branch | For |
|---|---|
| `main` | The released version |
| `staging` | The next release. Work branches start here and merge back here. |
| `feature/<name>`, `fix/<name>`, `docs/<name>`, `chore/<name>` | One change each, from `staging`, merged into `staging` with `--no-ff` |

`staging` is merged into `main` to release.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/): `feat:`,
`fix:`, `docs:`, `test:`, `chore:`, `build:`, `refactor:`. One commit per
file, saying what changed in that file.

## Every change needs

- [ ] **Tests first** for any logic (`app/tests/`), including edge cases:
      empty, huge, malformed and repeated input, failures half-way, and
      requests from another device.
- [ ] `python -m pytest` and `node --test tests/downloads.test.js` pass, and `pip-audit -r requirements.txt` shows
      nothing new.
- [ ] **Checked for real:** run the app and try the change at phone and
      desktop width, light and dark, with a real short video.
- [ ] **Security:** new routes stay behind the access code (it applies to
      everything by default); links go through `check_public_link()`;
      text reaches the page with `textContent`, never as HTML; no inline
      scripts, `onclick=` or `style=` (the CSP refuses them); new outside
      connections are added to `CONTENT_SECURITY_POLICY` on purpose. Ask
      "how could someone abuse this?" See [SECURITY.md](SECURITY.md).
- [ ] **Changed Tailwind classes?** Rebuild `static/tailwind.css` (README,
      *Changing the page's styles*).
- [ ] **Version and changelog:** bump `app/version.py` and add a
      [CHANGELOG.md](CHANGELOG.md) entry; update the README's version badge
      when releasing.
- [ ] **Docs** updated in the same change: README for users,
      [docs/](docs/) for developers, and a [decision record](docs/decisions/)
      for a big or hard-to-undo choice.

## Code style

- Python with a docstring where it adds something (what a function takes
  and returns, or why), in the `Parameters:` / `Returns:` style used
  throughout. Comments explain *why*.
- `downloader.py` holds everything about fetching and converting, shared by
  the web app and the bot; `app.py` is only routes and jobs.
- Messages for users are short, plain and say what to do next.
