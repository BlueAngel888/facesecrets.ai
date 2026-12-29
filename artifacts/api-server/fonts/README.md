# Report fonts

Static instances of Google Fonts families, all under the SIL Open Font License 1.1
(https://openfontlicense.org). They are embedded (subset) in the PDF reports so every
language renders correctly, including Romanian diacritics, Chinese, Japanese and Arabic.

| File | Family | Used for |
| --- | --- | --- |
| PlayfairDisplay-*.ttf | Playfair Display | headings (Latin scripts) |
| SourceSans3-*.ttf | Source Sans 3 | body text (Latin scripts) |
| NotoNaskhArabic-*.ttf | Noto Naskh Arabic | Arabic reports |
| NotoSansSC-Regular.ttf | Noto Sans SC | Chinese reports |
| NotoSansJP-Regular.ttf | Noto Sans JP | Japanese reports |

The variable fonts from github.com/google/fonts were instantiated with
`fontTools.varLib.instancer` (wght 400 / 600 / 700) because ReportLab needs static TrueType files.
