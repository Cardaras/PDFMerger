import tkinter as tk
import tkinter.font
from tkinter import filedialog, messagebox
import os
import sys

# --- Dependency Checks ---

# 1. PDF Manipulation
try:
    from pypdf import PdfWriter
except ImportError:
    print("Error: pypdf is not installed. Run: pip install pypdf")
    sys.exit(1)

# 2. Drag and Drop (Optional)
DND_ENABLED = False
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_ENABLED = True
except ImportError:
    print("Warning: tkinterdnd2 not installed. Drag & Drop disabled.")

# 3. Preview / Image Rendering (Optional but recommended)
PREVIEW_ENABLED = False
try:
    import fitz  # PyMuPDF
    from PIL import Image, ImageTk
    PREVIEW_ENABLED = True
except ImportError:
    print("Warning: pymupdf or Pillow not installed. Previews disabled.")
    print("To enable previews: pip install pymupdf Pillow")

class PDFMergerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF Merger Tool")
        self.root.geometry("1000x700") 
        
        self.pdf_files = []        # Stores file paths
        self.preview_widgets = []  # Stores (Frame, ImageRef) tuples for the right panel
        self.resize_job = None     # Timer for handling resize events
        self.drag_start_index = None # For internal list reordering
        
        # Zoom Settings
        self.zoom_level = 1.0
        self.min_zoom = 0.01
        self.max_zoom = 3.0
        self.max_text_lines = 1  # Configurable limit for text lines under preview

        # Font helper for text measurement
        self.label_font = tkinter.font.Font(family="Arial", size=9)

        # --- Main Layout (Split Screen with Resizable Seam) ---
        
        main_container = tk.PanedWindow(root, orient=tk.HORIZONTAL, sashrelief=tk.RAISED, sashwidth=4)
        main_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # === LEFT PANEL: Controls & List ===
        # (Saved as self.left_frame for hover detection)
        self.left_frame = tk.Frame(main_container)
        main_container.add(self.left_frame, width=350, minsize=300)

        # Header
        lbl_instruction = tk.Label(
            self.left_frame, 
            text="Drag to reorder • Drag & Drop PDFs to add",
            font=("Arial", 11)
        )
        lbl_instruction.pack(pady=(0, 5))

        # Listbox Frame
        list_frame = tk.Frame(self.left_frame)
        list_frame.pack(fill=tk.BOTH, expand=True)

        scrollbar_list = tk.Scrollbar(list_frame)
        scrollbar_list.pack(side=tk.RIGHT, fill=tk.Y)

        self.file_listbox = tk.Listbox(
            list_frame, 
            selectmode=tk.SINGLE, 
            yscrollcommand=scrollbar_list.set,
            font=("Courier", 10),
            activestyle='dotbox',
            width=35
        )
        self.file_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar_list.config(command=self.file_listbox.yview)
        
        # Bindings for Internal Drag & Drop Reordering
        self.file_listbox.bind('<Button-1>', self.on_drag_start)
        self.file_listbox.bind('<B1-Motion>', self.on_drag_motion)
        
        if DND_ENABLED:
            self.file_listbox.drop_target_register(DND_FILES)
            self.file_listbox.dnd_bind('<<Drop>>', self.drop_files)

        # Control Buttons
        btn_frame = tk.Frame(self.left_frame, pady=10)
        btn_frame.pack(fill=tk.X)

        self.btn_add = tk.Button(btn_frame, text="Add Files", command=self.add_files_dialog, width=10)
        self.btn_add.pack(side=tk.LEFT, padx=2)

        self.btn_remove = tk.Button(btn_frame, text="Remove", command=self.remove_selected, width=10)
        self.btn_remove.pack(side=tk.LEFT, padx=2)

        self.btn_up = tk.Button(btn_frame, text="Up", command=self.move_up, width=6)
        self.btn_up.pack(side=tk.LEFT, padx=2)

        self.btn_down = tk.Button(btn_frame, text="Down", command=self.move_down, width=6)
        self.btn_down.pack(side=tk.LEFT, padx=2)

        # Merge Button
        self.btn_merge = tk.Button(
            self.left_frame, 
            text="MERGE PDFS", 
            command=self.merge_pdfs, 
            bg="#4CAF50", 
            fg="white", 
            font=("Arial", 12, "bold"),
            height=2
        )
        self.btn_merge.pack(fill=tk.X, pady=10)

        # === RIGHT PANEL: Scrollable Preview Gallery ===
        # (Saved as self.right_frame for hover detection)
        self.right_frame = tk.Frame(main_container, bg="#e0e0e0", relief=tk.SUNKEN, bd=1)
        main_container.add(self.right_frame, stretch="always", minsize=200)

        # Configure Grid for Right Frame (Canvas + 2 Scrollbars)
        self.right_frame.grid_rowconfigure(1, weight=1)
        self.right_frame.grid_columnconfigure(0, weight=1)

        # Label
        tk.Label(self.right_frame, text="Visual Preview (Ctrl+Scroll to Zoom)", bg="#e0e0e0", font=("Arial", 10, "bold")).grid(row=0, column=0, columnspan=2, pady=5)

        # Canvas
        self.preview_canvas = tk.Canvas(self.right_frame, bg="#e0e0e0")
        self.preview_canvas.grid(row=1, column=0, sticky="nsew")

        # Scrollbars
        self.preview_scrollbar_y = tk.Scrollbar(self.right_frame, orient="vertical", command=self.preview_canvas.yview)
        self.preview_scrollbar_y.grid(row=1, column=1, sticky="ns")
        
        self.preview_scrollbar_x = tk.Scrollbar(self.right_frame, orient="horizontal", command=self.preview_canvas.xview)
        self.preview_scrollbar_x.grid(row=2, column=0, sticky="ew")

        # Inner Frame
        self.scrollable_preview_frame = tk.Frame(self.preview_canvas, bg="#e0e0e0")

        # Bind scroll region update
        self.scrollable_preview_frame.bind(
            "<Configure>",
            lambda e: self.preview_canvas.configure(
                scrollregion=self.preview_canvas.bbox("all")
            )
        )
        
        # Bind resize event for dynamic scaling
        self.preview_canvas.bind("<Configure>", self.on_canvas_resize)

        # Create Window in Canvas (Anchor NW for scrolling logic)
        self.canvas_window_id = self.preview_canvas.create_window((0, 0), window=self.scrollable_preview_frame, anchor="nw")
        
        self.preview_canvas.configure(
            yscrollcommand=self.preview_scrollbar_y.set,
            xscrollcommand=self.preview_scrollbar_x.set
        )
        
        # Enable mousewheel scrolling globally
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)
        self.root.bind_all("<Button-4>", self._on_mousewheel) 
        self.root.bind_all("<Button-5>", self._on_mousewheel) 

        # Status Bar
        self.status_var = tk.StringVar()
        self.status_var.set("Ready.")
        status_bar = tk.Label(root, textvariable=self.status_var, bd=1, relief=tk.SUNKEN, anchor=tk.W)
        status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    # --- Logic Methods ---

    def on_drag_start(self, event):
        """Record the index where dragging started."""
        # 'nearest' gets the index closest to the mouse Y coordinate
        self.drag_start_index = self.file_listbox.nearest(event.y)

    def on_drag_motion(self, event):
        """Handle dragging items up/down in the listbox."""
        if self.drag_start_index is None:
            return

        new_index = self.file_listbox.nearest(event.y)
        
        # If the mouse has moved to a new item index
        if new_index != self.drag_start_index:
            # Swap items in data and UI
            self.swap_items(self.drag_start_index, new_index)
            # Update current drag index so we can keep swapping as we move
            self.drag_start_index = new_index

    def swap_items(self, i, j):
        """Swaps items at index i and j in all data structures and UI."""
        # 1. Swap Data Lists
        self.pdf_files[i], self.pdf_files[j] = self.pdf_files[j], self.pdf_files[i]
        self.preview_widgets[i], self.preview_widgets[j] = self.preview_widgets[j], self.preview_widgets[i]

        # 2. Swap Listbox Entries (delete both, insert reversed)
        # We need to grab values before deleting
        val_i = self.file_listbox.get(i)
        val_j = self.file_listbox.get(j)
        
        # Delete indices (handle shift if needed, but deleting high then low is safest)
        if i > j:
            self.file_listbox.delete(i)
            self.file_listbox.delete(j)
            self.file_listbox.insert(j, val_i)
            self.file_listbox.insert(i, val_j)
        else:
            self.file_listbox.delete(j)
            self.file_listbox.delete(i)
            self.file_listbox.insert(i, val_j)
            self.file_listbox.insert(j, val_i)
            
        # 3. Maintain Selection on the item that moved (j is the new pos of the item originally at i)
        self.file_listbox.select_clear(0, tk.END)
        self.file_listbox.select_set(j)
        self.file_listbox.activate(j) # Set focus rectangle

        # 4. Update Previews
        self.refresh_preview_order()

    def _on_mousewheel(self, event):
        """Global Handler: Determines where the mouse is and scrolls the appropriate widget."""
        x, y = self.root.winfo_pointerxy()
        try:
            target = self.root.winfo_containing(x, y)
        except KeyError:
            target = None
        
        if not target: return

        target_path = str(target)
        left_path = str(self.left_frame)
        right_path = str(self.right_frame)

        if event.num == 5 or event.delta < 0: delta = -1
        else: delta = 1

        if target_path.startswith(right_path):
            is_ctrl = (event.state & 0x0004) != 0
            if is_ctrl:
                scale_factor = 1.1
                if delta > 0: self.zoom_level = min(self.max_zoom, self.zoom_level * scale_factor)
                else: self.zoom_level = max(self.min_zoom, self.zoom_level / scale_factor)
                
                self.status_var.set(f"Zoom: {int(self.zoom_level * 100)}%")
                if self.resize_job: self.root.after_cancel(self.resize_job)
                self.resize_job = self.root.after(200, self.reload_previews)
            else:
                self.preview_canvas.yview_scroll(int(-1 * delta), "units")

        elif target_path.startswith(left_path):
            self.file_listbox.yview_scroll(int(-1 * delta), "units")

    def on_canvas_resize(self, event):
        if self.resize_job: self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(500, self.reload_previews)

    def reload_previews(self):
        if not PREVIEW_ENABLED or not self.pdf_files: return
        current_y_pos = self.preview_canvas.yview()[0]
        current_x_pos = self.preview_canvas.xview()[0]
        canvas_width = self.preview_canvas.winfo_width()
        base_width = max(150, canvas_width - 30)
        target_width = int(base_width * self.zoom_level)

        for widget, _ in self.preview_widgets: widget.destroy()
        self.preview_widgets.clear()

        for i, f in enumerate(self.pdf_files):
             widget, img_refs = self.generate_preview_widget(f, i, target_width)
             self.preview_widgets.append((widget, img_refs))
             widget.pack(pady=5, padx=10, anchor="center")
        
        new_frame_width = max(canvas_width, target_width + 40)
        self.preview_canvas.itemconfig(self.canvas_window_id, width=new_frame_width)
        self.scrollable_preview_frame.update_idletasks()
        self.preview_canvas.configure(scrollregion=self.preview_canvas.bbox("all"))
        self.preview_canvas.yview_moveto(current_y_pos)
        self.preview_canvas.xview_moveto(current_x_pos)
        if not self.status_var.get().startswith("Zoom"): self.status_var.set("Previews refreshed.")

    def generate_preview_widget(self, filepath, index, target_width=200):
        frame = tk.Frame(self.scrollable_preview_frame, bg="white", bd=2, relief=tk.RIDGE)
        img_refs = []
        if PREVIEW_ENABLED:
            try:
                doc = fitz.open(filepath)
                for page_idx in range(len(doc)):
                    page = doc.load_page(page_idx)
                    pix = page.get_pixmap()
                    if pix.width > 0:
                        scale = target_width / pix.width
                        matrix = fitz.Matrix(scale, scale)
                        pix = page.get_pixmap(matrix=matrix)
                        mode = "RGBA" if pix.alpha else "RGB"
                        img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
                        img_ref = ImageTk.PhotoImage(img)
                        img_refs.append(img_ref)
                        if page_idx > 0:
                            sep = tk.Frame(frame, height=1, bg="#cccccc", width=target_width)
                            sep.pack(pady=2)
                        lbl_img = tk.Label(frame, image=img_ref, bg="white")
                        lbl_img.pack(padx=5, pady=2)
                doc.close()
            except Exception: tk.Label(frame, text="[Preview Error]", bg="white", fg="red").pack(padx=5, pady=20)
        else: tk.Label(frame, text="[No Preview]", bg="white").pack(padx=5, pady=20)

        filename = os.path.basename(filepath)
        full_text = f"{index + 1}. {filename}"
        
        # Calculate max allowed pixel width based on attribute
        max_pixels = max(10, (target_width * self.max_text_lines))
        
        display_text = full_text
        if self.label_font.measure(full_text) > max_pixels:
            while self.label_font.measure(display_text + "...") > max_pixels and len(display_text) > 0:
                display_text = display_text[:-1]
            display_text += "..."

        tk.Label(frame, text=display_text, bg="white", font=("Arial", 9), wraplength=int(target_width)).pack(padx=5, pady=(0, 5))
        frame.pack(pady=5, padx=10, anchor="center")
        return frame, img_refs

    def refresh_preview_order(self):
        for widget, _ in self.preview_widgets:
            widget.pack_forget()
        for i, (widget, _) in enumerate(self.preview_widgets):
            try:
                lbl = widget.winfo_children()[-1] # Label is usually the last child added
                if isinstance(lbl, tk.Label): # Double check
                    current_text = lbl.cget("text")
                    if ". " in current_text:
                        parts = current_text.split(". ", 1)
                        # We don't re-truncate here, just update index
                        lbl.config(text=f"{i + 1}. {parts[1]}")
            except: pass
            widget.pack(pady=5, padx=10, anchor="center")

    def add_files_to_list(self, files):
        canvas_width = self.preview_canvas.winfo_width()
        base_width = max(150, canvas_width - 30) if canvas_width > 1 else 250
        target_width = int(base_width * self.zoom_level)
        count = 0
        for f in files:
            f = f.strip('{}')
            if f.lower().endswith('.pdf') and os.path.exists(f):
                if f not in self.pdf_files:
                    self.pdf_files.append(f)
                    self.file_listbox.insert(tk.END, os.path.basename(f))
                    widget, img_refs = self.generate_preview_widget(f, len(self.pdf_files)-1, target_width)
                    self.preview_widgets.append((widget, img_refs))
                    count += 1
        if count > 0:
            self.status_var.set(f"Added {count} file(s).")
            if canvas_width > 1: self.reload_previews()
        else: self.status_var.set("No new valid PDF files detected.")

    def add_files_dialog(self):
        files = filedialog.askopenfilenames(title="Select PDF files", filetypes=[("PDF Files", "*.pdf")])
        self.add_files_to_list(files)

    def drop_files(self, event):
        self.add_files_to_list(self.parse_dnd_files(event.data))

    def parse_dnd_files(self, data):
        if not data: return []
        if data.startswith('{'):
            files = []
            current_path = ""
            in_braces = False
            for char in data:
                if char == '{': in_braces = True
                elif char == '}': in_braces = False; files.append(current_path); current_path = ""
                elif char == ' ' and not in_braces:
                    if current_path: files.append(current_path)
                    current_path = ""
                else: current_path += char
            if current_path: files.append(current_path)
            return [f for f in files if f.strip()]
        else: return data.split()

    def remove_selected(self):
        selection = self.file_listbox.curselection()
        if selection:
            index = selection[0]
            del self.pdf_files[index]
            self.file_listbox.delete(index)
            widget, _ = self.preview_widgets.pop(index)
            widget.destroy()
            self.refresh_preview_order()
            self.status_var.set("File removed.")

    def move_up(self):
        selection = self.file_listbox.curselection()
        if selection:
            index = selection[0]
            if index > 0:
                self.swap_items(index, index-1)

    def move_down(self):
        selection = self.file_listbox.curselection()
        if selection:
            index = selection[0]
            if index < len(self.pdf_files) - 1:
                self.swap_items(index, index+1)

    def merge_pdfs(self):
        if not self.pdf_files:
            messagebox.showwarning("No Files", "Please add PDF files to merge first.")
            return
        save_path = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF Files", "*.pdf")], title="Save Merged PDF As")
        if not save_path: return
        self.status_var.set("Merging... please wait.")
        self.root.update_idletasks()
        merger = PdfWriter()
        try:
            for pdf in self.pdf_files: merger.append(pdf)
            merger.write(save_path)
            merger.close()
            messagebox.showinfo("Success", f"PDFs merged successfully!\nSaved to: {save_path}")
            self.status_var.set("Merge Complete.")
        except Exception as e:
            messagebox.showerror("Error", f"An error occurred while merging:\n{str(e)}")
            self.status_var.set("Error during merge.")

if __name__ == "__main__":
    if DND_ENABLED: root = TkinterDnD.Tk()
    else: root = tk.Tk()
    app = PDFMergerApp(root)
    root.mainloop()