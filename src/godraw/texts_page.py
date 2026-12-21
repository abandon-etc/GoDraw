"""The page of the main window for the texts of the states (F13)."""

from functools import partial

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from godraw.clicks import ClickFilter
from godraw.controls import ScrollPage, Switch, setting_card
from godraw.labels import BodyLabel
from godraw.options import change_step
from godraw.options_page import Card, ExpandButton, OptionList, Row
from godraw.settings import Settings
from godraw.strings import STRINGS
from godraw.texts import INTERVALS, MAX_TEXTS, STATES, clean_text, text_error
from godraw.timing_page import MinutesBox, with_unit


class TextRow(Row):
    """A text is changed, not renamed."""

    def __init__(self, text: str):
        super().__init__(text, True)
        self.rename_button.setText(STRINGS["texts.change"])


class StateCard(Card):
    """Says how many texts a state has, and shows them below while its button
    is checked, like a category shows its steps."""

    def __init__(self, title: str, texts: OptionList):
        super().__init__(BodyLabel(title))
        self.button = ExpandButton("")
        self.line.addWidget(self.button)
        texts.hide()
        self.layout().addWidget(texts)
        self.button.toggled.connect(texts.setVisible)

    def set_count(self, count: int) -> None:
        text = STRINGS["texts.count"].format(count=count) if count else STRINGS["texts.empty"]
        self.button.setText(text)


class TextsPage(ScrollPage):
    """Lists what the user wrote for each state of the timing, and sets how
    several texts of a state are shown.

    Changes are applied at once.
    """

    def __init__(self, settings: Settings):
        super().__init__()
        self._settings = settings
        # Deleting a text moves the next one to the same place.
        self._clicks = clicks = ClickFilter(self)
        self.random = Switch(STRINGS["texts.random"])
        self.interval = MinutesBox(STRINGS["texts.interval"], INTERVALS)
        self.lists = {
            state: OptionList(
                "",
                partial(self._change, state),
                clicks,
                TextRow,
                check=text_error,
                clean=clean_text,
            )
            for state in STATES
        }
        column = self.column
        column.setSpacing(4)
        seconds = with_unit(self.interval, "texts.seconds")
        for name, icon, control in (
            ("texts.random", "SYNC", self.random),
            ("texts.interval", "STOP_WATCH", seconds),
        ):
            column.addWidget(setting_card(name, icon, [control]))
        # At first, none shows its texts. That is not saved.
        self.cards = {
            state: StateCard(STRINGS[f"texts.{state}"], texts)
            for state, texts in self.lists.items()
        }
        column.addSpacing(26)
        for state, card in self.cards.items():
            texts = self.lists[state]
            texts.empty.label.setText(STRINGS["texts.empty"])
            texts.arranged.connect(self._settle)
            # The cards below it move to where it was.
            card.button.installEventFilter(clicks)
            card.button.toggled.connect(lambda _: self._settle(None))
            column.addWidget(card)
        column.addStretch()

        self.random.checkedChanged.connect(lambda random: self._set(random=random))
        self.interval.valueChanged.connect(lambda value: self._set(interval=value))
        settings.changed.connect(self._update)
        self._update()

    def collapse(self) -> None:
        """Show the texts of no state, like at first."""
        for card in self.cards.values():
            card.button.setChecked(False)

    def set_accent(self, accent: QColor) -> None:
        self.random.setCheckedIndicatorColor(accent, accent)

    def _update(self) -> None:
        """Show the settings, which can also change without the page."""
        texts = self._settings.texts
        # Only the user changes the settings here.
        with QSignalBlocker(self.random):
            self.random.setChecked(texts.random)
        # Otherwise, what is being typed would be lost.
        if self.interval.value() != texts.interval:
            with QSignalBlocker(self.interval):
                self.interval.setValue(texts.interval)
        for state, shown in self.lists.items():
            shown.set_names(texts.states[state])
            shown.add_button.setEnabled(len(texts.states[state]) < MAX_TEXTS)
            self.cards[state].set_count(len(texts.states[state]))

    def _set(self, **changes: object) -> None:
        self._settings.texts = self._settings.texts._replace(**changes)

    def _change(self, state: str, old: str, new: str) -> None:
        texts = self._settings.texts
        row = change_step(texts.states[state], old, new)
        # One more could have been typed while the last one was added elsewhere.
        if len(row) <= MAX_TEXTS:
            self._set(states={**texts.states, state: row})

    def _settle(self, shown: QWidget | None) -> None:
        widgets = [self.random.indicator, self.interval]
        for state, card in self.cards.items():
            widgets.append(card.button)
            if card.button.isChecked():
                widgets += self.lists[state].focus_widgets()
        self.settle(shown, widgets)
