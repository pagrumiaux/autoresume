// One-page resume, sidebar layout (P0.S10 direction, examples/layouts/sidebar.typ).
// Input: one JSON string in `sys.inputs.data`, already resolved to one language.
// Every key must be present; null is allowed only for phone, topic and end. Optional: category_titles {category id: heading}, used for skill headings
// (fallback: built-in languages/data titles, then the raw category id).
// The text size adapts: the largest body size in a bounded range that fits one page is used
// (headings, spacing and insets scale with it). If even the minimum overflows, the minimum is
// kept and the overflow flows to a second page; the page-count check of P0.S12 catches it.
// Link icons live in icons/ (see icons/NOTICE.md); unknown link labels get a generic icon.
// Keys: lang ("fr"|"en"), name, phone, links [{label, url}], headline, summary (optional, may be
// absent or null: nothing is printed),
// skills [{label, category}], education [{institution, degree, topic, start, end}],
// experiences [{org, role, start, end, bullets}], projects [{name, bullets}].
// Skills of category "soft" are never printed (they only tag bullets for selection).

#let d = json(bytes(sys.inputs.data))
#let fr = d.lang == "fr"
// Calibration option (set only by scripts/calibrate_fit.py): thin red line at the measured bottom
// of each column on page 1. Off by default.
#let calibrate = sys.inputs.at("calibrate", default: none) != none

#let titles = if fr {
  (skills: "Compétences", education: "Formation", experience: "Expérience", projects: "Projets",
   present: "Aujourd'hui")
} else {
  (skills: "Skills", education: "Education", experience: "Experience", projects: "Projects",
   present: "Present")
}
#let category-titles = if fr {
  (languages: "Langages", data: "Données")
} else {
  (languages: "Languages", data: "Data")
}

#let accent = rgb("#1f4e79")
#let side-bg = rgb("#eef2f7")
#let muted = rgb("#555555")

#set page(
  paper: "a4",
  margin: 0pt,
  background: place(top + left, rect(width: 6.2cm, height: 100%, fill: side-bg)),
)
#set text(font: "Libertinus Serif")

// Body size candidates, largest first: the first one that fits one page is used.
#let body-min = 9
#let body-max = 11
#let body-step = 0.25
#let candidates = range(int((body-max - body-min) / body-step) + 1).map(i => (body-max - i * body-step) * 1pt)

// Left-over height is spread as extra gaps in each column independently. One gap unit `u` goes
// 3u between job experiences, 2u before a later section (Education, Projects), 1u between
// other entries; `gap-cap` bounds u so nothing looks stretched (experiences: at most 0.9cm).
#let gap-cap = 0.3cm
#let gap-step = 0.5pt
// The list ends with an exact 0pt: the cap is not a multiple of the step, so the last stepped
// value is a sliver above zero, and content that fills the page to the hundredth of a point
// would fit no gap at all (`find` returns none and `3 * none` fails).
#let gaps = range(int(gap-cap / gap-step) + 1).map(i => gap-cap - i * gap-step).filter(g => g >= gap-step) + (0pt,)

// Icon file per link label (lowercased); anything else gets the generic link icon.
#let icon-files = (
  "linkedin": "linkedin", "github": "github", "scholar": "googlescholar",
  "google scholar": "googlescholar", "spotify": "spotify", "website": "globe",
  "site web": "globe", "site": "globe",
)
#let icon-path(label) = "icons/" + icon-files.at(lower(label), default: "link") + ".svg"

#let years(start, end) = if end == none or end == start {
  str(start)
} else {
  str(start) + " – " + str(end)
}

// A link is clickable; a value without a scheme ("github.com/you") gets https://.
#let url-of(value) = if value.contains("://") { value } else { "https://" + value }

#let given-titles = d.at("category_titles", default: (:))
#let heading-of(key) = given-titles.at(key, default: category-titles.at(key, default: key))
#let visible-skills = d.skills.filter(s => s.category != "soft")
#let skill-groups = {
  let order = ()
  for s in visible-skills {
    if s.category not in order { order.push(s.category) }
  }
  order.map(key => (
    title: heading-of(key),
    labels: visible-skills.filter(s => s.category == key).map(s => s.label),
  ))
}
// Only the first character of the first label of a group is uppercased; the other labels are
// printed exactly as given.
#let capitalize-first(labels) = labels.enumerate().map(((i, s)) => if i == 0 and s.len() > 0 {
  upper(s.first()) + s.slice(s.first().len())
} else { s })
#let summary = d.at("summary", default: none)

// The whole resume at body size `b`. Every other size, spacing and inset scales with it.
// `um` / `us`: gap unit in the main column / the sidebar. `part` is "both", or "main" / "side"
// to measure one column alone (the other one is left empty).
#let build(b, um, us, part: "both") = {
  let k = b / 9.5pt
  set text(size: b)
  set par(leading: 0.5em)
  set list(spacing: 0.45em, indent: 0pt, body-indent: 0.5em)

  // Section title of both columns: uppercase, accent, short accent bar. `extra` is added above
  // (zero for the first section, so both columns start at the same height).
  let section(title, body, extra: 0pt) = block(above: 1.1em + extra, below: 0pt)[
    #text(size: 1.3 * b, weight: "bold", fill: accent)[#upper(title)]
    #v(-0.55em)
    #line(length: 1.2cm * k, stroke: 1.2pt + accent)
    #v(0.1em)
    #body
  ]
  // Clear space above a later section (Education, Projects): fixed part plus 2 gap units.
  let later(u) = 1.2em + 2 * u

  // Identity card: name, phone on its own row, then links in two columns with icons.
  let icon(path) = box(height: 0.9em, baseline: 0.12em, image(path, height: 100%))
  let identity = {
    set text(fill: white)
    set par(leading: 0.55em)
    text(size: 1.58 * b, weight: "bold")[#d.name]
    v(0.7em)
    if d.phone != none { text(size: 1.2 * b)[#icon("icons/phone.svg") #h(0.3em) #d.phone] }
    set text(size: 0.95 * b)
    if d.links.len() > 0 {
      v(0.55em)
      grid(
        columns: (1fr, 1fr),
        column-gutter: 0.3em,
        row-gutter: 0.45em,
        ..d.links.map(l => [#icon(icon-path(l.label)) #h(0.25em) #link(url-of(l.url))[#l.label]]),
      )
    }
  }

  let headline = {
    text(size: 1.37 * b, style: "italic", fill: accent)[#d.headline]
    if summary != none and summary != "" {
      v(0.2em)
      text(size: b + 1pt, summary)
    }
  }

  let sidebar-rest = if part == "main" { [] } else {
    if skill-groups.len() > 0 {
      section(titles.skills)[
        #for (i, g) in skill-groups.enumerate() [
          #v(if i > 0 { 0.4em + us } else { 0pt })
          #text(weight: "bold")[#g.title] \
          #text(fill: muted)[#capitalize-first(g.labels).join(", ")]
        ]
      ]
    }
    if d.education.len() > 0 {
      section(titles.education, extra: later(us))[
        #for (i, e) in d.education.enumerate() [
          #v(if i > 0 { 0.5em + us } else { 0pt })
          #text(weight: "bold")[#e.degree] \
          #e.institution \
          #if e.topic != none [#text(style: "italic")[#e.topic] \ ]
          #text(fill: muted)[#years(e.start, e.end)]
        ]
      ]
    }
  }

  let main-rest = if part == "side" { [] } else {
    section(titles.experience)[
      #for (i, exp) in d.experiences.enumerate() [
        #block(above: 0.9em + if i > 0 { 3 * um } else { 0pt }, below: 0pt, breakable: false,
          width: 100%, stroke: (left: 2pt + accent), inset: (left: 0.35cm * k, y: 0.1cm * k))[
          #text(weight: "bold")[#exp.role], #exp.org #h(1fr)
          #box(text(fill: muted)[#years(exp.start, if exp.end == none { titles.present } else { exp.end })]) \
          #for bl in exp.bullets [- #bl]
        ]
      ]
    ]
    if d.projects.len() > 0 {
      section(titles.projects, extra: later(um))[
        #for (i, p) in d.projects.enumerate() [
          #block(above: 0.8em + if i > 0 { um } else { 0pt }, below: 0pt, breakable: false,
            width: 100%)[
            #text(weight: "bold", fill: accent)[#p.name] \
            #for bl in p.bullets [- #bl]
          ]
        ]
      ]
    }
  }

  // 2x2 grid: row 1 (identity | headline + summary) has one height for both cells, so the
  // first section of each column starts at the same vertical position in row 2.
  grid(
    columns: (6.2cm, 1fr),
    grid.cell(fill: accent, inset: (x: 0.8cm, y: 0.9cm * k), identity),
    grid.cell(inset: (x: 1cm, top: 1.2cm * k, bottom: 0.2cm * k), headline),
    grid.cell(inset: (x: 0.8cm, top: 0.5cm * k, bottom: 1.2cm * k), sidebar-rest),
    grid.cell(inset: (x: 1cm, top: 0.5cm * k, bottom: 1.2cm * k), main-rest),
  )
}

// Red lines at the bottom of the content of each column (page 1), `blank-*` being the fraction of
// the page height left empty below it. Placed on the page, so they do not move the layout.
#let marks(size, blank-main, blank-side) = {
  let red = 0.6pt + rgb("#ff0000")
  let at(blank, x, len) = place(
    top + left,
    dx: x,
    dy: calc.min(size.height * (1 - blank), size.height - 1pt),
    line(length: len, stroke: red),
  )
  at(blank-side, 0pt, 6.2cm)
  at(blank-main, 6.2cm, size.width - 6.2cm)
}

// Largest candidate that fits the page height; the minimum (no spreading) when none does. With
// the size fixed, each column then takes the largest gap unit that still fits the page.
#context layout(size => {
  let fits(b, um, us, part: "both") = (
    measure(width: size.width, build(b, um, us, part: part)).height <= size.height
  )
  let fit = candidates.find(b => fits(b, 0pt, 0pt))
  // The chosen body size (points) is exposed as metadata for `render_decision_report`.
  let chosen = if fit == none { candidates.last() } else { fit }
  [#metadata(chosen / 1pt) <body-size>]
  if fit == none {
    // Page 1 is full: no blank.
    [#metadata((main: 0.0, side: 0.0)) <blanks>]
    if calibrate { marks(size, 0.0, 0.0) }
    build(candidates.last(), 0pt, 0pt)
  } else {
    let um = gaps.find(g => fits(fit, g, 0pt, part: "main"))
    let us = gaps.find(g => fits(fit, 0pt, g, part: "side"))
    // Empty height of each column once its gaps are at the cap, as a fraction of the page height
    // (a column alone is measured with the other one left empty).
    let blank(u, part) = calc.max(0.0, 1.0 - measure(width: size.width, build(
      fit, if part == "main" { u } else { 0pt }, if part == "side" { u } else { 0pt }, part: part,
    )).height / size.height)
    let (bm, bs) = (blank(um, "main"), blank(us, "side"))
    [#metadata((main: bm, side: bs)) <blanks>]
    if calibrate { marks(size, bm, bs) }
    build(fit, um, us)
  }
})
