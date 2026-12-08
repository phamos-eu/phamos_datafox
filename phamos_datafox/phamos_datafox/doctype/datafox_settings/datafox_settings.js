// Copyright (c) 2026, phamos GmbH and contributors

frappe.ui.form.on("Datafox Settings", {
	refresh(frm) {
		frm.set_intro(
			__("Terminal-URL für Buchungen: {0}/api/method/dfx", [frappe.urllib.get_base_url()]),
			"blue"
		);
		frm.add_custom_button(__("Personalstamm erneut senden"), () => {
			frappe.call("phamos_datafox.api.resend_list").then(() => {
				frappe.show_alert(__("Terminals holen die Liste beim nächsten Kontakt neu."));
				frm.reload_doc();
			});
		});
		frm.add_custom_button(__("Liste ansehen"), () => {
			window.open("/api/method/dfxl", "_blank");
		});
	},
});
