"""CI check on macOS: do see-through (stippled) shapes show up on a Tk canvas?"""
import sys, tkinter as tk
sys.path.insert(0, ".")
from custodia import macos

root = tk.Tk()
root.title("alpha test")
root.geometry("520x260+40+80")
root.configure(bg="#203040")
plain = tk.Canvas(root, width=250, height=250, bg="#203040", highlightthickness=0)
plain.pack(side="left")
top = tk.Toplevel(root)
top.overrideredirect(True)
top.geometry("250x250+600+80")
top.attributes("-transparent", True)
top.configure(bg=macos.TRANSPARENT)
clear = tk.Canvas(top, width=250, height=250, bg=macos.TRANSPARENT, highlightthickness=0)
clear.pack()
for c in (plain, clear):
    macos.see_through(c)
    c.create_rectangle(10, 10, 240, 60, fill="#ffffff", outline="")
    for i, st in enumerate(("gray25", "gray50", "gray75")):
        it = c.create_polygon(20 + i * 75, 30, 80 + i * 75, 30, 80 + i * 75, 200, 20 + i * 75, 200,
                              fill="#ff3030", outline="", stipple=st)
        print(c, st, "item", it, c.type(it))
    c.create_oval(30, 210, 220, 240, fill="#30ff30", outline="", stipple="gray50")
root.after(2500, root.destroy)
root.mainloop()
