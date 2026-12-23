#!/usr/bin/env python3
"""Click-to-edit PDF text editor.

Install:  pip install pymupdf
Run:      python pdf_text_editor.py [file.pdf]
"""
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

import pymupdf

# Built-in fallback fonts: (regular, bold, italic, bold italic)
FALLBACK = {
    "sans": ("helv", "hebo", "heit", "hebi"),
    "serif": ("tiro", "tibo", "tiit", "tibi"),
    "mono": ("cour", "cobo", "coit", "cobi"),
}


def get_spans(page):
    """Return every run of horizontal text on the page."""
    spans = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            if line["dir"][0] < 0.99:  # skip rotated/vertical text
                continue
            spans += [s for s in line["spans"] if s["text"].strip()]
    return spans


def plain_name(name):
    """'ABCDEF+DejaVu Serif' and 'DejaVuSerif' are the same font."""
    name = name.split("+")[-1].replace(" ", "").replace("-", "").lower()
    return name.removesuffix("book").removesuffix("regular")


def original_font(doc, page, name, text):
    """Embedded font data, if it contains every character we need."""
    for xref, _ext, _type, basefont, *_ in page.get_fonts():
        if plain_name(basefont) != plain_name(name):
            continue
        data = doc.extract_font(xref)[3]
        if not data:
            continue
        try:
            font = pymupdf.Font(fontbuffer=data)
        except Exception:
            continue
        if all(c.isspace() or font.has_glyph(ord(c)) for c in text):
            return data
    return None


def replace_span(doc, page, span, new_text):
    """Remove one span and write new_text in its place.

    Returns True if the original font was reused.
    """
    data = original_font(doc, page, span["font"], new_text)
    if data:
        fontname = f"F{abs(hash(span['font'])) % 100000}"
        font = pymupdf.Font(fontbuffer=data)
    else:
        flags = span["flags"]
        family = "mono" if flags & 8 else "serif" if flags & 4 else "sans"
        style = (1 if flags & 16 else 0) + (2 if flags & 2 else 0)
        fontname = FALLBACK[family][style]
        font = pymupdf.Font(fontname)
        missing = {c for c in new_text if ord(c) > 255}
        if missing:
            raise ValueError("No available font for: " + " ".join(sorted(missing)))

    # Thin strip through the middle, so neighbouring lines are not erased
    r = pymupdf.Rect(span["bbox"])
    r = pymupdf.Rect(r.x0 + 0.5, r.y0 + r.height * 0.35,
                     r.x1 - 0.5, r.y1 - r.height * 0.35)
    page.add_redact_annot(r, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)

    if not new_text:
        return bool(data)

    x, y = span["origin"]
    size = span["size"]
    width = font.text_length(new_text, size)
    room = page.rect.width - x - 5
    if width > room > 0:  # shrink rather than run off the page
        size *= room / width

    if data:
        page.insert_font(fontname=fontname, fontbuffer=data)
    color = tuple(c / 255 for c in pymupdf.sRGB_to_rgb(span["color"]))
    page.insert_text((x, y), new_text, fontname=fontname,
                     fontsize=size, color=color)
    return bool(data)


class Editor:
    def __init__(self, root, path=None):
        self.root = root
        self.doc = None
        self.page_no = 0
        self.zoom = 1.5
        self.undo_stack = []
        self.dirty = False

        bar = tk.Frame(root)
        bar.pack(fill="x")
        for label, cmd in [("Open", self.open), ("Save As", self.save),
                           ("Undo", self.undo), ("◀", lambda: self.turn(-1)),
                           ("▶", lambda: self.turn(1)),
                           ("Zoom −", lambda: self.scale(0.8)),
                           ("Zoom +", lambda: self.scale(1.25))]:
            tk.Button(bar, text=label, command=cmd).pack(side="left", padx=2, pady=4)
        self.status = tk.Label(bar, text="Open a PDF to start")
        self.status.pack(side="left", padx=10)

        frame = tk.Frame(root)
        frame.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(frame, bg="#777", width=900, height=700)
        ys = tk.Scrollbar(frame, orient="vertical", command=self.canvas.yview)
        xs = tk.Scrollbar(frame, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(
            -1 if e.delta > 0 else 1, "units"))
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))
        root.protocol("WM_DELETE_WINDOW", self.close)

        if path:
            self.load(path)

    def confirm_discard(self):
        return not self.dirty or messagebox.askyesno(
            "Unsaved changes", "Discard your unsaved changes?")

    def open(self):
        if not self.confirm_discard():
            return
        path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf")])
        if path:
            self.load(path)

    def load(self, path):
        try:
            doc = pymupdf.open(path)
            if not doc.is_pdf:
                raise ValueError("Not a PDF file")
            if doc.needs_pass:
                pw = simpledialog.askstring("Password", "PDF password:", show="*")
                if not doc.authenticate(pw or ""):
                    raise ValueError("Wrong password")
            for page in doc:
                if page.rotation:
                    page.remove_rotation()
        except Exception as e:
            messagebox.showerror("Cannot open", str(e))
            return
        self.doc, self.path = doc, path
        self.page_no, self.undo_stack, self.dirty = 0, [], False
        self.show()

    def show(self):
        if not self.doc:
            return
        page = self.doc[self.page_no]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(self.zoom, self.zoom), alpha=False)
        self.image = tk.PhotoImage(data=pix.tobytes("ppm"))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.image)
        self.canvas.configure(scrollregion=(0, 0, pix.width, pix.height))
        for span in get_spans(page):
            self.canvas.create_rectangle(
                *[v * self.zoom for v in span["bbox"]], outline="#9cc3ff")
        self.status.config(
            text=f"Page {self.page_no + 1}/{len(self.doc)} — click text to edit")

    def click(self, event):
        if not self.doc:
            return
        point = pymupdf.Point(self.canvas.canvasx(event.x) / self.zoom,
                              self.canvas.canvasy(event.y) / self.zoom)
        page = self.doc[self.page_no]
        span = next((s for s in get_spans(page)
                     if point in pymupdf.Rect(s["bbox"])), None)
        if not span:
            return
        new = simpledialog.askstring("Edit text", "Change to (empty = delete):",
                                     initialvalue=span["text"], parent=self.root)
        if new is None or new == span["text"]:
            return
        snapshot = self.doc.tobytes()
        try:
            same_font = replace_span(self.doc, page, span, new)
        except Exception as e:
            self.doc = pymupdf.open("pdf", snapshot)
            messagebox.showerror("Edit failed", str(e))
            return
        self.undo_stack = self.undo_stack[-19:] + [snapshot]
        self.dirty = True
        self.show()
        if not same_font:
            self.status.config(text="Edited (used a similar font)")

    def undo(self):
        if self.undo_stack:
            self.doc = pymupdf.open("pdf", self.undo_stack.pop())
            self.dirty = True
            self.show()

    def turn(self, step):
        if self.doc:
            self.page_no = max(0, min(len(self.doc) - 1, self.page_no + step))
            self.show()

    def scale(self, factor):
        self.zoom = max(0.5, min(4, self.zoom * factor))
        self.show()

    def save(self):
        if not self.doc:
            return
        out = filedialog.asksaveasfilename(defaultextension=".pdf",
                                           filetypes=[("PDF files", "*.pdf")])
        if not out:
            return
        try:
            data = self.doc.tobytes(garbage=3, deflate=True)
            with open(out, "wb") as f:
                f.write(data)
        except Exception as e:
            messagebox.showerror("Save failed", str(e))
            return
        self.dirty = False
        self.status.config(text="Saved")

    def close(self):
        if self.confirm_discard():
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    root.title("PDF Text Editor")
    Editor(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()
