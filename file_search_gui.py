

import os
import csv
import json
import queue
import threading
import subprocess
import sys
import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from search_engine import FileSearchEngine, SearchFilters, SearchCancelled, find_duplicates

HISTORY_FILE = os.path.join(os.path.expanduser("~"), ".smart_file_search_history.json")
MAX_HISTORY = 15


class SmartFileSearch:
    def __init__(self, root):
        self.root = root
        self.root.title("Samsung Innovation Campus - Smart File Search Dashboard")
        self.root.geometry("1250x820")
        self.root.minsize(1000, 650)

        # --- COLOR PALETTE ---
        self.COLOR_BG = "#F7FAFC"
        self.COLOR_CARD = "#FFFFFF"
        self.COLOR_PRIMARY = "#1A365D"
        self.COLOR_ACCENT = "#2A4365"
        self.COLOR_TEXT = "#2D3748"
        self.COLOR_BORDER = "#E2E8F0"
        self.COLOR_ALT_ROW = "#F8FAFC"

        self.root.configure(bg=self.COLOR_BG)

        # --- STATE ---
        self.engine = FileSearchEngine()
        self.result_queue = queue.Queue()
        self.worker_thread = None
        self.is_searching = False
        self.all_records = []          # keeps FileRecord objects for export/sort
        self.search_history = self._load_history()
        self.sort_state = {}           # column -> ascending bool

        self.total = tk.StringVar(value="0")
        self.match = tk.StringVar(value="0")
        self.path = tk.StringVar()

        self._build_style()
        self._build_ui()
        self._poll_queue()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ #
    # UI CONSTRUCTION
    # ------------------------------------------------------------------ #
    def _build_style(self):
        style = ttk.Style()
        style.theme_use("clam")

        style.configure(".", background=self.COLOR_BG, foreground=self.COLOR_TEXT)
        style.configure("TLabelframe", background=self.COLOR_CARD, bordercolor=self.COLOR_BORDER, borderwidth=1)
        style.configure("TLabelframe.Label", background=self.COLOR_CARD, foreground=self.COLOR_PRIMARY,
                         font=("Segoe UI", 10, "bold"))
        style.configure("TFrame", background=self.COLOR_BG)
        style.configure("TLabel", background=self.COLOR_BG, foreground=self.COLOR_TEXT, font=("Segoe UI", 10))
        style.configure("TEntry", fieldbackground="#FFFFFF", bordercolor=self.COLOR_BORDER, font=("Segoe UI", 10))
        style.configure("TCombobox", fieldbackground="#FFFFFF", bordercolor=self.COLOR_BORDER, font=("Segoe UI", 10))
        style.configure("TCheckbutton", background=self.COLOR_CARD, font=("Segoe UI", 9))
        style.configure("TButton", font=("Segoe UI", 10, "bold"), borderwidth=1, padding=6)
        style.configure("Accent.TButton", background=self.COLOR_ACCENT, foreground="white")
        style.map("Accent.TButton", background=[("active", "#1A365D")])
        style.configure("Danger.TButton", background="#C53030", foreground="white")
        style.map("Danger.TButton", background=[("active", "#9B2C2C")])
        style.configure("Treeview", font=("Segoe UI", 10), rowheight=26, background="#FFFFFF",
                         fieldbackground="#FFFFFF")
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background=self.COLOR_BORDER,
                         foreground=self.COLOR_PRIMARY, relief="flat")
        style.map("Treeview", background=[("selected", "#3182CE")], foreground=[("selected", "white")])
        style.configure("Horizontal.TProgressbar", troughcolor=self.COLOR_BORDER, background=self.COLOR_ACCENT)

    def _build_ui(self):
        # Header
        header_frame = tk.Frame(self.root, bg=self.COLOR_PRIMARY, height=70)
        header_frame.pack(fill="x", side="top")
        header_frame.pack_propagate(False)
        tk.Label(header_frame, text="Smart File Search Dashboard", font=("Segoe UI", 18, "bold"),
                 fg="white", bg=self.COLOR_PRIMARY).pack(side="left", padx=20, pady=15)
        ttk.Button(header_frame, text="🧬 Find Duplicates", command=self.open_duplicate_finder)\
            .pack(side="right", padx=20)

        # Filters
        search_frame = ttk.LabelFrame(self.root, text=" Search Filters ", padding=20)
        search_frame.pack(fill="x", padx=20, pady=15)
        search_frame.columnconfigure(1, weight=1)
        search_frame.columnconfigure(3, weight=1)

        ttk.Label(search_frame, text="Folder Path / History").grid(row=0, column=0, sticky="w", pady=6)
        self.path_combobox = ttk.Combobox(search_frame, textvariable=self.path, values=self.search_history)
        self.path_combobox.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(10, 10))
        ttk.Button(search_frame, text="Browse...", command=self.browse).grid(row=0, column=3, sticky="w")

        ttk.Label(search_frame, text="File Name (contains / regex)").grid(row=1, column=0, sticky="w", pady=6)
        self.name = ttk.Entry(search_frame)
        self.name.grid(row=1, column=1, sticky="ew", padx=(10, 10))

        self.use_regex_var = tk.BooleanVar(value=False)
        self.case_sensitive_var = tk.BooleanVar(value=False)
        opt_frame = ttk.Frame(search_frame)
        opt_frame.grid(row=1, column=2, columnspan=2, sticky="w")
        ttk.Checkbutton(opt_frame, text="Use regex", variable=self.use_regex_var).pack(side="left", padx=5)
        ttk.Checkbutton(opt_frame, text="Case sensitive", variable=self.case_sensitive_var).pack(side="left", padx=5)

        ttk.Label(search_frame, text="Extension (e.g. .txt)").grid(row=2, column=0, sticky="w", pady=6)
        self.ext = ttk.Entry(search_frame)
        self.ext.grid(row=2, column=1, sticky="ew", padx=(10, 10))

        ttk.Label(search_frame, text="Min Size (KB)").grid(row=2, column=2, sticky="w", pady=6)
        self.min_size = ttk.Entry(search_frame)
        self.min_size.grid(row=2, column=3, sticky="ew")

        ttk.Label(search_frame, text="Max Size (KB)").grid(row=3, column=0, sticky="w", pady=6)
        self.max_size = ttk.Entry(search_frame)
        self.max_size.grid(row=3, column=1, sticky="ew", padx=(10, 10))

        ttk.Label(search_frame, text="Modified After (YYYY-MM-DD)").grid(row=3, column=2, sticky="w", pady=6)
        self.mod_after = ttk.Entry(search_frame)
        self.mod_after.grid(row=3, column=3, sticky="ew")

        ttk.Label(search_frame, text="Modified Before (YYYY-MM-DD)").grid(row=4, column=0, sticky="w", pady=6)
        self.mod_before = ttk.Entry(search_frame)
        self.mod_before.grid(row=4, column=1, sticky="ew", padx=(10, 10))

        btn_frame = ttk.Frame(search_frame)
        btn_frame.grid(row=5, column=0, columnspan=4, sticky="e", pady=(15, 0))
        ttk.Button(btn_frame, text="🧹 Clear All", command=self.clear).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="💾 Save (.txt)", command=lambda: self.save("txt")).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="📊 Save (.csv)", command=lambda: self.save("csv")).pack(side="left", padx=5)
        self.cancel_btn = ttk.Button(btn_frame, text="⛔ Cancel", style="Danger.TButton",
                                      command=self.cancel_search, state="disabled")
        self.cancel_btn.pack(side="left", padx=5)
        self.search_btn = ttk.Button(btn_frame, text="🔍 Search Files", style="Accent.TButton",
                                      command=self.search)
        self.search_btn.pack(side="left", padx=5)

        # Progress bar
        self.progress = ttk.Progressbar(self.root, mode="indeterminate")
        self.progress.pack(fill="x", padx=20)

        # KPI cards
        dash = tk.Frame(self.root, bg=self.COLOR_BG)
        dash.pack(fill="x", padx=20, pady=5)

        card1 = ttk.LabelFrame(dash, text=" Total Files Scanned ", padding=12)
        card1.pack(side="left", fill="both", expand=True, padx=(0, 10))
        tk.Label(card1, textvariable=self.total, font=("Segoe UI", 20, "bold"), fg=self.COLOR_PRIMARY,
                 bg=self.COLOR_CARD).pack(anchor="center")

        card2 = ttk.LabelFrame(dash, text=" Matched Files ", padding=12)
        card2.pack(side="left", fill="both", expand=True, padx=(10, 0))
        tk.Label(card2, textvariable=self.match, font=("Segoe UI", 20, "bold"), fg="#2F855A",
                 bg=self.COLOR_CARD).pack(anchor="center")

        # Results
        result_frame = ttk.LabelFrame(self.root, text=" Search Results  (click a column header to sort, "
                                                        "right-click a row for actions) ", padding=10)
        result_frame.pack(fill="both", expand=True, padx=20, pady=15)

        columns = ("File Name", "Extension", "Size (KB)", "Modified", "Location")
        self.tree = ttk.Treeview(result_frame, columns=columns, show="headings")
        widths = {"File Name": 220, "Extension": 90, "Size (KB)": 100, "Modified": 150, "Location": 420}
        for col in columns:
            self.tree.heading(col, text=col, command=lambda c=col: self.sort_by(c))
            self.tree.column(col, width=widths[col], anchor="w" if col in ("File Name", "Location") else "center")

        self.tree.tag_configure('oddrow', background=self.COLOR_ALT_ROW)
        self.tree.tag_configure('evenrow', background="#FFFFFF")

        scrollbar = ttk.Scrollbar(result_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self._build_context_menu()

        # Status bar
        self.status = tk.Label(self.root, text=" Ready", relief="sunken", bd=1, anchor="w",
                                bg=self.COLOR_BORDER, fg=self.COLOR_TEXT, font=("Segoe UI", 9))
        self.status.pack(side="bottom", fill="x")

    def _build_context_menu(self):
        self.context_menu = tk.Menu(self.root, tearoff=0)
        self.context_menu.add_command(label="Open File", command=self.open_selected_file)
        self.context_menu.add_command(label="Open Containing Folder", command=self.open_selected_folder)
        self.context_menu.add_command(label="Copy Path", command=self.copy_selected_path)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="Delete File", command=self.delete_selected_file)
        self.tree.bind("<Button-3>", self._show_context_menu)   # Windows/Linux right-click
        self.tree.bind("<Button-2>", self._show_context_menu)   # macOS right-click (varies)

    def _show_context_menu(self, event):
        row_id = self.tree.identify_row(event.y)
        if row_id:
            self.tree.selection_set(row_id)
            self.context_menu.post(event.x_root, event.y_root)

    # ------------------------------------------------------------------ #
    # HISTORY PERSISTENCE
    # ------------------------------------------------------------------ #
    def _load_history(self):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _save_history(self):
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(self.search_history, f)
        except OSError:
            pass  # non-critical - don't interrupt the user over this

    def _remember_folder(self, folder):
        if folder in self.search_history:
            self.search_history.remove(folder)
        self.search_history.insert(0, folder)
        self.search_history = self.search_history[:MAX_HISTORY]
        self.path_combobox["values"] = self.search_history
        self._save_history()

    # ------------------------------------------------------------------ #
    # SEARCH (runs in a background thread so the UI never freezes)
    # ------------------------------------------------------------------ #
    def browse(self):
        folder = filedialog.askdirectory()
        if folder:
            self.path.set(folder)

    def _parse_date(self, text, field_label):
        text = text.strip()
        if not text:
            return None
        try:
            return datetime.datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError:
            raise ValueError(f"'{field_label}' must be in YYYY-MM-DD format.")

    def search(self):
        if self.is_searching:
            return

        folder = self.path.get().strip()
        if not folder:
            messagebox.showerror("Validation Error", "Please select or type a target folder to scan.")
            return
        if not os.path.isdir(folder):
            messagebox.showerror("Validation Error", "The selected folder path does not exist.")
            return

        try:
            min_size = float(self.min_size.get()) if self.min_size.get().strip() else None
            max_size = float(self.max_size.get()) if self.max_size.get().strip() else None
            mod_after = self._parse_date(self.mod_after.get(), "Modified After")
            mod_before = self._parse_date(self.mod_before.get(), "Modified Before")
        except ValueError as e:
            messagebox.showerror("Validation Error", str(e))
            return

        filters = SearchFilters(
            folder=folder,
            name_contains=self.name.get(),
            use_regex=self.use_regex_var.get(),
            case_sensitive=self.case_sensitive_var.get(),
            extension=self.ext.get(),
            min_size_kb=min_size,
            max_size_kb=max_size,
            modified_after=mod_after,
            modified_before=mod_before,
        )

        self._remember_folder(folder)

        # Reset UI state
        self.tree.delete(*self.tree.get_children())
        self.all_records = []
        self.total.set("0")
        self.match.set("0")
        self.status.config(text=" Scanning directory structure...")
        self.search_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.progress.start(12)
        self.is_searching = True

        self.worker_thread = threading.Thread(target=self._run_search_worker, args=(filters,), daemon=True)
        self.worker_thread.start()

    def _run_search_worker(self, filters):
        """Runs on a background thread. Only pushes results to a queue -
        never touches Tkinter widgets directly, since Tk is not thread-safe."""
        try:
            def on_match(record):
                self.result_queue.put(("match", record))

            def on_progress(total, matched):
                self.result_queue.put(("progress", (total, matched)))

            total, matched = self.engine.run(filters, on_match, on_progress)
            self.result_queue.put(("done", (total, matched)))
        except SearchCancelled:
            self.result_queue.put(("cancelled", None))
        except Exception as e:  # surface unexpected errors instead of dying silently
            self.result_queue.put(("error", str(e)))

    def cancel_search(self):
        self.engine.cancel()
        self.status.config(text=" Cancelling...")

    def _poll_queue(self):
        """Runs on the main thread every 80ms, draining whatever the
        worker thread has produced so far. This is the standard safe
        pattern for combining threading with Tkinter."""
        try:
            while True:
                kind, payload = self.result_queue.get_nowait()

                if kind == "match":
                    record = payload
                    self.all_records.append(record)
                    idx = len(self.all_records)
                    row_tag = 'evenrow' if idx % 2 == 0 else 'oddrow'
                    self.tree.insert("", tk.END, values=(
                        record.name, record.extension, f"{record.size_kb:,}",
                        record.modified.strftime("%Y-%m-%d %H:%M"), record.path
                    ), tags=(row_tag,))

                elif kind == "progress":
                    total, matched = payload
                    self.total.set(f"{total:,}")
                    self.match.set(f"{matched:,}")

                elif kind == "done":
                    total, matched = payload
                    self.total.set(f"{total:,}")
                    self.match.set(f"{matched:,}")
                    self.status.config(text=f" Completed. Found {matched:,} matches out of {total:,} files scanned.")
                    self._finish_search()

                elif kind == "cancelled":
                    self.status.config(text=" Search cancelled by user.")
                    self._finish_search()

                elif kind == "error":
                    messagebox.showerror("Search Error", f"An error occurred while scanning:\n{payload}")
                    self.status.config(text=" Search failed.")
                    self._finish_search()

        except queue.Empty:
            pass

        self.root.after(80, self._poll_queue)

    def _finish_search(self):
        self.is_searching = False
        self.progress.stop()
        self.search_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")

    def _on_close(self):
        if self.is_searching:
            self.engine.cancel()
        self.root.destroy()

    # ------------------------------------------------------------------ #
    # SORTING
    # ------------------------------------------------------------------ #
    def sort_by(self, column):
        ascending = self.sort_state.get(column, True)
        key_map = {
            "File Name": lambda r: r.name.lower(),
            "Extension": lambda r: r.extension,
            "Size (KB)": lambda r: r.size_bytes,
            "Modified": lambda r: r.modified,
            "Location": lambda r: r.path.lower(),
        }
        key_fn = key_map.get(column)
        if not key_fn or not self.all_records:
            return

        self.all_records.sort(key=key_fn, reverse=not ascending)
        self.sort_state[column] = not ascending

        self.tree.delete(*self.tree.get_children())
        for idx, record in enumerate(self.all_records, start=1):
            row_tag = 'evenrow' if idx % 2 == 0 else 'oddrow'
            self.tree.insert("", tk.END, values=(
                record.name, record.extension, f"{record.size_kb:,}",
                record.modified.strftime("%Y-%m-%d %H:%M"), record.path
            ), tags=(row_tag,))

    # ------------------------------------------------------------------ #
    # CONTEXT MENU ACTIONS
    # ------------------------------------------------------------------ #
    def _selected_path(self):
        sel = self.tree.selection()
        if not sel:
            return None
        return self.tree.item(sel[0])["values"][4]

    def open_selected_file(self):
        path = self._selected_path()
        if not path:
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.run(["open", path], check=False)
            else:
                subprocess.run(["xdg-open", path], check=False)
        except OSError as e:
            messagebox.showerror("Error", f"Could not open file:\n{e}")

    def open_selected_folder(self):
        path = self._selected_path()
        if not path:
            return
        folder = os.path.dirname(path)
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.run(["open", folder], check=False)
            else:
                subprocess.run(["xdg-open", folder], check=False)
        except OSError as e:
            messagebox.showerror("Error", f"Could not open folder:\n{e}")

    def copy_selected_path(self):
        path = self._selected_path()
        if not path:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(path)
        self.status.config(text=f" Copied path to clipboard: {path}")

    def delete_selected_file(self):
        path = self._selected_path()
        if not path:
            return
        if not messagebox.askyesno("Confirm Delete", f"Permanently delete this file?\n\n{path}"):
            return
        try:
            os.remove(path)
            sel = self.tree.selection()[0]
            self.tree.delete(sel)
            self.all_records = [r for r in self.all_records if r.path != path]
            self.status.config(text=f" Deleted: {path}")
        except OSError as e:
            messagebox.showerror("Error", f"Could not delete file:\n{e}")

    # ------------------------------------------------------------------ #
    # EXPORT
    # ------------------------------------------------------------------ #
    def save(self, fmt):
        if not self.tree.get_children():
            messagebox.showwarning("Export Warning", "No records found to save. Run a search first!")
            return

        if fmt == "csv":
            file = filedialog.asksaveasfilename(defaultextension=".csv",
                                                 filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")])
            if not file:
                return
            with open(file, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["File Name", "Extension", "Size (KB)", "Modified", "Location"])
                for row in self.tree.get_children():
                    writer.writerow(self.tree.item(row)["values"])
        else:
            file = filedialog.asksaveasfilename(defaultextension=".txt",
                                                 filetypes=[("Text Documents", "*.txt"), ("All Files", "*.*")])
            if not file:
                return
            with open(file, "w", encoding="utf-8") as f:
                f.write("=" * 130 + "\n")
                f.write(" SMART FILE SEARCH RESULTS EXTRACT\n")
                f.write("=" * 130 + "\n\n")
                f.write(f"{'File Name':<35} | {'Ext':<8} | {'Size (KB)':<12} | {'Modified':<18} | Location\n")
                f.write("-" * 130 + "\n")
                for row in self.tree.get_children():
                    v = self.tree.item(row)["values"]
                    f.write(f"{str(v[0]):<35} | {str(v[1]):<8} | {str(v[2]):<12} | {str(v[3]):<18} | {v[4]}\n")

        messagebox.showinfo("Export Success", f"Results exported successfully as {fmt.upper()}.")

    def clear(self):
        self.path.set("")
        self.name.delete(0, tk.END)
        self.ext.delete(0, tk.END)
        self.min_size.delete(0, tk.END)
        self.max_size.delete(0, tk.END)
        self.mod_after.delete(0, tk.END)
        self.mod_before.delete(0, tk.END)
        self.use_regex_var.set(False)
        self.case_sensitive_var.set(False)

        self.tree.delete(*self.tree.get_children())
        self.all_records = []
        self.total.set("0")
        self.match.set("0")
        self.status.config(text=" Ready")

    # ------------------------------------------------------------------ #
    # DUPLICATE FINDER (bonus feature - separate window)
    # ------------------------------------------------------------------ #
    def open_duplicate_finder(self):
        win = tk.Toplevel(self.root)
        win.title("Duplicate File Finder")
        win.geometry("750x500")
        win.configure(bg=self.COLOR_BG)

        top = ttk.Frame(win, padding=15)
        top.pack(fill="x")
        path_var = tk.StringVar()
        ttk.Label(top, text="Folder to scan:").pack(side="left")
        entry = ttk.Entry(top, textvariable=path_var, width=50)
        entry.pack(side="left", padx=8, fill="x", expand=True)

        def browse_dup():
            folder = filedialog.askdirectory()
            if folder:
                path_var.set(folder)

        ttk.Button(top, text="Browse...", command=browse_dup).pack(side="left")

        status_var = tk.StringVar(value="Select a folder and click Scan.")
        status_lbl = ttk.Label(win, textvariable=status_var, padding=(15, 0))
        status_lbl.pack(fill="x")

        result_box = tk.Text(win, wrap="word", font=("Consolas", 9))
        result_box.pack(fill="both", expand=True, padx=15, pady=10)

        def run_scan():
            folder = path_var.get().strip()
            if not folder or not os.path.isdir(folder):
                messagebox.showerror("Validation Error", "Please choose a valid folder.", parent=win)
                return

            result_box.delete("1.0", tk.END)
            status_var.set("Scanning for duplicates... this may take a while for large folders.")
            win.update_idletasks()

            def worker():
                dupes = find_duplicates(folder)
                win.after(0, lambda: show_results(dupes))

            threading.Thread(target=worker, daemon=True).start()

        def show_results(dupes):
            if not dupes:
                status_var.set("No duplicate files found.")
                return
            status_var.set(f"Found {len(dupes)} group(s) of duplicate files.")
            for i, (file_hash, paths) in enumerate(dupes.items(), start=1):
                result_box.insert(tk.END, f"Group {i}  (hash: {file_hash[:10]}...)\n")
                for p in paths:
                    result_box.insert(tk.END, f"    {p}\n")
                result_box.insert(tk.END, "\n")

        ttk.Button(top, text="Scan for Duplicates", style="Accent.TButton", command=run_scan).pack(side="left", padx=8)


if __name__ == "__main__":
    root = tk.Tk()
    app = SmartFileSearch(root)
    root.mainloop()
