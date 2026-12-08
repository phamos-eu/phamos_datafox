"""Pure helpers for the Datafox HTTP(S) data protocol, level 1.

Kept free of Frappe imports so they can be unit tested without a bench.

Protocol summary (Datafox "Datenprotokoll HTTP- und HTTPS-Kommunikation"):
- The device sends ``df_api=1``, ``df_table=<record name>`` and one
  ``df_col_<field>=<value>`` per column. Timestamps are ISO 8601 with "T".
- A record counts as acknowledged only on HTTP 200 with ``df_api=1`` in the
  body. Anything else makes the device send it again.
- Extra instructions are appended to the body with "&", for example
  ``df_setup_list=<list name>,<path>`` to make the device fetch a list from
  the same host.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from urllib.parse import quote

ACK = "df_api=1"
COL_PREFIX = "df_col_"

SEPARATORS = {
	"Tab": "\t",
	"Semikolon": ";",
	"Komma": ",",
}


def parse_record(form: dict) -> tuple[str | None, dict[str, str]]:
	"""Return (table, columns) from a level 1 request's form fields."""
	table = form.get("df_table")
	columns = {
		key[len(COL_PREFIX) :]: "" if value is None else str(value)
		for key, value in form.items()
		if key.startswith(COL_PREFIX)
	}
	return table, columns


def record_hash(form: dict) -> str:
	"""Stable fingerprint of a record, used to drop resent duplicates.

	df_record_state changes between the first and a repeated send, so it is
	left out of the fingerprint.
	"""
	parts = [
		f"{key}={form[key]}"
		for key in sorted(form)
		if key == "df_table" or key.startswith(COL_PREFIX)
	]
	return hashlib.sha256("&".join(parts).encode("utf-8")).hexdigest()


def parse_timestamp(value: str) -> datetime:
	"""Parse a Datafox timestamp (2026-12-08T10:41:00, also with "_" or " ")."""
	value = (value or "").strip()
	for sep in ("T", "_", " "):
		try:
			return datetime.strptime(value, f"%Y-%m-%d{sep}%H:%M:%S")
		except ValueError:
			continue
	raise ValueError(f"Unbekanntes Zeitformat: {value!r}")


def split_values(text: str | None) -> set[str]:
	"""Split a comma separated settings field into a set of trimmed values."""
	return {part.strip().lower() for part in (text or "").split(",") if part.strip()}


def map_log_type(kennung: str | None, in_values: str | None, out_values: str | None) -> str | None:
	"""Map the device's Kennung to an Employee Checkin log_type (IN/OUT/None)."""
	value = (kennung or "").strip().lower()
	if not value:
		return None
	if value in split_values(in_values):
		return "IN"
	if value in split_values(out_values):
		return "OUT"
	return None


def clean_cell(value: str | None, width: int | None = None) -> str:
	"""Make a value safe for a list file: no separators, no line breaks."""
	text = "" if value is None else str(value)
	for char in ("\t", "\r", "\n", ";"):
		text = text.replace(char, " ")
	text = text.strip()
	if width:
		text = text[:width]
	return text


def build_list(
	rows: list[tuple[str, str]],
	columns: tuple[str, str] = ("ID", "Name"),
	separator: str = "\t",
	header: bool = True,
	id_width: int | None = 15,
	name_width: int | None = 30,
) -> str:
	"""Build the personnel list file the terminal downloads (ID, Name).

	Rows are sorted by ID, because the device needs sorted lists when the list
	has a sort column.
	"""
	lines = []
	if header:
		lines.append(separator.join(columns))
	seen = set()
	for badge, name in sorted(rows, key=lambda row: clean_cell(row[0])):
		badge = clean_cell(badge, id_width)
		if not badge or badge in seen:
			continue
		seen.add(badge)
		lines.append(separator.join((badge, clean_cell(name, name_width))))
	return "\r\n".join(lines) + "\r\n"


def build_response(instructions: list[str] | None = None, ack: bool = True) -> str:
	"""Build the body the device expects; ack=False lets it resend later."""
	parts = [ACK] if ack else []
	parts.extend(instructions or [])
	return "&".join(parts)


def setup_list_instruction(list_name: str, path: str) -> str:
	"""Instruction that makes the terminal fetch a setup list from this host.

	The answer is form-urlencoded, so ?, = and & inside the path are escaped
	(Datafox escapes them as %3f, %3d and %26 in df_msg as well).
	"""
	return f"df_setup_list={quote(list_name, safe='')},{quote(path, safe='/')}"
