# LyloOneHub

Static website with a home page and three feature sections.

```
index.html        Home page (links to each feature)
assets/           Shared styles, change rarely
feature-1/        Collaborator 1 works only here
feature-2/        Collaborator 2 works only here
feature-3/        Collaborator 3 works only here
```

## Working rules
- Only edit files inside your own feature folder. Commits stay isolated, so merge conflicts are rare.
- Each folder has its own `index.html`, `style.css` and `script.js`. Use relative paths.
- Touching `index.html` (root) or `assets/` affects everyone, so tell the team first.
- Preview locally: `python3 -m http.server` then open http://localhost:8000
