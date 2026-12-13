"""A small label by the mouse, with more about the list cell it points at."""

import tkinter as tk


class CellHover:
    def __init__(self, tree, text_for, colors):
        """text_for(row, column): the text for a cell, or "" for none. colors(): (background, text, border)."""
        self.tree = tree
        self.text_for = text_for
        self.colors = colors
        self._window = None
        self._text = ""
        tree.bind("<Motion>", lambda e: self._look(), add="+")

    def _text_here(self):
        """The text for the cell under the mouse (asked again and again: the list can change or scroll)."""
        tree = self.tree
        x, y = tree.winfo_pointerxy()
        if tree.winfo_containing(x, y) is not tree:
            return ""
        x, y = x - tree.winfo_rootx(), y - tree.winfo_rooty()
        if tree.identify_region(x, y) != "cell":
            return ""
        return self.text_for(tree.identify_row(y), tree.column(tree.identify_column(x), "id"))

    def _look(self):
        text = self._text_here()
        if not text:
            self.hide()
            return
        if text != self._text:
            self.hide()
            self._show(text)
        self._place()

    def _show(self, text):
        panel, fg, border = self.colors()
        self._text = text
        window = self._window = tk.Toplevel(self.tree, bg=border)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        tk.Label(window, text=text, bg=panel, fg=fg, font=("Segoe UI", 10), padx=10, pady=5).pack(padx=1, pady=1)
        window.update_idletasks()
        self._place()
        window.deiconify()
        window.after(150, self._still_there, window)

    def _place(self):
        """Below the mouse, but not past the right edge of the player."""
        x, y = self.tree.winfo_pointerxy()
        main = self.tree.winfo_toplevel()
        right = main.winfo_rootx() + main.winfo_width() - self._window.winfo_reqwidth() - 4
        self._window.geometry(f"+{min(x + 12, right)}+{y + 20}")

    def _still_there(self, window):
        if window is self._window:
            if self._text_here() == self._text:
                window.after(150, self._still_there, window)
            else:
                self.hide()

    def hide(self):
        if self._window is not None:
            self._window.destroy()
            self._window, self._text = None, ""
