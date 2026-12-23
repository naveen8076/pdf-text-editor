# PDF Text Editor

Click any text in a PDF and change it, right in your browser.

- **Web version:** open `index.html` (or the GitHub Pages link). Nothing is uploaded: the PDF is processed locally with [mupdf.js](https://github.com/ArtifexSoftware/mupdf.js).
- **Desktop version:** `pip install pymupdf`, then `python pdf_text_editor.py [file.pdf]`.

## How to use

1. Open a PDF (button or drag and drop).
2. Click a boxed piece of text, type the new text, press **Enter** (Esc cancels, empty deletes).
3. Click **Save** to download the edited PDF.

Shortcuts: Ctrl+Z undo, Ctrl+S save, Ctrl+O open, arrow keys / PageUp / PageDown to change page.

The original font is reused when it contains every character you type; otherwise a similar standard font is used.

## License

AGPL-3.0, because it uses MuPDF / PyMuPDF. See [LICENSE](LICENSE).
