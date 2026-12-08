"""HTTP endpoints for Datafox terminals.

The terminal calls short aliases defined in hooks.py, because the device
accepts at most 63 characters for its send URI:

- POST /api/method/dfx   -> push(): bookings, alive and system records
- GET  /api/method/dfxl  -> personnel_list(): the PersonalstammPZE list file

Both need a user with API key and secret; the terminal sends them as HTTP
Basic authentication (firmware 04.03.16 or newer).
"""

from __future__ import annotations

import hmac
import json

import frappe
from frappe.utils import now_datetime
from werkzeug.wrappers import Response

from phamos_datafox.datafox_protocol import (
	SEPARATORS,
	build_list,
	build_response,
	map_log_type,
	parse_record,
	parse_timestamp,
	record_hash,
	setup_list_instruction,
)

LIST_PATH = "/api/method/dfxl"


def _authorize(settings):
	"""Terminals can't answer a login challenge, so the endpoints allow guests.

	They are protected by the access token from Datafox Settings, which the
	terminal sends as ?k=<token> in its URI. Work then runs as the configured
	user so that Employee Checkins pass permission checks.
	"""
	if frappe.session.user != "Guest":
		# API key/secret sent as header (header.extensions on the device).
		return bool(set(frappe.get_roles()) & {"System Manager", "HR Manager", "HR User"})
	token = settings.get_password("access_token", raise_exception=False) if settings.access_token else None
	given = frappe.local.form_dict.get("k") or (frappe.request.args.get("k") if frappe.request else "") or ""
	if not token or not hmac.compare_digest(str(given), str(token)):
		return False
	frappe.set_user(settings.run_as_user or "Administrator")
	return True


def _list_path(settings):
	token = settings.get_password("access_token", raise_exception=False) if settings.access_token else ""
	return f"{LIST_PATH}?k={token}" if token else LIST_PATH  # encoded in setup_list_instruction


# Datafox expects form-urlencoded answers in ISO-8859-1 (Datenprotokoll, Level 1).
ACK_CONTENT_TYPE = "application/x-www-form-urlencoded; charset=iso-8859-1"


def _text(body: str, status: int = 200, content_type: str = ACK_CONTENT_TYPE) -> Response:
	return Response(body.encode("iso-8859-1", errors="replace"), status=status, content_type=content_type)


def _settings():
	return frappe.get_cached_doc("Datafox Settings")


@frappe.whitelist(methods=["POST", "GET"], allow_guest=True)
def push():
	"""Receive one record from a terminal and answer in Datafox format."""
	settings = _settings()
	form = dict(frappe.local.form_dict)
	form.pop("cmd", None)
	form.pop("k", None)
	if not _authorize(settings):
		return _text("forbidden", status=403)

	table, columns = parse_record(form)
	_note_contact(form, table)

	if str(form.get("df_api")) != "1":
		frappe.db.commit()
		return _text("unsupported protocol level", status=400)

	if not settings.enabled:
		# Not acknowledged: the terminal keeps its records until we are ready.
		frappe.db.commit()
		return _text("disabled", status=503)

	# Alive and system records usually carry no serial number, so fall back to
	# the caller's IP; a booking later fills in the real serial number.
	serial = columns.get("df_serial") or form.get("df_serial") or ""
	ip = frappe.local.request_ip or ""
	terminal = _touch_terminal(serial or (f"IP {ip}" if ip else ""), columns.get("df_name"))

	instructions = []
	if table == settings.booking_table:
		_store_booking(settings, form, table, columns, terminal)
	elif settings.log_other_records and table:
		_store_log(form, table, columns, terminal, status="Ignoriert")

	if terminal and settings.push_personnel_list:
		sent = frappe.db.get_value("Datafox Terminal", terminal, "list_version_sent") or 0
		if sent < (settings.list_version or 0):
			instructions.append(setup_list_instruction(settings.list_name, _list_path(settings)))
			frappe.db.set_value(
				"Datafox Terminal",
				terminal,
				{"list_version_sent": settings.list_version, "list_sent_on": now_datetime()},
				update_modified=False,
			)

	frappe.db.commit()
	return _text(build_response(instructions))


@frappe.whitelist(methods=["GET", "POST"], allow_guest=True)
def personnel_list():
	"""Return the personnel list (ID = badge number, Name) as a list file."""
	settings = _settings()
	if not _authorize(settings):
		return _text("forbidden", status=403)
	filters = {"attendance_device_id": ["is", "set"]}
	if settings.only_active_employees:
		filters["status"] = "Active"
	if settings.company:
		filters["company"] = settings.company

	rows = frappe.get_all(
		"Employee",
		filters=filters,
		fields=["attendance_device_id", "employee_name"],
		order_by="attendance_device_id asc",
	)
	body = build_list(
		[(row.attendance_device_id, row.employee_name) for row in rows],
		columns=(settings.list_id_column or "ID", settings.list_name_column or "Name"),
		separator=SEPARATORS.get(settings.list_separator or "Tab", "\t"),
		header=bool(settings.list_header),
		id_width=settings.list_id_width or None,
		name_width=settings.list_name_width or None,
	)
	return _text(body)


def _note_contact(form, table):
	"""Remember the last request on Datafox Settings, to see that terminals get through."""
	shown = {k: v for k, v in form.items() if k not in ("df_api", "k")}
	frappe.db.set_single_value(
		"Datafox Settings",
		{
			"last_contact_on": now_datetime(),
			"last_contact_ip": frappe.local.request_ip,
			"last_contact_table": table or "",
			"last_contact_payload": json.dumps(shown, ensure_ascii=False)[:2000],
		},
	)


def _touch_terminal(serial: str, device_name: str | None) -> str | None:
	if not serial:
		return None
	if frappe.db.exists("Datafox Terminal", serial):
		frappe.db.set_value(
			"Datafox Terminal",
			serial,
			{"last_seen": now_datetime(), "last_ip": frappe.local.request_ip},
			update_modified=False,
		)
		return serial
	doc = frappe.get_doc(
		{
			"doctype": "Datafox Terminal",
			"serial_number": serial,
			"device_name": device_name or serial,
			"last_seen": now_datetime(),
			"last_ip": frappe.local.request_ip,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _store_log(form, table, columns, terminal, status, **values):
	digest = record_hash(form)
	if frappe.db.exists("Datafox Booking Log", {"record_hash": digest}):
		return None
	doc = frappe.get_doc(
		{
			"doctype": "Datafox Booking Log",
			"terminal": terminal,
			"record_table": table,
			"record_state": form.get("df_record_state"),
			"record_hash": digest,
			"payload": json.dumps(columns, ensure_ascii=False, indent=1),
			"status": status,
			**values,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


def _store_booking(settings, form, table, columns, terminal):
	log = _store_log(
		form,
		table,
		columns,
		terminal,
		status="Offen",
		badge=columns.get(settings.badge_field),
		kennung=columns.get(settings.kennung_field),
	)
	if log is None:
		return  # Resent record that we already have: acknowledge only.
	process_log(log, settings)


def process_log(log, settings=None):
	"""Turn a booking log into an Employee Checkin; errors stay on the log."""
	from hrms.hr.doctype.employee_checkin.employee_checkin import add_log_based_on_employee_field

	settings = settings or _settings()
	columns = json.loads(log.payload or "{}")
	try:
		timestamp = parse_timestamp(columns.get(settings.time_field))
		kennung = columns.get(settings.kennung_field)
		log_type = map_log_type(kennung, settings.in_values, settings.out_values)
		if not log_type:
			# Only Kommen/Gehen are booked; anything else (e.g. Pause) is rejected.
			raise ValueError(f"Kennung {kennung!r} ist weder Kommen noch Gehen")
		badge = (columns.get(settings.badge_field) or "").strip()
		if not badge:
			raise ValueError(f"Feld {settings.badge_field} ist leer")
		checkin = add_log_based_on_employee_field(
			employee_field_value=badge,
			timestamp=timestamp,
			device_id=log.terminal,
			log_type=log_type,
			employee_fieldname="attendance_device_id",
		)
		log.db_set(
			{
				"status": "Verarbeitet",
				"timestamp": timestamp,
				"log_type": log_type,
				"employee": checkin.employee,
				"employee_checkin": checkin.name,
				"error": None,
			}
		)
	except Exception as exc:
		frappe.clear_last_message()
		log.db_set({"status": "Fehler", "error": str(exc)[:1000]})


@frappe.whitelist()
def reprocess(log_name: str):
	"""Retry a booking log, for example after the badge was added to the employee."""
	frappe.only_for(["System Manager", "HR Manager"])
	log = frappe.get_doc("Datafox Booking Log", log_name)
	if log.status == "Verarbeitet":
		frappe.throw("Diese Buchung ist schon verarbeitet.")
	process_log(log)
	return log.status


def bump_list_version(doc=None, method=None):
	"""doc_events hook on Employee: make every terminal fetch the list again."""
	if doc is not None and method == "on_update":
		before = doc.get_doc_before_save()
		fields = ("attendance_device_id", "employee_name", "status", "company")
		if before and all(before.get(f) == doc.get(f) for f in fields):
			return
	if not frappe.db.get_single_value("Datafox Settings", "push_personnel_list"):
		return
	current = frappe.db.get_single_value("Datafox Settings", "list_version") or 0
	frappe.db.set_single_value("Datafox Settings", "list_version", current + 1)
	frappe.clear_document_cache("Datafox Settings", "Datafox Settings")


@frappe.whitelist()
def resend_list():
	"""Button in Datafox Settings: push the list to all terminals again."""
	frappe.only_for(["System Manager", "HR Manager"])
	current = frappe.db.get_single_value("Datafox Settings", "list_version") or 0
	frappe.db.set_single_value("Datafox Settings", "list_version", current + 1)
	frappe.clear_document_cache("Datafox Settings", "Datafox Settings")
	return current + 1
