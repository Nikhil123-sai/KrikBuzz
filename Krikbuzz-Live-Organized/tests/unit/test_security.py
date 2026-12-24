import unittest
import base64
from backend.krikbuzz.services import push
from backend.krikbuzz.core import security
from unittest.mock import patch

class SecurityTests(unittest.TestCase):
    def test_jwt_tamper(self):
        with patch.object(security,"get_secret",return_value=b"test-secret-not-production"):
            token=security.issue_token(5)
            self.assertEqual(security.decode_token(token),5)
            self.assertIsNone(security.decode_token(token[:-1]+("A" if token[-1]!="A" else "B")))
            self.assertIsNone(security.decode_token("invalid"))

    def test_push_endpoint_restrictions(self):
        data={"endpoint":"https://fcm.googleapis.com/fcm/send/test","keys":{
            "p256dh":base64.urlsafe_b64encode(b"\x04"+b"a"*64).decode().rstrip("="),
            "auth":base64.urlsafe_b64encode(b"b"*16).decode().rstrip("=")}}
        self.assertTrue(push.valid_subscription(data))
        for endpoint in ["http://fcm.googleapis.com/test","https://localhost/test","https://fcm.googleapis.com.evil.test/x","https://user@fcm.googleapis.com/test","https://fcm.googleapis.com:8080/test"]:
            self.assertFalse(push.valid_subscription({**data,"endpoint":endpoint}))
