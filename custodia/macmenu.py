"""Native macOS pop-up menus with the small part of tk.Menu's interface Custodia uses.

Tk's own menus on macOS hook into the system menu bar, and Tk 8.6 can crash in
TkActivateMenuEntry when the menu bar is clicked while one of them is in an odd state. On
the Mac the widget's menu is built from plain AppKit menus instead, so that Tk menu code
never runs. Tk variables (BooleanVar, DoubleVar, ...) still hold the check marks.
"""
from custodia import macos

_Target = None


def _target_class():
    global _Target
    if _Target is None:
        from Foundation import NSObject

        class CustodiaMenuTarget(NSObject):
            def menuAction_(self, sender):
                try:
                    owner = getattr(self, "owner", None)
                    if owner is not None:
                        owner._chosen(int(sender.tag()))
                except Exception:
                    pass

        _Target = CustodiaMenuTarget
    return _Target


class _Entry:
    def __init__(self, kind, label="", command=None, variable=None, value=None,
                 state="normal", menu=None):
        self.kind, self.label, self.command = kind, label, command
        self.variable, self.value, self.state, self.menu = variable, value, state, menu


class NativeMenu:
    """Drop-in for ``tk.Menu(parent, tearoff=0)`` on macOS (commands, check and radio
    buttons, cascades, separators, tk_popup)."""

    def __init__(self, parent=None, tearoff=0):
        self.entries = []
        self._actions = []
        self._pick = None
        self._target = None

    # ---- tk.Menu interface ----
    def add_command(self, label="", command=None, state="normal"):
        self.entries.append(_Entry("command", label, command, state=state))

    def add_checkbutton(self, label="", variable=None, command=None, state="normal"):
        self.entries.append(_Entry("check", label, command, variable, state=state))

    def add_radiobutton(self, label="", value=None, variable=None, command=None,
                        state="normal"):
        self.entries.append(_Entry("radio", label, command, variable, value, state))

    def add_cascade(self, label="", menu=None, state="normal"):
        self.entries.append(_Entry("cascade", label, state=state, menu=menu))

    def add_separator(self):
        self.entries.append(_Entry("separator"))

    def grab_release(self):
        pass

    def tk_popup(self, x, y, entry=None):
        AppKit = macos.AppKit
        if AppKit is None:
            return
        self._actions = []
        self._pick = None
        if self._target is None:
            self._target = _target_class().new()
            self._target.owner = self
        ns = self._build(self)
        try:
            h = AppKit.NSScreen.screens()[0].frame().size.height
        except Exception:
            h = 0
        ns.popUpMenuPositioningItem_atLocation_inView_(None, (x, h - y), None)
        pick, self._pick = self._pick, None
        if pick is not None:                    # run it once the menu has closed
            pick()

    # ---- internals ----
    def _chosen(self, tag):
        if 0 <= tag < len(self._actions):
            self._pick = self._actions[tag]

    def _build(self, menu):
        AppKit = macos.AppKit
        ns = AppKit.NSMenu.alloc().initWithTitle_("Custodia")
        ns.setAutoenablesItems_(False)
        for e in menu.entries:
            if e.kind == "separator":
                ns.addItem_(AppKit.NSMenuItem.separatorItem())
                continue
            item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                e.label, None, "")
            item.setEnabled_(e.state != "disabled")
            if e.kind == "cascade":
                item.setSubmenu_(self._build(e.menu))
            else:
                item.setTarget_(self._target)
                item.setAction_("menuAction:")
                item.setTag_(len(self._actions))
                self._actions.append(self._action(e))
                if e.kind in ("check", "radio"):
                    item.setState_(1 if self._is_on(e) else 0)
            ns.addItem_(item)
        return ns

    @staticmethod
    def _is_on(e):
        try:
            v = e.variable.get()
        except Exception:
            return False
        if e.kind == "check":
            return bool(v)
        try:
            return abs(float(v) - float(e.value)) < 1e-6
        except (TypeError, ValueError):
            return str(v) == str(e.value)

    def _action(self, e):
        def run():
            if e.kind == "check" and e.variable is not None:
                e.variable.set(not bool(e.variable.get()))
            elif e.kind == "radio" and e.variable is not None:
                e.variable.set(e.value)
            if e.command:
                e.command()
        return run
