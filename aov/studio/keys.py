"""The keys of the window: what each of them does, and those that somebody chose instead.

They start as in After Effects, so that hands that know it find their way. Chosen ones are kept with the other settings (state.json, "keys"), only
where they differ. A key does one thing in the whole window: who gives it to something else takes it away from where it was.
"""
from PySide6.QtCore import Property, QKeyCombination, QObject, Qt, Signal, Slot
from PySide6.QtGui import QKeySequence

# {what: (where, its keys)}. The first key is the one that is named beside the mouse: M before the *
# of After Effects, which many keyboards only have with Shift. The text is locales/, "keys.<what>".
ACTIONS = {
    "play": ("all", ["Space"]), "back": ("all", ["PgUp", "Left"]), "forward": ("all", ["PgDown", "Right"]), "start": ("all", ["Home"]), "end": ("all", ["End"]),
    "split": ("all", ["Ctrl+Shift+D"]), "delete": ("all", ["Del", "Backspace"]), "undo": ("all", ["Ctrl+Z"]), "redo": ("all", ["Ctrl+Shift+Z", "Ctrl+Y"]), "open": ("all", ["Ctrl+O"]),
    "earlier": ("all", ["J"]), "later": ("all", ["K"]),
    "from": ("shots", ["B"]), "to": ("shots", ["N"]), "grid": ("shots", ["G"]), "loop": ("shots", ["L"]),
    "beat": ("edit", ["M", "*"]), "marker": ("edit", ["Shift+M", "Alt+*"]), "jump": ("edit", ["Shift+J"]),
    "closer": ("edit", ["="]), "farther": ("edit", ["-"]), "export": ("edit", ["Ctrl+M"]),
    "full": ("build", ["`", "F"]),
}
SIGNS = {"Left": "←", "Right": "→", "Up": "↑", "Down": "↓"}
ALONE = {Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_Meta, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R, Qt.Key.Key_CapsLock, Qt.Key.Key_NumLock, Qt.Key.Key_unknown}
FIXED = {Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab, Qt.Key.Key_Backtab}        # they mean the same everywhere


def spell(key, held):
    """"Ctrl+Shift+D" of what a key event says; "" for a key that says nothing alone."""
    try:
        key = Qt.Key(key)
    except ValueError:
        return ""
    if key in ALONE:
        return ""
    held = Qt.KeyboardModifier(held) & ~(Qt.KeyboardModifier.KeypadModifier | Qt.KeyboardModifier.GroupSwitchModifier)
    if 0x20 < key.value < 0x7f and not chr(key.value).isalnum():      # "*" is "*", on the number block as with Shift and 8
        held &= ~Qt.KeyboardModifier.ShiftModifier
    return QKeySequence(QKeyCombination(held, key)).toString(QKeySequence.SequenceFormat.PortableText)


def show(text):
    head, plus, last = text.rpartition("+") if not text.endswith("+") else (text[:-1].rstrip("+"), "+" if len(text) > 1 else "", "+")
    return head + plus + SIGNS.get(last, last)


class Keys(QObject):
    changed = Signal()

    def __init__(self, work):
        super().__init__(work)
        self.work = work

    def table(self):
        own = self.work.kept.get("keys")
        own = own if isinstance(own, dict) else {}
        good = lambda some: isinstance(some, list) and some and all(isinstance(k, str) and k for k in some)
        return {what: own[what] if good(own.get(what)) else keys for what, (_, keys) in ACTIONS.items()}

    @Slot(int, int, result=str)
    def means(self, key, held):
        """What this key does, or "". With Shift a step of one picture is a step of ten, so it is found with Shift as well."""
        text, table = spell(key, held), self.table()
        if not text:
            return ""
        found = next((what for what, keys in table.items() if text in keys), "")
        if not found and text.startswith("Shift+"):
            found = next((what for what in ("back", "forward") if text[6:] in table[what]), "")
        return found

    @Slot(str, int, int, result="QVariantMap")
    def put(self, what, key, held):
        """Gives a key to something: {} if this key cannot be given, else {"done": True, "lost": what had it before or ""}.
        What had only this one gets the old key in exchange: nothing is ever left without a key."""
        text, table = spell(key, held), self.table()
        if not text or Qt.Key(key) in FIXED or what not in table:
            return {}
        lost, old = next((other for other, keys in table.items() if text in keys and other != what), ""), table[what][0]
        table[what] = [text]
        if lost:
            table[lost] = [k for k in table[lost] if k != text] or [old]
        self.keep(table)
        return {"done": True, "lost": lost}

    @Slot()
    def reset(self):
        self.keep({})

    def keep(self, table):
        self.work.kept["keys"] = {what: keys for what, keys in table.items() if keys != ACTIONS[what][1]}
        self.work.keep()
        self.changed.emit()

    rows = Property("QVariantList", lambda self: [{"what": what, "where": ACTIONS[what][0], "keys": [show(k) for k in keys]} for what, keys in self.table().items()], notify=changed)
    first = Property("QVariantMap", lambda self: {what: show(keys[0]) for what, keys in self.table().items()}, notify=changed)
    plain = Property("QVariantMap", lambda self: self.table(), notify=changed)      # as Qt spells them, for a Shortcut
    own = Property(bool, lambda self: bool(self.work.kept.get("keys")), notify=changed)
