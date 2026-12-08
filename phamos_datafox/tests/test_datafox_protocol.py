import unittest
from datetime import datetime

from phamos_datafox.datafox_protocol import (
	build_list,
	build_response,
	map_log_type,
	parse_record,
	parse_timestamp,
	record_hash,
	setup_list_instruction,
)

FORM = {
	"df_api": "1",
	"df_table": "PZE_Daten_4_3",
	"df_record_state": "1",
	"df_col_df_name": "EVO",
	"df_col_df_serial": "68485",
	"df_col_Kennung": "K",
	"df_col_Ausweis_NR": "04A1B2C3",
	"df_col_Datum": "2026-12-08T10:41:00",
}


class TestDatafoxProtocol(unittest.TestCase):
	def test_parse_record(self):
		table, cols = parse_record(FORM)
		self.assertEqual(table, "PZE_Daten_4_3")
		self.assertEqual(cols["Ausweis_NR"], "04A1B2C3")
		self.assertEqual(cols["df_serial"], "68485")
		self.assertNotIn("df_api", cols)

	def test_hash_ignores_record_state(self):
		resent = dict(FORM, df_record_state="2")
		self.assertEqual(record_hash(FORM), record_hash(resent))
		self.assertNotEqual(record_hash(FORM), record_hash(dict(FORM, df_col_Datum="2026-12-08T10:42:00")))

	def test_timestamp(self):
		expected = datetime(2026, 12, 8, 10, 41)
		for value in ("2026-12-08T10:41:00", "2026-12-08_10:41:00", "2026-12-08 10:41:00"):
			self.assertEqual(parse_timestamp(value), expected)
		with self.assertRaises(ValueError):
			parse_timestamp("08.12.2026")

	def test_log_type(self):
		self.assertEqual(map_log_type("K", "K,Kommen,1", "G,Gehen,2"), "IN")
		self.assertEqual(map_log_type(" gehen ", "K,Kommen,1", "G,Gehen,2"), "OUT")
		self.assertIsNone(map_log_type("X", "K", "G"))
		self.assertIsNone(map_log_type("", "K", "G"))

	def test_list(self):
		body = build_list([("200", "Zoe\tTab"), ("100", "Anna"), ("100", "Dup"), ("", "Leer")])
		self.assertEqual(body, "ID\tName\r\n100\tAnna\r\n200\tZoe Tab\r\n")
		self.assertEqual(build_list([("1", "A")], separator=";", header=False), "1;A\r\n")
		self.assertEqual(build_list([("1", "Sehr langer Name")], name_width=4), "ID\tName\r\n1\tSehr\r\n")

	def test_response(self):
		self.assertEqual(build_response(), "df_api=1")
		instr = setup_list_instruction("PersonalstammPZE", "/api/method/dfxl")
		self.assertEqual(
			build_response([instr]), "df_api=1&df_setup_list=PersonalstammPZE,/api/method/dfxl"
		)
		with_token = setup_list_instruction("PersonalstammPZE", "/api/method/dfxl?k=ab&c")
		self.assertEqual(with_token, "df_setup_list=PersonalstammPZE,/api/method/dfxl%3Fk%3Dab%26c")


if __name__ == "__main__":
	unittest.main()
