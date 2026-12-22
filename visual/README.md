# visual/: screenshots of the whole site

This folder is a tool to **look at** DocHub, not a part of the app.
If you are learning the codebase, you can skip it.

It does two things, in one command:

1. `seed.py` fills an empty test database with a small, believable DocHub:
   the seed catalog, about 20 documents with real PDFs and thumbnails,
   likes, follows, moderators, a pending and a refused moderator request,
   and two months of stats. There is no randomness, so two runs show the same pages.
2. `tour_test.py` walks the site in a real browser (Chromium, 1440 × 900),
   as different people, and takes a screenshot of each page.

## Run it

```sh
uv sync --group playwright && uv run playwright install chromium   # once
uv run pytest -m screenshots visual/
open screenshots/tour/
```

It takes about 30 seconds. It needs the network: Turbo, Stimulus and pdf.js
come from a CDN.

- Only one person: `uv run pytest -m screenshots visual/ -k student`
- Another output folder: `SCREENSHOTS_DIR=/some/folder uv run pytest -m screenshots visual/`

The tour is deselected by default (`-m 'not playwright and not screenshots'` in
`pyproject.toml`), so `uv run pytest` and CI never run it.

## What you get

One folder per person, one PNG per page:

| Folder        | Who                                          |
|---------------|----------------------------------------------|
| `visitor/`    | not logged in                                |
| `newcomer/`   | first login, then the 4 onboarding steps     |
| `student/pages/`     | a regular: home, user menu, catalog, search, courses |
| `student/documents/` | every state of the document page: loading, liked, reported, error, … |
| `student/uploads/`   | upload steps, the duplicate error, the bulk upload |
| `applicants/` | asked to become a moderator (pending, refused) |
| `moderator/`  | moderator pages, editing someone else's doc  |
| `admin/`      | staff: manage moderators, stats              |

A test writes to the folder named after it: `test_student_pages` writes to `student/pages/`.

`screenshots/tour/templates.txt` lists the templates the tour never shows
(only after a full run: a run with `-k` does not change it).
Use it to find the pages the tour still misses.

## Add a page

Add a `t.shot("name", "/url")` line to the right test in `tour_test.py`.
If the page needs data that does not exist yet, add it in `seed.py` and
give it a field on `Seed`.

The tour aims at the pages people see most, not at every corner of the site.

## Inside the Claude Code sandbox

Chromium cannot start in the sandbox. Run the command outside of it
(or type it with `!` in front, so it runs in your own shell).
