# LyloOneHub

The repository contains School Operations, MBS, and Tourism. The School Operations Hub opens on **Upcoming Arrangements**. Upcoming and Ongoing use a shared fictional schedule. **Daily Trips** uses fictional records by default and supports explicitly authorised local portal testing. Browser-local Excel and CSV imports are available under **Settings**.

## School setup

Open [SCHOOL](SCHOOL/README.md) for installation, tests, local startup and API commands. The [deployment guide](SCHOOL/INTERNAL_DEPLOYMENT.md) covers Waitress. School dependencies, configuration template and all tests now live inside SCHOOL.

Existing root launch commands for python -m SCHOOL.backend, python -m SCHOOL.backend.deploy, test_api.py and test_cartrack.py still work. Keep the existing root virtual environment and private settings if using those commands.

## Repository sections

```
index.html        Home page (links to each feature)
assets/           Shared styles, change rarely
MBS/              Collaborator 1 works only here
SCHOOL/           Collaborator 2 works only here
TOURISM/          Collaborator 3 works only here
```

## Working rules
- Only edit files inside your own section folder. Commits stay isolated, so merge conflicts are rare.
- Each folder has its own `index.html`, `style.css` and `script.js`. Use relative paths.
- Touching `index.html` (root) or `assets/` affects everyone, so tell the team first.
- Use the Flask command above for the School Operations preview.

## Live site
Published with GitHub Pages from the `main` branch: https://danstack1.github.io/lyloOneHub/
