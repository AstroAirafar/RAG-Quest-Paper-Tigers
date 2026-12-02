import csv
import json
import tempfile
import unittest
from pathlib import Path

from backend.nexustrace.adapters import comms, logs
from backend.nexustrace.model import Issue, identifiers


STAMP = "2026-08-09T01:02:03Z"


class ExportFixtures(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def test_email_headers_threads_attachments_and_original(self):
        row = {"email_id": "EM-900", "thread_id": "THR-400", "timestamp_utc": STAMP,
               "sender": "a@example.org", "recipients": ["b@example.org"], "cc": [],
               "subject": "Payment", "body": "Line one.\nLine two.",
               "attachments": ["unicode résumé.txt", "absent.txt", "../somewhere"], "new_header": 7}
        self.write("emails/attachments/unicode résumé.txt", "Attachment contents")
        path = "emails/emails.json"
        source = self.write(path, json.dumps([row], ensure_ascii=False))
        record, = comms.parse(self.root, path)
        self.assertEqual(record.metadata["raw"], json.loads(source.read_text(encoding="utf-8"))[record.metadata["json_index"]])
        self.assertEqual(record.locator, {"email_id": "EM-900"})
        self.assertEqual(record.timestamp_raw, STAMP)
        self.assertTrue(record.text.endswith(row["body"]))
        self.assertEqual(record.citation, "[EMAIL: EM-900]")
        self.assertIn("THR-400", identifiers(record))
        self.assertIn("unicode résumé.txt", identifiers(record))
        refs = record.metadata["attachment_refs"]
        self.assertEqual(refs[0], {"name": "unicode résumé.txt", "source_path": "emails/attachments/unicode résumé.txt",
                                   "exists": True})
        self.assertFalse(refs[1]["exists"])
        self.assertIsNone(refs[2]["source_path"])

    def test_directory_records_and_channel_scoped_thread_parents(self):
        user = {"user_id": "U-800", "emp_id": "EMP-800", "name": "Example User", "display_name": "example",
                "role": "Auditor", "department": "Finance", "email": "user@example.org", "is_admin": False}
        channel = {"channel_id": "CH-90", "name": "team", "channel_name": "#team", "created_at": STAMP,
                   "member_user_ids": ["U-800"], "is_private": True, "message_count": 3,
                   "topic": "Reconciliation", "purpose": "Questions"}
        root = {"message_id": "SL-900", "channel_id": "CH-90", "channel_name": "#team",
                "user_id": "U-800", "emp_id": "EMP-800", "timestamp_utc": STAMP, "text": "Hello",
                "is_thread_reply": False, "thread_ts": STAMP}
        reply = dict(root, message_id="SL-904", is_thread_reply=True, timestamp_utc="2026-08-09T02:03:04Z")
        rows = [reply, dict(root, channel_id="CH-91", message_id="SL-901"),
                root, dict(root, thread_ts=None, message_id="SL-902")]
        self.write("slack/users.json", json.dumps([user]))
        self.write("slack/channels.json", json.dumps([channel]))
        self.write("slack/messages.json", json.dumps(rows))
        users = list(comms.parse(self.root, "slack/users.json"))
        channels = list(comms.parse(self.root, "slack/channels.json"))
        self.assertEqual((users[0].source_type, channels[0].source_type), ("slack_user", "slack_channel"))
        self.assertIsNone(users[0].timestamp_raw)
        self.assertEqual(channels[0].timestamp_raw, STAMP)
        results = list(comms.parse(self.root, "slack/messages.json"))
        context = results[0].metadata["context"]
        self.assertEqual(context["parent_message_id"], "SL-900")
        self.assertEqual(context["user_directory"]["email"], user["email"])
        self.assertEqual(context["channel_directory"]["name"], channel["channel_name"])
        self.assertIsNone(results[1].metadata["context"]["channel_directory"])
        self.assertIsNone(results[3].metadata["context"]["parent_message_id"])
        self.assertEqual(results[0].citation, "[SLACK: SL-904]")
        self.assertIn("EMP-800", identifiers(results[0]))

    def test_invalid_rows_duplicate_ids_and_damaged_container(self):
        user = {"user_id": "U-800", "emp_id": "EMP-800", "name": "E", "display_name": "e",
                "role": "Auditor", "department": "Finance", "email": "user@example.org", "is_admin": False}
        path = "slack/users.json"
        self.write(path, json.dumps([user, None, user, dict(user, user_id="U-001", is_admin="false")]))
        issues = list(comms.parse(self.root, path))
        self.assertTrue(all(isinstance(obj, Issue) for obj in issues))
        self.assertEqual([obj.locator["json_index"] for obj in issues], list(range(4)))
        self.write(path, "{}")
        with self.assertRaisesRegex(ValueError, "JSON array"):
            list(comms.parse(self.root, path))
        with self.assertRaises(FileNotFoundError):
            list(comms.parse(self.root, "emails/emails.json"))

    def test_json_lines_are_physical_and_resource_exact(self):
        fields = {"timestamp_utc": STAMP, "actor_ip": "192.0.2.3", "resource": "s3://bucket/key/file.bin",
                  "action": "GET_OBJECT", "status": "SUCCESS", "details": "Authorized"}
        path = "logs/cloud_acl_audit.json"
        raw = json.dumps(fields)
        self.write(path, "\ufeff" + raw + "\r\n\r\n{bad\r\n" + raw)
        first, blank, broken, last = logs.parse(self.root, path)
        self.assertEqual(first.locator, {"line": 1})
        self.assertEqual(first.text, raw)
        self.assertEqual(last.citation, "[LOG: cloud_acl_audit.json:4]")
        self.assertEqual(last.metadata["fields"], fields)
        self.assertEqual([blank.locator, broken.locator], [{"line": 2}, {"line": 3}])
        self.assertTrue({"bucket", "file.bin", "key/file.bin", "192.0.2.3"}.issubset(identifiers(first)))

    def test_csv_quoted_rows_decimal_and_source_lines(self):
        path = "logs/payment_gateway.csv"
        header = "timestamp_utc,txn_id,gateway_ref,event_type,amount_inr,status,error_code"
        first = f'{STAMP},TXN-990,PGW-7,REFUND_FAILED,00012.30,FAILED,"bank,\r\nretry"'
        last = f"{STAMP},TXN-991,PGW-8,PAYMENT_CAPTURED,12.30,SUCCESS,"
        self.write(path, "\r\n".join([header, first, "wrong,width", last]) + "\r\n")
        event, bad, success = logs.parse(self.root, path)
        self.assertEqual(event.text, first)
        self.assertEqual(event.locator, {"line": 2, "end_line": 3})
        self.assertEqual(event.metadata["fields"]["error_code"], "bank,\r\nretry")
        self.assertEqual(event.metadata["fields"]["amount_inr"], "00012.30")
        self.assertEqual(event.metadata["amount"], {"currency": "INR", "value": "12.30"})
        self.assertEqual(bad.locator["line"], 4)
        self.assertEqual(success.citation, "[LOG: payment_gateway.csv:5]")
        self.assertEqual(success.metadata["fields"]["error_code"], "")

    def test_gifting_csv_original_creation_date_and_invalid_currency(self):
        path = "logs/gifting_events.csv"
        header = "timestamp_utc,viewer_id,viewer_created_at,viewer_ip,creator_id,item_type,amount_inr"
        row = f"{STAMP},VWR-99,2026-07-01T00:00:00Z,192.0.2.1,CR-77,GIFT"
        self.write(path, "\n".join([header, row + ",100.00", row + ",NaN"]))
        gift, bad = logs.parse(self.root, path)
        self.assertEqual(gift.timestamp_raw, STAMP)
        self.assertEqual(gift.metadata["fields"]["viewer_created_at"], "2026-07-01T00:00:00Z")
        self.assertIn("VWR-99", identifiers(gift))
        self.assertIsInstance(bad, Issue)
        self.assertIn("amount_inr", bad.message)
        self.write(path, "timestamp_utc,timestamp_utc\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            list(logs.parse(self.root, path))

    def test_text_events_preserve_quoted_fields_and_narrative(self):
        path = "logs/moderation_audit.log"
        key_values = f'{STAMP} [AUDIT] actor=EMP-92 action=REVIEW reason="with inner field=value"'
        process = f"{STAMP} [INFO] node-1 parser[19]: Seen user on 192.0.2.7."
        self.write(path, "\n".join([key_values, process, "bad event", f'{STAMP} a="unterminated', f"{STAMP} free text"]))
        kv, syslog, invalid_ts, invalid_pair, narrative = logs.parse(self.root, path)
        self.assertEqual(kv.text, key_values)
        self.assertEqual(kv.metadata["fields"]["reason"], "with inner field=value")
        self.assertEqual(syslog.metadata["fields"]["process"], "parser")
        self.assertEqual(syslog.metadata["fields"]["host"], "node-1")
        self.assertEqual(syslog.metadata["fields"]["pid"], "19")
        self.assertIn("192.0.2.7", identifiers(syslog))
        self.assertIsInstance(invalid_ts, Issue)
        self.assertIsInstance(invalid_pair, Issue)
        self.assertEqual(narrative.metadata["fields"]["message"], "free text")
