// Copyright (c) 2026, phamos GmbH and contributors

frappe.ui.form.on("Datafox Booking Log", {
	refresh(frm) {
		if (frm.doc.status === "Fehler" || frm.doc.status === "Offen") {
			frm.add_custom_button(__("Erneut verarbeiten"), () => {
				frappe
					.call("phamos_datafox.api.reprocess", { log_name: frm.doc.name })
					.then(() => frm.reload_doc());
			});
		}
	},
});
