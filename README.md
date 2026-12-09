# LyloOneHub

Static website with a home page and three feature sections.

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
- Preview locally: `python3 -m http.server` then open http://localhost:8000

## Live site
Published with GitHub Pages from the `main` branch: https://danstack1.github.io/lyloOneHub/
