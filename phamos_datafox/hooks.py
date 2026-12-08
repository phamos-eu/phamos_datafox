app_name = "phamos_datafox"
app_title = "phamos Datafox"
app_publisher = "phamos GmbH"
app_description = "Datafox EVO Zeiterfassungsterminals per HTTP(S) an ERPNext/HRMS anbinden"
app_email = "info@phamos.eu"
app_license = "mit"

required_apps = ["frappe/erpnext", "frappe/hrms"]

# The terminal's send URI may be at most 63 characters, so the endpoints get
# short aliases: /api/method/dfx and /api/method/dfxl
override_whitelisted_methods = {
	"dfx": "phamos_datafox.api.push",
	"dfxl": "phamos_datafox.api.personnel_list",
}

doc_events = {
	"Employee": {
		"after_insert": "phamos_datafox.api.bump_list_version",
		"on_update": "phamos_datafox.api.bump_list_version",
		"on_trash": "phamos_datafox.api.bump_list_version",
	}
}
