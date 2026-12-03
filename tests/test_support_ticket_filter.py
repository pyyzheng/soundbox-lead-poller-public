"""广告平台客服工单回执应硬拦截（006348 漏网回归）。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from lead_filter_common import (  # noqa: E402
    check_skip_sender_categories,
    check_support_ticket_reply,
    load_lead_rules,
    should_force_inquiry_intent,
)


YANDEX_BODY = """您好！

感谢您提供的信息。

我们已经开始解决您的问题。请耐心等待。我们通常需要最多 3 个工作日来解决您的问题，但我们会尽力尽快回复。

请等待我们的回复。

请对我的回答做出评价
"""


class SupportTicketFilterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_lead_rules()

    def test_006348_sender_and_body_blocked(self):
        hit, reason = check_support_ticket_reply(
            "cn-ad-support@yandex-team.com",
            "cn-ad-support@yandex-team.com",
            "Re: 广告账户",
            YANDEX_BODY,
            YANDEX_BODY,
        )
        self.assertTrue(hit, reason)
        self.assertIn("support_ticket", reason)

        cat, cat_reason = check_skip_sender_categories(
            "cn-ad-support@yandex-team.com", self.rules,
        )
        self.assertTrue(cat, cat_reason)
        self.assertIn("yandex-team.com", cat_reason)

    def test_csat_template_blocked_without_sender(self):
        hit, reason = check_support_ticket_reply(
            "service@soundbox-sys.com",
            "",
            "Message from SoundBox",
            YANDEX_BODY,
        )
        self.assertTrue(hit, reason)
        self.assertIn("csat_ack", reason)

    def test_quoted_support_address_without_product_ask_blocked(self):
        body = "Email: cn-ad-support@yandex-team.com\nMessage: 您好！"
        hit, reason = check_support_ticket_reply(
            "service@soundbox-sys.com", "", "Message from SoundBox", "您好！", body,
        )
        self.assertTrue(hit, reason)

    def test_personal_yandex_inquiry_not_blocked(self):
        message = "We need 4 office pods for our Moscow showroom. Please send a quote."
        hit, reason = check_support_ticket_reply(
            "ivan.petrov@yandex.ru",
            "ivan.petrov@yandex.ru",
            "quiet pods enquiry",
            message,
            message,
        )
        self.assertFalse(hit, reason)
        cat, _ = check_skip_sender_categories("ivan.petrov@yandex.ru", self.rules)
        self.assertFalse(cat)

    def test_quoted_ticket_plus_real_purchase_not_blocked(self):
        message = (
            "Please send a catalogue and pricing for 6 meeting pods.\n\n"
            "----- forwarded -----\n"
            + YANDEX_BODY
        )
        hit, reason = check_support_ticket_reply(
            "buyer@factory.de",
            "buyer@factory.de",
            "pod quotation",
            message,
            message,
        )
        self.assertFalse(hit, reason)

    def test_support_mailbox_blocked_even_if_text_mentions_pods(self):
        hit, reason = check_support_ticket_reply(
            "cn-ad-support@yandex-team.com",
            "",
            "pods",
            "Please see the pod campaign quote.",
        )
        self.assertTrue(hit, reason)
        self.assertIn("sender=", reason)

    def test_should_not_force_inquiry(self):
        self.assertFalse(
            should_force_inquiry_intent(
                "Re: 广告账户",
                YANDEX_BODY,
                rules=self.rules,
                body=YANDEX_BODY,
            )
        )


if __name__ == "__main__":
    unittest.main()
