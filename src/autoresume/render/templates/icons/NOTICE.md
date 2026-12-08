# Icons

Small SVG icons used in the resume identity card. They are bundled so compiling needs no network.
All are recolored to white (the card is dark) and stripped of comments and titles; shapes are
unchanged.

- `linkedin.svg`, `github.svg`, `googlescholar.svg`, `spotify.svg`: from
  [Simple Icons](https://simpleicons.org) 16.40.0, license CC0 1.0. The brand logos remain
  trademarks of their owners; they only point to the person's own profiles.
- `link.svg` (generic fallback), `phone.svg`, `globe.svg` (website): from
  [Lucide](https://lucide.dev) (lucide-static 1.89.0), license ISC (Copyright (c) for Lucide
  Contributors; portions Copyright (c) 2013-2022 Cole Bemis, Feather, MIT).

The template picks an icon from the lowercased link label (`icon-files` in `resume.typ`); unknown
labels get `link.svg`.
