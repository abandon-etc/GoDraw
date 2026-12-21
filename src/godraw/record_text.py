"""How a saved record is written, in the main window and in the floating one."""

from PySide6.QtCore import QDate, QDateTime, QLocale

from godraw.records import Record
from godraw.strings import STRINGS, language

# How each language names the days and the months, whatever Windows uses.
LOCALES = {
    "zh_CN": QLocale(QLocale.Language.Chinese, QLocale.Country.China),
    "en": QLocale(QLocale.Language.English, QLocale.Country.UnitedStates),
    "ja": QLocale(QLocale.Language.Japanese, QLocale.Country.Japan),
}


def locale() -> QLocale:
    """Return what names days and months in the language of the texts."""
    return LOCALES[language()]


def day_text(day: str, short: bool = False) -> str:
    """Write the day of a record, which is any text in a damaged file."""
    date = QDate.fromString(day, "yyyy-MM-dd")
    if date.isValid():
        name = "records.short_day" if short else "records.day_format"
        return locale().toString(date, STRINGS[name])
    return day or STRINGS["records.unknown_day"]


def times_text(record: Record) -> str:
    """Write when the record started and ended, as times of the day."""
    start, end = (
        QDateTime.fromMSecsSinceEpoch(ms).toString("HH:mm")
        for ms in (record.started_at, record.ended_at)
    )
    return STRINGS["records.times"].format(start=start, end=end)


def title_text(record: Record) -> str:
    names = [name for name in (record.category, record.step) if name]
    return STRINGS["records.separator"].join(names) or STRINGS["records.nothing"]


def source_text(record: Record) -> str:
    return STRINGS[f"records.{record.source.value}"]


def format_time(ms: int) -> str:
    seconds = ms // 1000
    return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"
