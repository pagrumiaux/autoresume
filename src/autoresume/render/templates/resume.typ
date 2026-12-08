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
#let body-max = 10.5
#let body-step = 0.25
#let candidates = range(int((body-max - body-min) / body-step) + 1).map(i => (body-max - i * body-step) * 1pt)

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
#let summary = d.at("summary", default: none)

// The whole resume at body size `b`. Every other size, spacing and inset scales with it.
#let build(b) = {
  let k = b / 9.5pt
  set text(size: b)
  set par(leading: 0.5em)
  set list(spacing: 0.45em, indent: 0pt, body-indent: 0.5em)

  // Sidebar section: title with a short accent bar.
  let side-section(title, body) = block(above: 1.1em, below: 0pt)[
    #text(size: 1.05 * b, weight: "bold", fill: accent)[#upper(title)]
    #v(-0.55em)
    #line(length: 1.2cm * k, stroke: 1.2pt + accent)
    #v(0.1em)
    #body
  ]

  // Main-column section: accent title with a full-width rule.
  let main-section(title, body) = block(above: 1.1em, below: 0pt)[
    #text(size: 1.26 * b, weight: "bold", fill: accent)[#title]
    #v(-0.5em)
    #line(length: 100%, stroke: 0.5pt + accent)
    #v(0.2em)
    #body
  ]

  // Identity card: name, phone on its own row, then links in two columns with icons.
  let icon(path) = box(height: 0.9em, baseline: 0.12em, image(path, height: 100%))
  let identity = {
    set text(fill: white)
    set par(leading: 0.55em)
    text(size: 1.58 * b, weight: "bold")[#d.name]
    v(0.7em)
    set text(size: 0.95 * b)
    if d.phone != none { [#icon("icons/phone.svg") #h(0.3em) #d.phone] }
    if d.links.len() > 0 {
      v(0.45em)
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
      summary
    }
  }

  let sidebar-rest = {
    if skill-groups.len() > 0 {
      side-section(titles.skills)[
        #for g in skill-groups [
          #text(weight: "bold")[#g.title] \
          #text(fill: muted)[#g.labels.join(", ")]
          #v(0.4em)
        ]
      ]
    }
    if d.education.len() > 0 {
      side-section(titles.education)[
        #for e in d.education [
          #text(weight: "bold")[#e.degree] \
          #e.institution \
          #if e.topic != none [#text(style: "italic")[#e.topic] \ ]
          #text(fill: muted)[#years(e.start, e.end)]
          #v(0.5em)
        ]
      ]
    }
  }

  let main-rest = {
    main-section(titles.experience)[
      #for exp in d.experiences [
        #block(above: 0.9em, below: 0pt, breakable: false, width: 100%,
          stroke: (left: 2pt + accent), inset: (left: 0.35cm * k, y: 0.1cm * k))[
          #text(weight: "bold")[#exp.role], #exp.org #h(1fr)
          #text(fill: muted)[#years(exp.start, if exp.end == none { titles.present } else { exp.end })] \
          #for bl in exp.bullets [- #bl]
        ]
      ]
    ]
    if d.projects.len() > 0 {
      main-section(titles.projects)[
        #for p in d.projects [
          #block(above: 0.8em, below: 0pt, breakable: false, width: 100%)[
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
    grid.cell(inset: (x: 0.8cm, y: 0.2cm * k), sidebar-rest),
    grid.cell(inset: (x: 1cm, top: 0.2cm * k, bottom: 1.2cm * k), main-rest),
  )
}

// Largest candidate that fits the page height; the minimum when none does.
#context layout(size => {
  let fit = candidates.find(b => measure(width: size.width, build(b)).height <= size.height)
  build(if fit == none { candidates.last() } else { fit })
})
