# Certificate fonts

Bundled for PDF certificates (see `../certificate_render.py`). Each family is licensed under the
SIL Open Font License 1.1; its licence text sits beside the font files (`OFL-*.txt`).

| Family | Files | Upstream | Used for |
|---|---|---|---|
| Playfair Display | SemiBold, Bold | github.com/clauseggers/Playfair | Certificate titles |
| Cormorant Garamond | Medium, SemiBold, Bold, Medium Italic, SemiBold Italic | github.com/CatharsisFonts/Cormorant | Student names, serif headings |
| Great Vibes | Regular | github.com/googlefonts/great-vibes | Decorative lines only |
| Inter | Regular, Medium, SemiBold, Bold | github.com/rsms/inter | Body text, labels, IDs |

The TTF files are the static instances served by Google Fonts (fonts.gstatic.com); the licence
files come from github.com/google/fonts. ReportLab embeds a subset of each font in every PDF.
